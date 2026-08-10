# Ant WMS

A warehouse management system for micro-warehouses, 3PL startups, and small e-commerce operations, built for the [Build with DataHub: The Agent Hackathon](https://datahub.devpost.com/). It has the floor layout, inventory, receiving, and fulfillment CRUD you'd expect from any WMS, plus four AI agents that hand work off to each other exclusively through DataHub. No agent ever reads another agent's output from Postgres. DataHub is the only channel between them, which is the whole point of this build.

## The problem

Three things go wrong over and over in a small warehouse. None of them get fixed by more software in the usual sense. They get fixed by giving the software a shared memory.

- **Every supplier sends a different spreadsheet.** One vendor calls it `Qty On Hnd`, another calls it `Stock Level`, a third abbreviates something nobody on staff remembers a month later. Someone maps columns by hand every single upload, and every hand-mapping is a chance to get it wrong.
- **Stock sits in the wrong place because nobody notices demand shift until it's obvious.** A product that started slow gets shelved in the back, picks up the following month, and stays in the back. Reslotting isn't a task anyone schedules, it's a task someone eventually trips over.
- **The reasoning behind a decision doesn't survive the person who made it.** Why did this SKU get flagged for a move? Why did that column get mapped that way? Ask three weeks later and the honest answer is usually "I don't remember, but it was probably fine."

## What DataHub actually fixes here

Every agent gets a place to read and write that isn't its own private database table: tags, lineage, assertions, documents, and process entities that any of the four agents, or a human, can open and actually understand. An agent that reads a tag another agent wrote yesterday, or checks an assertion before trusting a number, is doing something a cron job calling an API can't. It's participating in a record that outlives the run.

![Four agents, one DataHub brain](docs/assets/ant-wms-hub-and-spoke.png)

Below is what each of the four agents actually does with that shared graph — not "uses DataHub" as a checkbox, but which specific capability, used for which specific reason.

## The agents

### Data Engineer Agent

**What it does.** Takes a freshly uploaded spreadsheet with arbitrary column headers and proposes which canonical field each column means, `Qty On Hnd` → `quantity_on_hand`, `Unit Cost ($)` → `unit_cost`, so a human confirms a pre-filled mapping instead of picking every field from a blank dropdown. Runs on both the inventory-upload path and the GRN-receiving path.

**DataHub capabilities.**
- Reads live, through DataHub's Agent Context Kit (`datahub-agent-context`): `search`, `get_entities`, `list_schema_fields`. This is the only agent in the system whose LLM holds live DataHub tools at all.
- Writes, once a human confirms the mapping: dataset registration for the raw upload, column-level lineage into the canonical product and inventory tables, a findings document, and the custom `AI Agent` ownership type.

**How.**
- Calls `list_schema_fields` on the canonical product and inventory datasets to read the real field names, types, descriptions, and glossary terms. "Unit Cost" maps to `unit_cost` because the glossary defines Unit Cost as acquisition cost per unit, not because the strings look similar.
- Searches DataHub for this tenant's own prior uploads. If an earlier import mapped an equivalent column, it reuses that exact mapping instead of guessing fresh.
- Emits a mapping with a confidence score and a rationale per column. Nothing gets written yet.
- A human reviews the proposal. Only after they confirm does separate, deterministic code, never the LLM, register the raw upload as its own dataset entity, write one lineage edge per confirmed column, attach a findings document, and set ownership.

![Data Engineer Agent flagging a field for human review on the GRN upload wizard, with its rationale on hover](docs/assets/data-eng.png)

**Why these capabilities.**
- Mapping a column by header text is a string-matching problem. Mapping it by what the column actually contains is a meaning problem, and a glossary-linked schema catalog is built to answer meaning questions, not string questions.
- Search access to the tenant's own upload history is what lets accuracy compound. The fifth upload from the same supplier needs less correction than the first, and that only works if the agent can find what a human already confirmed.
- The tools are read-only on purpose. The write path lives entirely in deterministic code the LLM can't reach, so a bad proposal produces a wrong suggestion for a human to catch, never a wrong catalog write nobody reviewed.

### Putaway Planner Agent

**What it does.** For a batch of newly received stock, picks which storage location it should go to and writes a short, plain-language reason a warehouse worker can read at a glance, instead of someone grabbing the nearest open shelf.

**DataHub capabilities.**
- Reads the demand-classification tag off the product's own SKU entity in DataHub.
- Writes a rationale document to that same entity once the location is chosen.

**How.**
- Scores every candidate location with plain arithmetic, not a model call: pick-path cost to the nearest shipping or packing zone, a demand-bias multiplier, a bonus for a location that already holds the same product.
- Before scoring, reads whatever demand tag currently sits on that SKU's DataHub entity (trending-up, declining-demand, stable-demand, or nothing yet) and folds it into the bias. Trending-up rewards being close to dispatch more heavily; declining-demand flips the preference toward the back.
- Calls the LLM only once the winner is picked. It gets the winning location, its cost, the runner-up, and the tag, and writes one to three sentences explaining the choice.
- The LLM has no tools at all. It can't see the candidates or influence the ranking, only narrate a decision that's already final.

A human still confirms the physical placement, and the confirmation step itself checks the agent's own confidence before it lets a suggestion through:

![Bulk-assign preview skipping a low-confidence suggestion instead of auto-applying it](docs/assets/Low-confidence-slotting-mandates-human-input.png)

**Why these capabilities.**
- Market Trend Analyst's tag has to reach Putaway Planner without the two ever calling each other, because they run on unrelated triggers: one on a schedule the operator controls, the other the moment stock physically arrives. A tag on a shared entity is a loosely coupled signal built for exactly that. Putaway Planner doesn't need to know Market Trend Analyst exists, it just reads whatever tag happens to be there.
- Zero tools isn't a limitation here, it's the design. Real floor space and real handling cost ride on this decision, so it has to be deterministic and testable. The model's only job is turning a decision that already happened into a sentence.

### Market Trend Analyst

**What it does.** Compares each SKU's shipped-order velocity over the last 30 days against the 30 days before that, checks it against a category-level market signal, and classifies demand as trending up, declining, or stable, but only after checking whether the sales data it's about to trust is actually current.

**DataHub capabilities.**
- Reads a Freshness Assertion on the shared orders dataset before doing anything else. This is the trust gate.
- Writes or replaces the demand tag on the SKU entity, a lineage edge from the orders table into that entity, and a rationale document.
- On a decline, writes a document naming exactly which assertion failed and why, instead of doing nothing and leaving no trace.

**How.**
- The assertion is per tenant, evaluated live against Postgres's actual newest order date every time a cycle runs, not a canned value checked once and forgotten.
- If it's failing, the cycle stops immediately: no tags change, and a document goes up explaining the failure. A stale answer is worse than a missing one, so prior classifications are left alone rather than overwritten with a guess made on old data.
- If it passes, velocity per SKU feeds two narrow LLM calls, split because of a real ADK constraint (a web-search tool can't share a call with any other tool): one search-only agent pulls a short external market-trend blurb per product category, one tools-free agent classifies each SKU with structured output.
- Every classification is checked against the real SKU list and the three legal tag values before anything is written. A hallucinated SKU or an invalid label is dropped, not persisted.

![Analysis declined this cycle, citing the exact failing freshness assertion and its timestamps](docs/assets/stale-data-assertion-check-fail-caused-decline.png)

![Analysis complete after the assertion passes, with tags replaced and rationale docs written back to DataHub](docs/assets/Market-trend-analyst-demand-report.png)

**Why these capabilities.**
- An assertion answers "should I trust this data right now," a genuinely different question from "what does this data say." Collapsing the two is how a demand-classification agent quietly ships a confident answer the one week its source data goes stale.
- Reading a real per-tenant assertion, evaluated on the spot against Postgres, rather than a flag baked into application code, is what makes the trust gate demonstrable. It can decline in front of someone, for a real reason, and be right to.

### Warehouse Optimization Agent

**What it does.** Goes back over every demand-classified SKU and checks whether it still sits in the right zone for its current classification, generating a relocation task for anything that doesn't, and leaving anything already well-placed alone.

**DataHub capabilities.**
- Reads the demand tag Market Trend Analyst wrote, plus a lineage timestamp and the assertion's own failure history to decide whether that tag is still trustworthy, not just present.
- Reads and writes the `reslot-candidate` and `reslot-resolved` tags.
- Writes a terminal `DataJob` under its own `DataFlow`, carrying the full scoring breakdown as custom properties.

**How.**
- Asks a question none of the other three agents ask: not "is there a tag" but "is this tag still good." Compares the lineage edge's own timestamp against the assertion's failure history. A classification made before a later freshness failure is untrustworthy and gets skipped, with the exact reason logged.
- Scores everything that passes with the same function Putaway Planner uses. If the SKU's current location is still the top-ranked candidate under its current demand bias, nothing happens.
- If it isn't, generates a shuffle task from the current location to the actual best one, adds `reslot-candidate` to the SKU's tag set alongside whatever demand tag is already there, never replacing it.
- Registers a `DataJob` under its own `DataFlow`, with the SKU entity as its only input and deliberately no output. A scored decision isn't a transform that produces new data, it's a decision, and its custom properties hold every number behind it: both pick-path costs, the bias applied, whether consolidation played a role, the priority.

![Warehouse Optimization cycle complete: eligible SKUs, tasks created, skip reasons, and a scored rationale on hover](docs/assets/reslot-report.png)

**Why these capabilities.**
- Tags and lineage tell you what happened. They don't make a relocation decision auditable on their own, and a process entity does: something a person can open later and see precisely what was compared against what, without re-running anything.
- Reusing Putaway Planner's own scoring function, rather than writing a second one, answers "who decides a shelf is well-placed" with one definition, shared by the agent that placed the stock and the agent that checks it later, not two opinions that could quietly disagree.

### A capability we tried and didn't keep

DataHub's native AI Agent Registry (the `aiAgent` entity type) looked like the right way to register all four agents as first-class entities, with real `consumes` lineage into the tables they read. We wired it in, then found — by actually clicking through the Lineage tab after a fresh bootstrap, not by reading the SDK docs — that the GMS server's lineage traversal throws a null-pointer error the moment it has to walk through an `aiAgent` node, because the entity type is newer than what the current tagged DataHub releases fully support. It broke the Lineage tab on the two busiest tables in the whole system. We pulled the `consumes_datasets` argument back out, kept the agent entities themselves (name, description, owner, domain still register fine), and moved on. Tags, lineage, assertions, documents, and process entities carried the whole system instead, and none of them needed a feature still ahead of its own server.

## End to end: from an empty warehouse to a closed loop

1. **Set up the floor.** A manager creates a warehouse, adds a floor, and drops storage and zone nodes onto a grid editor — racks, pallets, shelves, plus receiving, shipping, and packing zones. Each storage node generates real bin locations with a row-aisle-shelf-bin code and its own QR token.
2. **Bring in stock.** Either an inventory CSV upload or a purchase order followed by a GRN receipt. Both routes go through the Data Engineer Agent's mapping proposal, a human confirmation, and then real DataHub writes: a raw upload entity, lineage into the canonical tables, a findings document. A GRN linked to a PO also gets matched against it deterministically, no agent involved: a line that matches proceeds normally, an over-receipt is held as a quantity variance, and a SKU never on the PO at all is held back as a receiving exception rather than becoming stock.

![GRN import confirmation: matched, variance, and exception counts against the linked PO, handing off to Putaway Planner](docs/assets/GRN-PO-Matching-Variance.png)

3. **Put it away.** Every unit that lands without a bin becomes a putaway task. The Putaway Planner Agent scores candidate locations, reads whatever demand tag already exists for that SKU, and suggests one with a rationale. A human confirms the physical placement.
4. **Sell it.** Orders get picked, packed, and shipped through Fulfillment. Shipped orders are what Market Trend Analyst's velocity numbers are built from — nothing else counts as demand.
5. **Classify demand.** A manager runs the Market Trend Analyst cycle. It checks the freshness assertion first; if the tenant's order data is stale, it declines and says why. If it's current, it classifies every eligible SKU and writes the tag, the lineage edge, and the rationale.
6. **Reslot what's misplaced.** Running Warehouse Optimization walks every classified SKU, checks its lineage timestamp against the assertion history to make sure the tag is still trustworthy, and generates a shuffle task for anything sitting in the wrong zone for its current demand.
7. **See the whole thing.** The audit trail is where all four agents' work on one SKU comes together in one screen — onboarded, received, put away, shipped, classified, reslotted, each stage labeled with the agent responsible and its reasoning, sourced from Postgres but only ever showing what a real DataHub write already established.

![Per-SKU audit trail, showing every agent's touch on one product](docs/assets/audit-trail.png)

## Running it

### Prerequisites

- Python 3.11+
- Node 18+ and npm
- Docker, for a local DataHub instance
- A Postgres database reachable over both a direct connection and a transaction-pooler connection (this project was built against Supabase, but any Postgres works)
- A Google Cloud project with Vertex AI enabled, or a Gemini API key — the four agents run on `gemini-2.5-flash` through Google ADK

### 1. Clone and install

```bash
git clone https://github.com/raf-xtgt/ant-wms.git
cd ant-wms

cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cd ../frontend
npm install
```

### 2. Configure the backend

Create `backend/.env` with, at minimum:

```
DATABASE_URL=postgresql://...            # direct connection, used for DDL/migrations
DATABASE_URL_POOLER=postgresql://...      # transaction-pooler connection, used for API traffic
SUPABASE_URL=...
SUPABASE_ANON_KEY=...
SUPABASE_SERVICE_ROLE_KEY=...
DATAHUB_GMS_URL=http://localhost:8080
DATAHUB_PAT=                              # filled in below, once DataHub is running
GOOGLE_GENAI_USE_VERTEXAI=true
GOOGLE_CLOUD_PROJECT=...
GOOGLE_CLOUD_LOCATION=...
GOOGLE_APPLICATION_CREDENTIALS=...
```

Apply the schema:

```bash
cd backend
alembic upgrade head
```

### 3. Bring up DataHub and seed it

```bash
datahub docker quickstart

datahub init --username datahub --password datahub
# generates a personal access token — copy it into DATAHUB_PAT in backend/.env

cd backend
python -m app.scripts.bootstrap_datahub    # domains, glossary, datasets, tags, ownership types
python -m app.scripts.seed_demo_data       # a demo tenant: warehouse, floor, five SKUs, order
                                            # history, and one real Market Trend Analyst cycle
                                            # already run against three of them
```

`seed_demo_data.py` prints a token and tenant GUID at the end. Paste both into the browser's console once the frontend is running:

```js
localStorage.setItem('ant_wms_token', '<token from the script output>');
localStorage.setItem('ant_wms_tenant_guid', '<tenant_guid from the script output>');
location.reload();
```

### 4. Run it

```bash
# backend, from ant-wms/backend
uvicorn app.main:app --reload --port 8000

# frontend, from ant-wms/frontend
npm run dev
```

The frontend reads the backend URL from `NEXT_PUBLIC_API_BASE_URL`. Without it set, `lib/api/constants.ts` falls back to a hardcoded ngrok URL from a previous demo session, not `localhost` — so for local development, add `NEXT_PUBLIC_API_BASE_URL=http://localhost:8000` to `frontend/.env.local`. DataHub's own UI is at `http://localhost:9002`.

### 5. Test it

```bash
cd backend
pytest tests/
```

That's the full automated suite, running against an in-memory SQLite database with a fake DataHub client — fast, and enough to catch a regression in the deterministic logic. It will not catch a wrong assumption about how the real DataHub SDK behaves; several bugs in this build only ever showed up against the live server (see `documentation/datahub/DATAHUB_BUILD_LOG.md` for what those were and how they were found). For that, each agent has its own live verification script under `backend/app/scripts/`, run against a real local DataHub instance and real Vertex AI, not a mock:

```bash
python -m app.scripts.verify_data_engineer_agent
python -m app.scripts.verify_putaway_planner_agent
python -m app.scripts.verify_market_trend_analyst_agent
python -m app.scripts.verify_warehouse_optimization_agent
python -m app.scripts.verify_code_generation
python -m app.scripts.verify_po_matching
python -m app.scripts.verify_grn_import
```

Each one runs the actual agent, writes to the actual DataHub instance, and reads its own writes back off the real server before declaring pass or fail.

## Further reading

- `documentation/PRD.md` — full product requirements
- `documentation/agent_specifications.md` — exact behavior spec for each agent
- `documentation/BUILD_LOG.md` — full build history
- `documentation/datahub/DATAHUB_BUILD_LOG.md` — every DataHub capability touched, what broke, and how it got fixed
- `AGENTS.md` — architecture and conventions reference for anyone extending this codebase
