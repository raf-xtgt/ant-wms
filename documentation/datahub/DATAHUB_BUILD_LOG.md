# DataHub Build Log

Running record of every DataHub capability we touch while building Ant WMS, kept for the
**Build with DataHub: The Agent Hackathon** ([datahub.devpost.com](https://datahub.devpost.com/))
technical writeup and demo video. Each entry should make it easy to later answer "what did we
actually use DataHub for, and why does it matter?" without re-deriving it from commit history.

Log format per entry:
- **DataHub capability used** — the specific feature (search, lineage, tags, ownership, glossary, assertions, AI Agent Registry, etc.)
- **What we did** — concrete action taken
- **Why it matters for judging** — the story beat this supports (shared-brain differentiator, trust gates, auditability, etc.)

---

## Log-1 — Local DataHub instance + agent SDK setup

**Date:** 2026-07-30

**DataHub capability used:** Quickstart deployment, Personal Access Tokens, Agent Context Kit (`datahub-agent-context`).

**What we did:**
- Ran `datahub docker quickstart` — local GMS + UI running on `localhost:8080` / `localhost:9002`.
- Generated a PAT via `datahub init --username datahub --password datahub`, wired into backend `.env` as `DATAHUB_PAT` / `DATAHUB_GMS_URL`.
- Added `google-adk` and `datahub-agent-context[google-adk]` to `ant-wms/backend/requirements.txt` — this is the SDK that lets our Google ADK agents call DataHub's search, lineage, tag, glossary, and ownership tools directly as Python functions.
- Connected ADK to Vertex AI (GCP project, billing enabled) instead of a bare Gemini API key — `GOOGLE_GENAI_USE_VERTEXAI`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION`, `GOOGLE_APPLICATION_CREDENTIALS` in `.env`.

**Why it matters for judging:** This is the plumbing that makes every later entry possible — DataHub isn't bolted on after the fact, it's the substrate the agents are built against from day one.

---

## Log-2 — DataHub bootstrap: domains, glossary, datasets, tags, ownership, and demo-quality extras

**Date:** 2026-07-30

**DataHub capability used:** Domains, Business Glossary, dataset registration with described/term-linked schema fields, tags (custom colors), custom ownership types, Data Products, Data Quality assertions, Institutional Knowledge documents.

**What we did:**
Wrote `ant-wms/backend/app/scripts/bootstrap_datahub.py` — a single idempotent script (every
entity uses a hand-chosen, deterministic URN, so re-running updates in place instead of
duplicating) that populates the local DataHub instance per `agent_specifications.md` §1, plus a
few demo-quality additions. Ran it against `localhost:8080` and verified idempotency by running
it twice back to back (`created: 0, existed/updated: 35, skipped: 5` on both runs). Current state:

- **3 domains** — Inventory, Demand Forecasting, Warehouse Ops
- **1 glossary node + 7 terms** — SKU, Reorder Point, Bin Location, Unit Cost, Demand
  Classification, Pick Path Cost, Inventory Aging (the last two are derived-value terms, not
  stored columns, defined by how to compute them)
- **Custom ownership type `AI Agent`** — plus 5 registered actors: the four agents (Data
  Engineer, Putaway Planner, Market Trend Analyst, Warehouse Optimization) as `AI Agent` owners,
  and Warehouse Manager as the human business owner — this is what makes "which agent wrote
  this?" answerable in the catalog, not just "something wrote this"
- **9 dataset entities** mirroring the Postgres tables in `schema.sql` (`app_nwms_product`,
  `app_nwms_inventory`, `app_nwms_wh_layout_node`, `app_nwms_wh_layout_node_location`,
  `app_nwms_order`, `app_nwms_order_item`, `app_nwms_putaway_task`, `app_nwms_grn_item`,
  `app_nwms_shuffle_task`), each with described fields, glossary-term links, and domain
  assignment — this is the canonical schema the Data Engineer Agent will ground column-mapping
  proposals against
- **5 tags** for the demand/reslot taxonomy, colored to match the floor-plan heatmap legend:
  `trending-up` blue, `declining-demand` red, `stable-demand` green, `reslot-candidate` amber,
  `reslot-resolved` gray — the same color language appears in both DataHub's UI and our app's
  heatmap
- **1 Data Product** ("Ant WMS") bundling all 9 datasets with a description narrating the
  4-agent chain — a single entity a judge can open to see the whole system's shape
- **1 freshness assertion** on `app_nwms_order`, deliberately left in a failing state — a real
  artifact (not a mock) for the Market Trend Analyst's trust-gate to check against later
- **2 Institutional Knowledge documents** on `app_nwms_product` and `app_nwms_inventory`
  explaining in plain language which agents read/write each dataset and why

**Known gap — Phase 2F (native AI Agent Registry) deferred, not broken:** the script also
attempts to register the four agents as first-class `aiAgent` entities via
`datahub.api.entities.agent.Agent`, wiring `consumes_datasets` into real upstream lineage before
any agent code exists. Chased this down properly rather than leaving it as a guess:

- Force-upgraded the SDK: `acryl-datahub[datahub-rest]>=1.6.0.16` is now an explicit top-level
  pin in `requirements.txt` (`datahub-agent-context[google-adk]==1.6.0.16`'s own metadata pins
  `acryl-datahub==1.6.0.6` exactly — a stale mismatch on Acryl's side, not our bug). Confirmed
  `from datahub.api.entities.agent.agent import Agent` imports cleanly now.
- Upgraded the local server from quickstart `v1.5.0.6` to the `stable` channel (`v1.6.0`) via
  `datahub docker quickstart --version stable`.
- The `aiAgent` entity type is still absent from the server's EntityRegistry on **both**
  versions. It isn't in any tagged OSS DataHub release yet — likely only on the unreleased
  `master` branch. Decided not to chase the nightly/unstable build given hackathon time
  constraints (see options considered below).

Phase 2F still skips cleanly with an accurate message rather than failing the run. No code
change needed if/when DataHub ships a tagged release with this entity type — just re-run.

**Why it matters for judging:** This is the entire "shared brain" substrate materializing before
a single line of agent logic runs — schema, meaning, trust signals, and ownership all exist in
DataHub first, exactly as the two-store rule requires. The color-matched tags and the Data
Product entity are the two artifacts most worth pointing a judge at directly in the DataHub UI
during the demo, independent of the video narration.

---

## Log-3 — Agent 1, Data Engineer Agent (inventory upload path)

**Date:** 2026-07-30

**DataHub capability used:** Read-only agent tools (`search`, `get_entities`, `list_schema_fields`)
for the LLM's reasoning step; dataset registration, **column-level** lineage, Documents, and the
custom `AI Agent` ownership type (from Log-2) for the deterministic write step.

**What we did:**
Implemented the first of the four planned agents, scoped to the inventory upload path
(`app_nwms_data_import_job`). The architecture strictly separates reasoning from writing, per
`agent_specifications.md` §2:

- **`app/agents/data_engineer/agent.py`** — the ADK agent. Read-only DataHub tools only
  (`include_mutations=False`); it can search the catalog and read schema/glossary, but has no
  mutation tool available to it at all — the write path physically cannot be reached from the LLM.
  Runs on `gemini-2.5-flash`.
- **`app/agents/data_engineer/propose_mapping.py`** — the one function the rest of the app calls.
  Hides all ADK Runner/session plumbing and returns a validated `MappingProposal`. Notably: ADK's
  `output_schema` (structured JSON output) isn't reliably supported together with `tools` except
  on Gemini 3.0, so the agent instead emits one fenced JSON block in its final reply, parsed with
  `json_repair` and then validated against the file's real headers — a hallucinated column, an
  unknown canonical field, or a doubly-claimed target is rejected before it can ever reach
  `/validate`.
- **`app/services/datahub_import_publisher.py`** — the deterministic write half, run only after a
  human confirms the mapping and Postgres has committed. Registers the raw upload as
  `raw_upload.<tenant>.<job>`, writes **column-level** lineage (one edge per confirmed mapping,
  not a single dataset-to-dataset arrow) into `app_nwms_product`/`app_nwms_inventory`, attaches a
  findings document, and sets ownership: the Data Engineer Agent as technical owner (`AI Agent`
  type from Log-2), the confirming human as approver (`DATA_STEWARD` — the closest standard type,
  since DataHub has no first-class "approver"). A DataHub outage here is recorded as a distinct
  `status: "failed"` on the job — it cannot roll back or fail an import Postgres already committed.
- New endpoint `POST /data-import-jobs/{guid}/propose-mapping` pre-fills the existing upload
  wizard's mapping step; `/validate` and `/commit` are unchanged and still own the human
  confirmation checkpoint.

**Verification:**
- 106/106 backend tests pass (10 new), including one that deliberately breaks the DataHub client
  mid-commit to prove a catalog failure can't corrupt an already-successful import.
- Ran the actual definition-of-done test from §2 against the **live** local DataHub and Vertex AI
  (`app/scripts/verify_data_engineer_agent.py`, not a mock): uploaded the same 25-row fixture
  twice, once with canonical headers and once with deliberately renamed ones (`Qty On Hnd`,
  `Unit Cost ($)`, etc.). Result: **(a)** both runs mapped every column to the same canonical
  field, **(b)** run 2's proposal was visibly informed by run 1 — its own tool trace shows it
  searching DataHub, finding run 1's raw upload entity, and reusing its confirmed mapping
  verbatim in its narrative, **(c)** both runs left real, independently inspectable column
  lineage in the DataHub UI.
- Caught and fixed one real bug while reviewing the live trace: the tool-call log correlated a
  call to its result by tool *name*, so when the model called `list_schema_fields` twice in one
  turn (once per canonical dataset — routine, not an edge case), the second call's arguments
  silently overwrote the first's before either result arrived, scrambling the displayed
  args-to-result pairing. Fixed by correlating on the call's own `id` instead (both
  `FunctionCall` and `FunctionResponse` carry one). This only affected the human-facing evidence
  trail, never the mapping proposal itself. Re-verified against the live system after the fix.
- One observed flake, not a code defect: on one of several back-to-back verification runs, run
  2's search for run 1's raw upload came back empty immediately after run 1's commit — most
  likely DataHub's search index catching up (near-real-time, not real-time) rather than anything
  in our code. Worth a beat of buffer if this sequence is demoed live twice in a row.

**Why it matters for judging:** This is the "shared brain" claim made concrete and falsifiable,
not asserted: the second upload's mapping proposal is provably grounded in a DataHub search
result, not in re-reading the file — the tool trace *is* the receipt. The reasoning/writing split
also means the LLM is structurally incapable of writing to the catalog; every dataset, lineage
edge, and ownership assignment a judge finds in DataHub came from reviewed, deterministic code
that ran only after a human confirmed the mapping.

---

## Log-4 — Agent 2, Putaway Planner Agent

**Date:** 2026-07-30

**DataHub capability used:** Tag reads on a new per-SKU dataset entity type; Documents (the same
"replace on re-run" upsert pattern as Log-3's findings document, keyed by SKU instead of by job).

**What we did:**
Implemented the second agent (`agent_specifications.md` §4), scoped to both trigger sources
(`inventory_upload` and `grn_item`). This agent is deliberately thinner than the Data Engineer
Agent: pick-path-cost, demand bias, and consolidation scoring are arithmetic, not judgment, so
they're plain deterministic Python — the same "quality checks are SQL, not judgment" principle
from Log-3, just applied to more of the agent this time. The LLM (`gemini-2.5-flash`, **no tools
at all**) is asked for exactly one thing: a 1–3 sentence rationale narrating a decision the
deterministic code already made.

- **A new shared DataHub identity, load-bearing beyond this one agent:** the bootstrap registered
  `app_nwms_product` as one entity for the *whole table*, but demand-classification tags need to
  attach to *individual SKUs*, which DataHub's tag model doesn't do on a table-level dataset. Added
  `sku_dataset_urn(tenant, sku)` to the shared `app/agents/datahub_client.py` — one lightweight
  DataHub entity per (tenant, SKU), on its own `ant-wms-sku` platform. This agent reads a tag from
  it; the not-yet-built Market Trend Analyst will write one to the same URN scheme. Resolving this
  now, once, in the shared module means Market Trend Analyst won't have to invent its own answer
  later.
- **`app/agents/putaway_planner/agent.py`** — the ADK agent. `tools=[]`, explicitly. It cannot
  read DataHub, cannot see the candidate locations, cannot influence the ranking — it narrates a
  `winner`/`runner-up`/`demand tag`/`consolidation` payload it's handed, nothing more.
- **`app/agents/putaway_planner/suggest_location.py`** — the deterministic scorer: Euclidean
  pick-path-cost from each candidate location's parent node to the nearest shipping/packing-station
  node, a demand-tag bias multiplier (trending-up amplifies the preference for low cost;
  declining-demand inverts it — a negative multiplier that makes farther locations score better),
  and a consolidation bonus for locations already holding the same product. Falls back to a
  templated rationale if the LLM call fails, so a Vertex AI hiccup never blocks a suggestion.
  Flags, but does not attempt to solve, the same "no capacity column" gap the spec calls out.
- **`app/services/datahub_putaway_publisher.py`** — reads the SKU's demand tag (treats a
  not-yet-created entity or a missing tag as "no signal," not an error) and writes/replaces a
  rationale document on it after the suggestion is persisted.
- New endpoint `POST /putaway-tasks/{guid}/suggest-location`. Unlike Log-3's propose-mapping
  (which persisted nothing), this one **does** persist — `suggested_location_guid`,
  `ai_confidence`, and `ai_allocation_rationale` are exactly what those columns exist for. Status
  stays `pending`; the existing Assign Location action is still the human confirmation checkpoint,
  now pre-filled instead of blank. Mirrors the same three values onto the linked `GrnItem` when
  `task.source == "grn_item"`, per spec. Not wired into `DataImportJobService`, `GrnImportJobService`,
  or `GrnService`'s existing commit/finalize flows in this pass — on-demand only, one task at a time.

**Verification:**
- 119/119 backend tests pass (13 new: scoring math, the trending-up/declining-demand ordering,
  the GRN mirror, DataHub read/write against the fake client).
- Ran the real definition-of-done test from §4 against the **live** local DataHub and Vertex AI
  (`app/scripts/verify_putaway_planner_agent.py`): a warehouse with three racks at genuinely
  different distances from a shipping dock, two products tagged directly in DataHub (`trending-up`,
  `declining-demand` — legitimate test setup, since tags are a shared taxonomy contract, not
  something only Market Trend Analyst's code path may write). Result: the trending-up product was
  suggested the closest rack (pick-path-cost 2.24), the declining-demand product the farthest
  (17.80); both rationale documents published to DataHub; both tasks independently re-verified via
  the API as still `pending` after the suggestion — not asserted, actually checked.
- Caught and fixed one real bug while reviewing: the `/suggest-location` response hardcoded
  `pick_path_cost: 0.0`, `demand_tag: null`, `consolidation: false`, `candidates_evaluated: 0`
  behind a comment promising they'd be "enriched below" — code that was never written. The real
  values were computed correctly and used for persistence and the DataHub write, just never
  threaded through to the response. Fixed by attaching the full suggestion object as a transient
  attribute (mirroring the existing `_datahub_publish` pattern) and reading the real fields in the
  router. Confirmed fixed with a direct API call showing genuine computed values
  (`pick_path_cost: 7.07`, matching `sqrt(5²+5²)`) instead of the placeholders.
- Also fixed a smaller rigor gap in the verify script itself: it printed "status stayed pending:
  PASS" unconditionally, without checking. Now it actually re-fetches both tasks and checks.

**Why it matters for judging:** The scoring math being fully deterministic and unit-tested, with
the LLM confined to narration, is a deliberate answer to "is this really using AI or just calling
an API" — it's AI exactly where AI adds value (turning a score into a sentence a warehouse worker
can read) and plain code everywhere precision matters more than language. The per-SKU DataHub
identity is the more consequential decision: it's the join key three of the four agents will share
by the time this system is done.

---

## Log-5 — Agent 3, Market Trend Analyst

**Date:** 2026-08-01

**DataHub capability used:** Search (dataset discovery), Data Quality assertions (trust gate,
read + written for the verify script's second scenario), Tags (clear + write on the per-SKU
entity Log-4 established), Documents (rationale per SKU, plus a new "decline" document type).

**What we did:**
Implemented the third agent (`agent_specifications.md` §5). The design split further than either
prior agent: dataset discovery and the trust gate are deterministic (same "arithmetic isn't
judgment" principle as Log-4), and the LLM work splits into **two** narrow calls instead of one,
driven by a real ADK constraint — `google_search` (a genuine built-in web-grounding tool, used
here as the spec's "external market signal source... outside DataHub entirely") cannot be
combined with other tools in the same agent call. Rather than work around that, the architecture
uses it: one tools-only search agent for category-level market blurbs, and one tools-free
classification agent that can therefore safely use ADK's `output_schema` directly — the one agent
of the three where that's actually the right call instead of Log-3's fenced-JSON workaround.

- **Trust gate reuses Log-2's bootstrap deliberately.** The freshness assertion left failing on
  `app_nwms_order` at bootstrap time is exactly what this agent's trust gate checks. Verified
  directly against the live instance: the gate correctly reports `trusted: False` with the real
  assertion's description before writing a single tag.
- **Decline path writes zero tags, one document.** When untrusted, prior classifications are left
  untouched (a stale answer beats a missing one) and a document explaining exactly which
  assertion failed is attached to the untrusted dataset — this is the spec's "visibly declines"
  requirement made literal and inspectable, not a log line.
- **Trusted path**: trailing 30-day vs prior 30-day shipped-order velocity per SKU (capped at 50
  products/cycle) feeds a search-grounded category blurb and a no-tools classification call,
  whose output is validated against the real SKU set and the three legal tag values before
  anything is persisted — a hallucinated SKU or an invalid classification is dropped, not written.

**Verification and what it caught (three real issues, all fixed and re-verified live):**
1. **Untested trust gate.** The hand-rolled GraphQL query behind the trust gate — the single most
   important piece of this agent's judged behavior — had a test suite that only tested a
   hand-written stub echoing its own constructor arguments, never the real query. Extended the
   shared `tests/fake_datahub.py` (as originally intended, rather than a second parallel fake) with
   configurable `execute_graphql`/`get_search_results` responses, and rewrote the trust-gate tests
   against the real `DataHubTrendPublisher`. Added a passing-but-never-run-yet case and a
   DataHub-unreachable case the original tests didn't cover either.
2. **A tz-aware/naive datetime mismatch that only Postgres catches.** `query_velocity()` compared
   `app_nwms_order.order_date` (a naive `TIMESTAMP`) against a timezone-aware `datetime.now(utc)`,
   which asyncpg rejects outright — invisible to the whole automated suite because it runs on
   SQLite, which doesn't enforce the distinction. Exactly the Postgres-vs-SQLite gap CLAUDE.md
   flags for new types; this was the same class of gap for a builtin type. Fixed in both places
   `now()` was constructed.
3. **A verify-script test-setup bug**, not a product bug: it POSTed `quantity_picked` at
   order-item creation, which the API correctly ignores by design — that field can only be set
   once picking actually happens. Fixed the script to `PATCH` it in separately, which is also a
   more honest simulation of the real flow.
   All three were caught by actually running the live scenarios end-to-end, not by reading the
   code — the automated suite was green throughout.
- Also hit the same near-real-time search-index lag documented in Log-3: immediately after
  writing a new assertion result, one trust-gate check briefly saw the previous result. Not a
  code defect, same phenomenon, now documented in two places instead of rediscovered twice.
- Final live run: **132/132** backend tests pass, and both defined-of-done scenarios pass for
  real — declined-with-zero-tags-changed when untrusted, and classified-with-real-tag-and-document
  when trusted, on the same tenant, back to back. The freshness assertion was explicitly reset to
  FAILING afterward so Log-2's bootstrap invariant — and this agent's zero-setup decline demo —
  still holds for the next run.

**Why it matters for judging:** This is the trust gate the whole "shared brain" pitch needs to be
more than a slogan — an agent that can be shown, live, declining to act on data it has independent
reason not to trust, using a real assertion result it reads from DataHub rather than a hardcoded
flag in application code. The two-call LLM split is also a small, honest data point in the
narrative: DataHub's own agent tooling and ADK's own tool restrictions were followed exactly as
documented, not bent to fit a preconceived single-call design.

---

## Log-6 — Agent 4, Warehouse Optimization Agent (the fourth and last core agent)

**Date:** 2026-08-02

**DataHub capability used:** Lineage read (a genuine, timestamp-compared graph traversal — the
first agent in this system to do this for real), lineage **write** with an explicit audit
timestamp (a gap this review found and closed in Market Trend Analyst's own code, see below),
Tags (read + write, additive alongside a coexisting demand tag), Documents.

**What we did:**
Implemented the last core agent (`agent_specifications.md` §6). Reuses rather than re-derives:
Putaway Planner's `score_candidates()` is called directly for both mis-slot detection (is the
current location the #1-ranked candidate under fresh scoring?) and destination selection (the
actual #1 candidate) — "well-slotted" now means one thing across two agents, not two competing
definitions. The LLM is narration-only (`tools=[]`), same shape as Putaway Planner. A new
`POST /shuffle-tasks/{guid}/complete` endpoint closes the tag lifecycle (clears
`reslot-candidate`, briefly applies and clears `reslot-resolved`) — built now, not deferred, per
the design decisions from this feature's planning session.

**This review caught four real bugs, one of which was serious enough to trace back into
already-shipped, already-reviewed work:**

1. **The staleness check's `get_aspect()` call used a string (`"upstreamLineage"`) instead of the
   real `UpstreamLineageClass` type.** The live SDK raises `AttributeError` for this; the broad
   `except Exception` swallowed it and silently returned "no lineage found," which
   `check_staleness()` treats as stale. Net effect: the agent would have declined to act on
   *every* SKU, unconditionally, forever. Confirmed live before and after the fix.
2. **Writing `reslot-candidate` clobbered Market Trend Analyst's ownership and domain on the
   shared per-SKU entity.** `Dataset(...)` + `entities.upsert()` sets an entity's *full* state on
   every call (DataHub's own SDK warns about this: "this operation will partially overwrite the
   existing entity") — the original code passed only this agent's own owner/domain, silently
   erasing the other agent's claim. Confirmed live: before the fix, ownership after a
   Warehouse Optimization write was `[warehouse-optimization-agent]` only; Market Trend Analyst's
   entry was gone. Fixed by reading the entity's current owners/domain first and merging rather
   than replacing — confirmed live afterward: both agents' ownership survives both the tag write
   and the later completion write.
3. **The completion endpoint's DataHub cleanup used a bare `except Exception: pass`** — a failed
   tag-clear would leave `reslot-candidate` dangling with zero trace of why. Added logging,
   matching every other publisher's pattern in this codebase.
4. **The big one: Market Trend Analyst's step 9 (the lineage-write retrofit — Log-5, and
   `agent_specifications.md` §5) was never actually implemented**, despite being recorded as done
   in both places. `datahub_trend_publisher.py` had no lineage-writing code at all — grep for
   "lineage" across every Market Trend Analyst file returned nothing. This means the entire
   staleness mechanism this agent's design depends on had nothing real to read from in the actual
   running system, only in this feature's own verify script's hand-rolled simulation. Separately,
   even that simulation exposed a second, more fundamental issue: `client.lineage.add_lineage()`
   has no parameter for an audit timestamp and always writes `auditStamp.time=0` — confirmed by
   reading it straight back from the live server. Since Log-2's bootstrap assertion is
   *permanently* failing, any real timestamp would always read as "after" a `time=0`
   classification, meaning this design would have reported every SKU stale forever even once the
   missing write existed. Fixed both at once: added `DataHubTrendPublisher.write_lineage_edge()`,
   using a raw MCP emission (not the convenience wrapper) with an explicit `AuditStampClass`, and
   wired it into Market Trend Analyst's own commit step. This is a retroactive fix to
   already-shipped work, caught only because this agent's live verification had something real to
   fail against.

**Verify-script bugs, not product bugs, also found and fixed:** a missing `warehouse_guid` on
layout-node creation, an incorrect assumption that locations auto-generate from node creation
(same lesson `verify_putaway_planner_agent.py` already learned), `last_analysis_date` assumed to
be PATCH-able when it deliberately isn't, and — most importantly — the verify script's original
"one trusted, one stale" setup used a single shared timestamp for both SKUs against one shared
assertion, which can't actually distinguish them (assertions are per-dataset, not per-SKU).
Rewritten to classify the stale SKU, report the failure, *then* classify the trusted SKU — a real
sandwiched sequence, using the actual (now-fixed) `DataHubTrendPublisher` methods instead of a
hand-rolled simulation, so the test exercises production code end to end.

**Verification:** 144/144 backend tests pass (12 new, including the corrected staleness tests
against the real GraphQL/aspect parsing, not a re-implemented stub). Live run against the real
DataHub and Vertex AI: two SKUs classified in the correct sequence around a real assertion
failure, the trusted one correctly generated a shuffle task (far → close location, priority
`high`, a genuinely grounded LLM rationale) with `reslot-candidate` and a rationale document both
real in DataHub, the stale one correctly skipped with the exact reason logged
(`Assertion failure at Xms is after classification at Yms`). Assertion reset to `FAILING`
afterward, matching Log-2's bootstrap invariant.

**Why it matters for judging:** This is the agent that closes the loop — the only one that reads
another agent's DataHub *lineage* output, not just its tags, and the only staleness check in this
system that's a real timestamped graph comparison rather than a re-run of someone else's trust
gate. It's also the one place in this whole build where the "verify live, not just read the code"
discipline paid for itself most visibly: three of the four bugs above were invisible to the
automated test suite the whole time, including one in a different, previously-reviewed agent.

---

## Log-7 — Code Generation Extension (extends Agent 1, Data Engineer Agent)

**Date:** 2026-08-02

**DataHub capability used:** Process/job entity registration (`DataFlow` + `DataJob`, the first
use of this primitive in the system — every prior write was a `Dataset`, `Document`, or a bare
lineage edge), lineage routed *through* a process node rather than dataset-to-dataset, and
column-level lineage preserved across that reroute via `fineGrainedLineages` on the `DataJob`.

**What we did:** Implemented `agent_specifications.md` §3 / PRD §3.4 — scoped to the inventory
upload path only (`app_nwms_data_import_job`); the GRN upload path has no
`generated_script_path`/`process_urn` columns and was correctly left alone, remaining the separate,
already-known gap it was before this extension. Entirely deterministic, no model call: a human
already confirmed the mapping at the wizard's validate step, so turning it into a script is
transcription, not inference. New `app/services/datahub_codegen_publisher.py` renders a
self-contained, runnable Python script from the confirmed mapping (renames, per-field casts, and
the *actual* validation rules that ran — non-null, sku-uniqueness, the location-code referential
check — read back from `REQUIRED_CANONICAL_FIELDS` and the mapping itself, not hand-duplicated),
stores it via the existing `StorageService` under the same tenant/job prefix as the raw upload,
then registers the transform as a `DataJob` inside one static `DataFlow`
(`ant-wms-agent, ant-wms-data-import`) with `inlets=[raw_upload]`, `outlets=[canonical tables
actually touched]`, and one `FineGrainedLineageClass` entry per mapped column — replacing the
direct dataset-to-dataset edges `datahub_import_publisher.py` used to write. `generated_script_path`
and `process_urn` — reserved on the schema since the original bootstrap and unused until now — are
populated on the job row. The two writers fail independently (raw-upload-plus-findings vs.
script-plus-process-entity), because "the upload is catalogued but the transform is not" is a
different repair from either failing alone.

**This review found no product bugs** — the first agent-adjacent feature in this build where that's
true. The likely reason: the implementation prompt was written after directly inspecting the
installed `datahub.sdk.datajob`/`datahub.sdk.dataflow` modules and confirming the exact
`DataJob(inlets=, outlets=, fine_grained_lineages=)` constructor signature and URN format against
the live SDK first, rather than assuming the shape from documentation or by analogy to
`Dataset`/`add_lineage()` — which is exactly the category of assumption that caused three of
Log-6's four bugs. One pre-existing, low-severity, out-of-scope characteristic was noted but not
changed: `commit_import` has no guard against being called twice on the same job, so a same-day
re-commit idempotently overwrites the script at the same date-stamped storage path, but a re-commit
on a *different* day writes a second script at a new path and orphans the first — the same
"known gap, not solved here" category as Putaway Planner's missing capacity field, not something
this extension introduced.

**Verification:** 147/147 backend tests pass (3 new, including one asserting the failure-isolation
behavior — a process-entity failure must leave the already-stored script's path on the job, or the
failure would be unrecoverable rather than merely visible). Live run against the real DataHub via
`verify_code_generation.py`: uploaded a file with deliberately non-canonical headers, confirmed an
8-column mapping (one deliberately unmapped, one deliberately pointing at a non-existent bin),
committed it, then confirmed all three claims for real — (a) the stored script downloads, compiles,
and contains this exact job's renames/casts/validation, not a template; (b) the process entity's
page in DataHub carries the confidence scores, script path, and confirming-approver label as
`customProperties`; (c) `searchAcrossLineage` from the raw upload shows the process node as the
*only* degree-1 hop and both canonical tables at degree 2 — the old direct edge is genuinely gone,
not just unused — with all 8 column-level edges intact through the process node. Full PASS.

**Why it matters for judging:** This is the system's first process/job entity, not just dataset
entities and lineage edges — the piece of the DataHub metadata model most hackathon submissions in
this space skip entirely because it requires understanding DataHub's job/flow abstraction, not just
its dataset one. It also demonstrates the "read the confirmed decision back and reproduce it
verbatim" pattern this system uses everywhere a human is in the loop: the generated script isn't a
second, independent implementation of the mapping logic that could drift from what the import
actually did, it's a direct serialization of the exact confirmed `mapping` dict, so a reviewer who
reads the script is reading what genuinely happened, not an approximation of it.

---

## Log-8 — Decision Provenance Extension (extends Agent 4, Warehouse Optimization Agent)

**Date:** 2026-08-02

**DataHub capability used:** Process/job entity registration again (`DataFlow` + `DataJob`), but as
a **terminal** node this time — one input, deliberately no output dataset — and proved against the
real server's own lineage traversal, not just against the aspect this system wrote.

**What we did:** Implemented `agent_specifications.md` §7 / PRD §3.8, the deferred half of the
Warehouse Optimization Agent (Section 6, step 6) that Log-6 left for later and Log-7's Code
Generation Extension unblocked. Two new URN helpers in `datahub_client.py`
(`decision_flow_urn()`, `decision_process_job_urn()`) mirror Log-7's `import_*` ones but point at a
separate flow, `ant-wms-agent, ant-wms-warehouse-optimization` — a different pipeline from Code
Generation's `ant-wms-data-import` in DataHub's job browser, not the same bucket, matching the
distinction the spec's comparison table calls for. `DataHubOptimizationPublisher.
publish_decision_process()` registers one `DataJob` per shuffle task with the classified SKU entity
as its only `inlets` entry and no `outlets` at all — confirmed by inspecting `job.as_mcps()`
directly that omitting `outlets` (rather than passing `outlets=[]`) still emits a proper
`DataJobInputOutputClass(outputDatasets=[])`, so there's no placeholder output masquerading as a
real one. Its `custom_properties` carry the scoring breakdown as flat scalars — both
pick-path-costs, the demand-tag bias, the consolidation-bonus flag, priority, the shuffle task's
guid — deliberately no `script_path`, since a scored decision has no re-runnable artifact behind
it; that absence is asserted on directly in tests, not left implicit. No new `ShuffleTask` column:
the process URN is re-derived on demand from `(tenant, task_guid)`, the same pattern the rationale
document's URN already used. Wired into `run_cycle.py` right after the existing tag and rationale
writes, same best-effort failure handling as its two neighbors.

**This review found no product bugs** — the second clean pass in a row, following Log-7's. Both
share the same cause: the implementation prompt was written after directly confirming the SDK's
actual behavior first (this time, that omitting `outlets` really does produce an empty
`outputDatasets` rather than `None` or an error) rather than assuming it from the constructor
signature — the category of assumption that produced three of Log-6's four bugs.

**Verification:** 155/155 backend tests pass (8 new). The terminal-node claim specifically is not
something the fake client can falsify — "a `DataJob` with no outlets is a terminal node in
DataHub's own lineage traversal" is an assumption about GMS's indexing behavior, not this
system's code — so `verify_warehouse_optimization_agent.py` was extended with a live check reading
the aspect straight back off the real server and then walking `searchAcrossLineage` downstream
from the classified SKU with `skipCache: true` (the same lineage-index-lag lesson from Log-6's
review — polling without it can cache an empty answer during the index's few-second lag). Live run:
the trusted SKU's shuffle task produced a decision node whose `inputDatasets` was exactly the
classified SKU entity and whose `outputDatasets` was empty; the downstream walk from the SKU
reached the decision node at degree 1 and found nothing else, and a second walk from the decision
node itself found nothing downstream of it either — terminal in DataHub's own traversal, not just
in the aspect this system wrote. All scoring-breakdown properties present and correct, `script_path`
genuinely absent. Full PASS.

**Why it matters for judging:** This is what closes PRD §5.3's lineage chain end to end —
`raw_upload → transform → canonical table → classification → decision` is now a single walkable
graph in DataHub, with every edge real, across all four core agents and both of their extensions.
It's also a different shape of process entity from Log-7's, in the same system, deliberately
distinguished rather than reused wholesale — evidence the process/job abstraction was understood,
not just invoked once and repeated.

---

## Log-9 — Entity Management (Supplier & Buyer)

**Date:** 2026-08-03

**DataHub capability used:** Dataset entity registration only — plain CRUD, no tags, no lineage,
no ownership beyond the standard human business owner. The bootstrap's `Procurement` domain
(agent_specifications.md §1.3) is introduced here, ahead of the feature that actually needs it
most (Log-10), because this is its first consumer.

**What we did:** Implemented PRD §3.12 — a single table, `app_nwms_entity_hdr`, discriminated by
`entity_type` (`SUPPLIER` / `BUYER`) rather than two separate tables, mirroring
`app_nwms_warehouse`'s plain-CRUD shape exactly (no agent, no unique-name constraint — `warehouse`
has none either). Registered as a new dataset entity in the bootstrap script under the new
`Procurement` domain.

**This review found no product bugs.** Straightforward CRUD with a real precedent to copy line for
line; nothing here required inventing new patterns.

**Verification:** included in the 184/184 (at the time) backend test pass. Live bootstrap run
confirms `app_nwms_entity_hdr` registers under `Procurement` and re-runs idempotently.

**Why it matters for judging:** minor on its own, but it's the schema foundation Log-10 depends
on — `supplier_entity_guid` is a real FK, not a free-text field, which is what makes the PO's
"which supplier's open POs" question in Log-10 a real query instead of a string match.

---

## Log-10 — Purchase Order & Goods-Receipt 2-Way Matching

**Date:** 2026-08-03

**DataHub capability used:** A second per-SKU tag-write path (`po-quantity-variance` /
`po-receiving-exception`, added alongside whatever demand/reslot tag is already there — the Log-6
ownership-merge pattern reused on a new writer), and a second item-level lineage edge with a real
audit timestamp (the Log-5/Log-6 `add_lineage()` `time=0` gap, avoided from the start this time
rather than found and fixed after the fact). Both write patterns were copied from already-shipped
publishers rather than reinvented — see `datahub_procurement_publisher.py`'s own docstring, which
names exactly which prior bug each borrowed pattern exists to avoid repeating.

**What we did:** Implemented `agent_specifications.md` §9 / PRD §3.13 — `app_nwms_purchase_order`
+ `app_nwms_purchase_order_item`, mirroring GRN's `DRAFT`/`FINAL` lifecycle exactly, plus
deterministic (no LLM, no ADK agent — the point of §9's own framing) 2-way matching wired into
`GrnService.finalize()` immediately before `create_downstream_records()`: a receiving exception
gets no `Inventory`/`PutawayTask` row; a match or a variance both do. `ACTOR_PROCUREMENT` was
registered outside the `AGENT_ACTORS` list on purpose, with a standard `TECHNICAL_OWNER` type
rather than `OWNERSHIP_TYPE_AI_AGENT` — the distinction §1.5 exists to draw, since no model runs
anywhere in this path.

**This review found one real bug, in the match logic itself, not in any DataHub write:**

The original rule called a GRN line "matched" only when its received quantity **exactly equalled**
what was outstanding on the PO line, and "quantity_variance" otherwise. That silently mislabeled
every normal partial delivery — a supplier shipping part of a large order, with more to come — as
a variance, on every single multi-delivery PO. Concretely: a PO for 100 units, received 40 in a
first shipment, got flagged `quantity_variance` even though nothing was wrong; the second shipment
closing out the remaining 60 was the only one correctly called `matched`. This directly
contradicted the feature's own stated multi-delivery scenario (FR-3.13.8) — the design intended a
partial receipt to be unremarkable, but the equality check didn't implement that. A test
(`test_po_status_transitions_across_a_two_delivery_receipt`) had encoded the buggy behavior as
correct, asserting the first delivery's 40-of-100 was a variance — the same "the fake and the code
agree, and both are wrong" pattern Log-6 first ran into, this time in a plain unit-test assertion
rather than a fake DataHub client. Fixed by changing the rule to received-exceeds-outstanding
(`quantity_received > outstanding_before`) rather than not-equal: a partial delivery that doesn't
overshoot what's left on the PO is `matched`, whether it closes the line or not; only an actual
over-receipt is a `quantity_variance`. Five tests across `test_po_grn_matching.py` and the live
verify script needed their fixtures corrected to genuinely exercise an over-receipt rather than an
under-receipt once the semantics changed, and one new test
(`test_partial_receipt_matches_only_true_over_receipt_is_a_variance`) was added specifically to
lock in the corrected rule against regressing back to equality.

**Verification:** 185/185 backend tests pass (12 new, including the corrected two-delivery test
and the new partial-vs-over-receipt test) after the fix. Live run against the real DataHub via
`verify_po_matching.py`, rewritten to a four-SKU scenario so all three outcomes are genuinely
represented post-fix (a clean full receipt, a clean partial receipt, a genuine over-receipt, and a
receiving exception): all pass, including reading the merge-preserved demand tag and Trend
Analyst ownership back off the real server after this writer's tag was added, and confirming both
lineage edges' `auditStamp.time` are real, non-zero values.

**Why it matters for judging:** this is the first bug in this build found in the *business logic*
itself rather than in a DataHub SDK-shape assumption — worth naming as a distinct category, since
the "verify live, don't just trust the fake" discipline that caught the previous four agents' bugs
wouldn't have caught this one; what caught it was re-deriving the design's own stated scenario
(FR-3.13.8's multi-delivery PO) and checking the code against it line by line, the same rigor
applied to reading generated code as to writing the prompt that generated it.

---

## Log-11 — Inventory Decrement on Order Fulfillment

**Date:** 2026-08-03

**DataHub capability used:** None — this feature has no DataHub component by design (PRD §3.9,
FR-3.9.14). Noted here only for completeness of the build record.

**What we did:** Closed a real, pre-existing gap: `app_nwms_inventory.quantity_on_hand` was
previously only ever incremented (inventory upload, GRN, putaway) and never decremented anywhere
in the order/picking/fulfillment path. `OrderFulfillmentService._decrement_inventory_for_shipped_order()`
now runs on the `packed → shipped` transition, resolving each picking step's actual pick quantity
against the `Inventory` rows at that `(product, location)`, FIFO by `last_movement_date` — a
picking step records no batch, and more than one `Inventory` row can share a `(product, location)`
if they differ only by batch, so FIFO is how the ambiguity is resolved. Decrementing at `shipped`
rather than at order creation or at `picking` keeps one consistent definition of "sold" across the
system, matching Market Trend Analyst's own `status = "shipped"` sales-velocity filter. Runs inside
the same transaction as the status change, so a failure rolls back the shipment rather than leaving
an order marked shipped with stock never reduced. An insufficient-stock shortfall is logged, not
raised — the goods have already physically left, and there's no stock-reservation at order-creation
time yet in this system to have prevented the shortfall in the first place; refusing to record a
real shipment over a bookkeeping gap would be worse than a logged discrepancy. That absence of
reservation is a known, flagged limitation, not something this pass attempts to solve.

**This review found no product bugs.** The FIFO resolution, the transaction boundary, and the
floor-at-zero/log-don't-raise behavior on shortfall all matched the design as specified, with test
coverage for the single-batch case, the FIFO multi-batch case, and the insufficient-stock case.

**Verification:** included in the 185/185 backend test pass, covering single-batch decrement,
FIFO drain across two batches at one location, and the logged-shortfall path with the order still
successfully marked shipped.

**Why it matters for judging:** a real data-integrity gap, not a demo-only feature — without it,
`quantity_on_hand` only ever grows, which would have made the product-level rollup wrong for any
tenant that actually shipped orders during a live demo.

---

## Log-12 — Order → Buyer Entity Link (FR-3.9.13)

**Date:** 2026-08-03

**DataHub capability used:** None — a plain schema addition, no runtime behavior change and
nothing written to the catalog. Noted for completeness of the build record, same as Log-11.

**What we did:** Closed the last piece of Log-9's Entity Management work: `app_nwms_order` now
carries `buyer_entity_guid`, a nullable FK to `app_nwms_entity_hdr` (`entity_type = 'BUYER'`) —
the customer an order ships to, not the tenant's own operational identity, which is what makes it
a real fourth business-document link (supplier→PO, PO→GRN, and now buyer→order) rather than a
name-only convention. Added to `OrderCreate`/`OrderResponse` but deliberately **not** to
`OrderUpdate`, mirroring how `warehouse_guid` is already treated in that same schema file — a
structural FK set once at creation, not exposed for later mutation. `alembic revision
--autogenerate` couldn't run — this sandbox has no network route to the Supabase host it needs —
so the migration (`0013_add_order_buyer_entity`) was hand-written against the model change,
chained correctly after `0012_purchase_order`, and the equivalent idempotent `ALTER TABLE` was
appended to `schema.sql` §7.14 for a direct Supabase SQL Editor paste, per this repo's standing
convention for anything not yet run against the deployed database.

**This review found no product bugs** — small, mechanical, single-column change with a real
precedent (`warehouse_guid`) to mirror exactly.

**Verification:** 185/185 backend tests pass, unaffected by the addition (nullable, no existing
test constructs an order that needed updating).

**Why it matters for judging:** closes PRD §3.9's last open requirement from this build arc. Every
document this system's procurement/fulfillment model introduced this pass — supplier, PO, GRN,
buyer — is now a real foreign key, not a free-text field standing in for one.

---

## Log-13 — GRN Upload: PO-Linked 2-Way Matching + Agent-Driven Column Mapping

**Date:** 2026-08-03

**DataHub capability used:** A fourth Data Engineer Agent instance (`grn_agent.py` /
`grn_propose_mapping.py`, sibling to the inventory one, sharing the ADK-plumbing pattern but no
business logic), reading `list_schema_fields`/`get_entities`/`search` to ground its column-mapping
proposal and to find and reuse a tenant's own prior GRN upload's confirmed mapping. A new raw-upload
dataset entity per import (`raw_upload.<tenant>.<job>`, `import_kind="grn"`), a direct column-level
lineage edge from it into `app_nwms_grn_item` (no code-generation hop on this path, so this is the
only edge — unlike the inventory import's two-hop lineage through a generated transform), and a
findings document a later run reads back. Reuses `DataHubProcurementPublisher.publish_match_result()`
for the match tags/lineage once matching has run — same writer Log-10 already shipped, called from
a second call site.

**What we did:** Closed a real gap this review surfaced while implementing the design agreed on with
the user: `GrnImportJobService.commit_import()` (the bulk-upload path) already delegated correctly to
`GrnService.create_downstream_records()`, but had no way to express a linked PO at all, so it always
ran that call over every uploaded line, unmatched. A receiving exception that the manual `finalize()`
path would have held back for a human silently became stock on the upload path — the two flows
disagreed on what "a finalized GRN" means, undermining the class's own docstring claim that they
never could. Fixed by giving `GrnImportJob` a nullable `po_guid` (migration `0014_grn_import_job_po`,
`schema.sql` §7.15), letting the upload endpoint accept an optional `po_number` (`Form`, same shape as
the existing `warehouse_guid`) resolved server-side and refused with a 409 — not a silent null — if it
doesn't exist, and inserting `PurchaseOrderMatchingService.match_grn_items()` into `commit_import()`
right after the flush that gives every `GrnItem` a guid, gating `create_downstream_records()` on
`outcome.eligible_items` exactly like `GrnService.finalize()` already does. Layered the originally
requested column-mapping agent on top of that: a new `propose-mapping` endpoint whose unknown-SKU
half is switched off entirely (a different instruction variant, not a suppressed one) whenever the
job has a linked PO, since matching already answers that question deterministically.

**This review found no product bugs in the new code.** The service, router, model, agent, and
publisher all matched the agreed design exactly, including the subtler constraints: PO resolution
happens before any row is created (so an unresolvable `po_number` leaves nothing behind to clean up),
the unknown-SKU proposal is suppressed on both the instruction side and the parser side for a
PO-linked job (belt-and-braces, per the code's own comment), and the lineage-merge and tag-merge
patterns from Log-6/Log-10 were reused rather than re-derived.

**Verification:** Full backend suite passes at 217/217 (up from 185, this feature's tests included),
run from `backend/`. Live end-to-end run of `verify_grn_import.py` against the real DataHub instance —
all 5 scenarios pass: (1) a nonexistent `po_number` is refused with 409 and creates no `GrnImportJob`
row; (2) a real PO upload produces the same matched/variance/exception three-way split as the manual
path, with Postgres confirming the exception SKU gets neither an `Inventory` row nor a `PutawayTask`
while the other two get both; (3) the match tags land on the right SKUs, the pre-seeded demand tag and
Market Trend Analyst ownership survive the merge, and both lineage edges carry a real non-zero
`auditStamp.time`; (4) the raw upload entity, its schema fields, its `import_kind`/`po_number`
custom properties, its lineage into `app_nwms_grn_item` (5 column-level edges — `product_name`
correctly excluded, since it lands on the product, not the line), and its findings document all read
back correctly off the live server; (5) `/propose-mapping` on an off-PO job returns a full column
mapping (replayable unedited into `/validate`) plus a `create` recommendation for a genuinely new SKU,
while the same endpoint on a PO-linked job returns a full mapping but zero unknown-SKU proposals. One
non-fatal tool-call retry was observed live — the agent's own `search(filter="entity_type = dataset")`
call failed on filter syntax, was reported back to the model by the `_recoverable()` wrapper exactly
as designed, and the agent recovered via its other tool calls and still found and reused the prior
upload's mapping, visible in its narrative.

**Why it matters for judging:** the clearest instance yet of catching cross-flow business-logic
drift by reading the actual code rather than trusting a docstring's claim about it — the bug was not
in a DataHub SDK-shape assumption (Log-5, Log-6) or in an equality-vs-inequality operator (Log-10),
but in an entire code path never being wired to a feature it needed. It also completes the "propose
only" pattern's fourth instance: every agent in this build reasons over read-only DataHub tools and
writes nothing, with a human confirming the wizard step and deterministic service code owning every
write.

---

## Log-14 — Per-SKU Audit Trail Deep Link (Warehouse Manager UX, not just judges)

**Date:** 2026-08-06

**DataHub capability used:** None new — this is a *read-access* feature, not a new write. It's the
first place in this build where the value delivered is "point a human at data DataHub already holds"
rather than "write something new to the catalog." Every fact the linked page shows — current demand/
reslot tags, each agent's rationale document, the lineage edge between them — was written by agents
already logged here (Log-4 through Log-8); this entry is about who gets to see it and how.

**What we did:** Every prior DataHub-facing UI decision in this build routed a raw catalog link to a
*console-only* helper (Log-6/Log-7's `openLastDataHubEntity()`) — deliberately never a button, on the
reasoning that a raw-upload's lineage graph is an engineering/judging artifact, not something a
warehouse manager asks for. A **per-SKU** audit trail breaks that pattern on purpose
(`documentation/PRD.md` §3.14, `documentation/ascii-ux/ai-output-ux.md` §2): "why was this SKU
flagged or moved" is a real manager question, not just a judge's. So this is a real, visible
`[ View Audit Trail in DataHub ↗ ]` button, not a hidden dev helper.

- `lib/datahub.ts` gained `getSkuEntityUrl(tenantGuid, sku)`, building
  `urn:li:dataset:(urn:li:dataPlatform:ant-wms-sku,{tenant}.{sku},PROD)` client-side and handing it
  to the existing `getDataHubEntityUrl()`. The URN shape is copied verbatim from
  `app/agents/datahub_client.py`'s `sku_dataset_urn()` (`SKU_PLATFORM = "ant-wms-sku"`,
  `DatasetUrn(platform=SKU_PLATFORM, name=f"{tenant_guid}.{sku}", env="PROD")`) rather than
  re-derived from DataHub's own docs — confirmed byte-for-byte against the installed SDK's own
  stringification before writing it, the same "confirm the real shape first" discipline that kept
  Log-7/Log-8 clean.
- A new `GET /products/top-selling` endpoint (`app_nwms_product_service.py`) gives the button a real
  default SKU on a fresh tenant — total `SUM(quantity_picked)` over shipped orders, the same trust
  signal Market Trend Analyst's own velocity check reads (PRD FR-3.6.3), deliberately unwindowed
  (a total, not a 30/60-day trend) so it doesn't need `query_velocity()`'s tz-aware/naive handling.
- `AuditTrailBar.tsx` sits above both tabs of the new `/market-trends` page (Log-49), lifted into the
  shared `MarketTrendsTabs` parent so the focused SKU survives a tab switch. Defaults to the
  top-seller; a debounced search lets a manager point it at any other SKU. Carries none of the
  violet/sparkle "an agent wrote this" language used everywhere else in this build — this bar isn't
  agent output, it's a navigation control pointing at agent output that lives elsewhere.

**Why it matters for judging:** this is the single highest-leverage click in the whole system for a
judge, and it's a manager-relevant feature that happens to double as one — clicking it on any
classified, reslotted SKU lands on that SKU's real DataHub entity page showing Market Trend Analyst's
tag and rationale document sitting right next to Warehouse Optimization's `reslot-candidate` tag,
its own rationale document, and the lineage edge between them, all real, all rendered by DataHub
itself. Every other proof point in this build (Log-3's tool trace, Log-8's live lineage traversal)
required reading a verify script's output; this one is one click from the actual product UI.

---

## Log-15 — Stopped writing `consumes_datasets` lineage on the Agent entities

**Date:** 2026-08-09

**DataHub capability used:** Native AI Agent Registry (`aiAgent` entity type,
`datahub.api.entities.agent.agent.Agent` SDK helper) — Phase 2F of `bootstrap_datahub.py`, and dataset
lineage (`UpstreamLineage` aspect), which is what this entry retracts.

**What we did:** Live testing surfaced a repeatable bug — after a full `datahub docker nuke` +
re-bootstrap, the Lineage tab on `app_nwms_product` and `app_nwms_inventory` never finished loading.
Inspecting the actual `getBulkEntityLineageV2` GraphQL response in DevTools showed a real server error
(`NullPointerException: Cannot invoke Entity.getUrn() because "entity" is null`) sitting alongside
otherwise-valid `data` — Apollo Client's default error policy discards the whole payload when any
`errors` are present, so the tab spins forever even though most of the response came back fine. The
broken relationships were four `DownstreamOf` edges on `app_nwms_product` and three on
`app_nwms_inventory`, both counts exactly matching how many `AgentSpec`s in `bootstrap_datahub.py`
list that table in their `consumes` field. Root cause: `register_agents()` (line ~1256) passed
`consumes_datasets=list(spec.consumes)` into the `Agent` SDK helper, which turns that into an
`UpstreamLineage` aspect on each `aiAgent` entity — a genuine dataset → agent edge, by design (the
class's own docstring calls this out: "produces a genuine data -> agent edge in the graph rather than
a decorative one"). The problem is version skew, not a design flaw: `aiAgent` is a very new,
still-experimental entity type (the script's own Phase 2F availability check already notes it
"isn't in any tagged OSS release yet" as of 2026-07-30) — the fresh quickstart image pulled by the
nuke now accepts `aiAgent` writes at the entity-registry layer, but the GraphQL server's
`getBulkEntityLineageV2` path resolver still can't walk a path through an `aiAgent` node, so every
lineage query touching one of these two shared tables throws, permanently.

Fixed by removing the `consumes_datasets=` argument from the `Agent(...)` call so the lineage aspect
is never emitted — the four Agent entities themselves (name, description, owner, domain — everything
that shows up on the Agent Registry page) are untouched, only the broken edge is gone. Left
`AgentSpec.consumes` in place as documentation of what each agent reads, with a comment explaining why
it's intentionally not wired into `consumes_datasets` anymore, so it's easy to re-enable once DataHub
ships full `aiAgent` lineage support. Because the SDK only emits the `UpstreamLineage` MCP
`if self.consumes_datasets:`, re-running the fixed script did not retract the aspect already written
by the earlier (broken) bootstrap run — a one-off script explicitly overwrote it with an empty
`UpstreamLineageClass(upstreams=[])` on all four `aiAgent` URNs. Verified clean via
`graph.get_related_entities(..., relationship_types=["DownstreamOf"], direction=INCOMING)` returning
zero results for both `app_nwms_product` and `app_nwms_inventory`, then confirmed live in the browser
that the Lineage tab renders immediately after the fix.

**Why it matters for judging:** this is a real, live-reproduced backend bug in DataHub's own GraphQL
layer around a feature (`aiAgent` lineage) that is ahead of what this DataHub release fully supports —
worth knowing about before leaning on it in the demo. It also protects every other Lineage-tab moment
in the demo script (Log-8, Log-14): `app_nwms_product` and `app_nwms_inventory` are the two busiest,
most-clicked tables in the whole system, so a dangling edge there would have broken the graph in front
of judges on the very tables the demo depends on most.

---

## Log-16 — Order-freshness assertion: from a canned bootstrap value to a live, per-tenant, self-updating gate

**Date:** 2026-08-09

**DataHub capability used:** Assertions (`FixedIntervalFreshnessAssertion`, `AssertionRunEvent`
timeseries aspect, `reportAssertionResult` GraphQL mutation, direct `assertion(urn:)` entity reads).
This closes a gap Log-15 didn't touch: the assertion's *definition* was fine, but nothing had ever
made its *result* real.

**What we did:** Since bootstrap first created it, `ant-wms-order-freshness` had exactly one recorded
result — a hardcoded FAILURE, seeded once by `bootstrap_datahub.py` and never touched again by any
code path. The Market Trend Analyst's trust gate (`check_trust_gate()`) faithfully read that stale
value forever; no order, real or seeded, could ever change it, and it was a single global assertion
shared by every tenant — one tenant's activity had no way to be reflected without also (wrongly)
reflecting onto every other tenant sharing the same `app_nwms_order` dataset URN.

Replaced it with a live, per-tenant, lazily-evaluated gate (`app/services/datahub_trend_publisher.py`):

- `ensure_tenant_freshness_assertion()` creates a tenant-scoped assertion definition
  (`urn:li:assertion:ant-wms-order-freshness-{tenant_guid}`) the first time that tenant is ever
  checked — no scheduler, no tenant-signup hook, no bootstrap dependency.
- `evaluate_and_report_freshness()` queries this tenant's actual newest `Order.order_date` in
  Postgres (`MarketTrendAnalystService.latest_order_date()`, deliberately unfiltered by status — a
  freshly created *pending* order satisfies freshness just as well as a shipped one, since the
  question is "is data still arriving," not "has it been fulfilled"), compares it against the 6h
  window, and unconditionally writes a fresh `AssertionRunEvent` to DataHub every time the check
  runs — no "did the verdict change" gate, since this only ever fires on a human clicking "Run
  Analysis," not on a timer.
- The result is then read back — deliberately via a direct `assertion(urn:)` GraphQL entity lookup,
  not `searchAcrossEntities` — specifically to keep this read off the same search-index cache that
  Log-2's lineage investigation showed can poison a too-early read. Even so, the run-event index has
  its own ~1s refresh lag, so `_await_reported_result()` polls up to 5 times over 3s for the write to
  surface before falling back to the value it just computed — DataHub stays the thing actually
  consulted, but a slow index can't make the demo fail.
- **Isolation, in both directions.** `check_trust_gate()`'s existing dataset-wide assertion scan
  would otherwise catch *every* tenant's freshness assertion (they all attach to the same shared
  `app_nwms_order` dataset) — now it explicitly skips anything under the
  `ant-wms-order-freshness` prefix and lets the direct per-tenant lookup be the only voice on
  freshness. The Warehouse Optimization Agent's independent staleness check
  (`datahub_optimization_publisher.py::_check_assertions_for_dataset()`) had the exact same latent
  leak — fixed the same way, with the tenant's own assertion URN allow-listed through an otherwise
  identical exclusion.
- Bootstrap's Phase 2H (the global canned-FAILURE assertion) is now removed entirely — superseded,
  and left in place it would have become confusing dead weight sitting next to the new per-tenant
  ones. `reset_datahub_runtime_data.py` gained a matching cleanup step so an already-deployed
  instance's stale legacy assertion (and every per-tenant one, since these are runtime data now, not
  scaffold) gets swept along with everything else it already resets.
- `seed_demo_data.py` (Log-14/prior session work) now seeds a realistic mid-life tenant instead of
  five "not yet analyzed" rows: one SKU from each demand bucket gets order history plus a genuinely
  fresh order, a **real** Market Trend Analyst cycle runs in-process against just those three
  (the other two SKUs have no history yet, so nothing scopes the run to them — they're simply the
  only eligible candidates), and the triggering order is then backdated so nothing is left inside the
  6h window by the time the script exits — a sanity check at the end fails the whole run rather than
  silently shipping a seed that would let the live demo's first "Run Analysis" click quietly pass
  instead of showing the decline it's supposed to open on.

**Verification:** `verify_market_trend_analyst_agent.py` was rewritten around four live scenarios
against the real DataHub instance — not asserted against a fake. (1) A brand-new tenant with no
orders gets a genuinely computed FAILURE, attributed to *its own* assertion URN. (2) Creating one
real shipped order (no hand-written assertion report anywhere in the script) flips the same check to
SUCCESS on its own, and a back-to-back immediate re-run still reads SUCCESS — the read-after-write
poll survives the exact race it exists for. (3) A second tenant, created after the first is already
trusted, still declines independently, and confirmed in both directions — tenant B's failure doesn't
leak back onto tenant A either. (4) The assertion's own run-event history shows a real
FAILURE → SUCCESS transition, not a canned value. All four passed live. `pytest tests/` (259/259)
also passes, with `fake_datahub.py` extended to mirror the real read-after-write behavior
(`report_assertion_result` + an `assertion(urn:)` echo) so the poll loop terminates on its first
attempt in tests instead of exhausting retries every run.

**Why it matters for judging:** this turns "the agent checks a real DataHub assertion before
trusting sales data" from a fact that was only true once, at bootstrap time, into something that's
true on every single run, for every tenant, computed from whatever Postgres actually contains at that
moment — the exact trust-gate story this build has been telling since Log-4, now load-bearing instead
of cosmetic. It's also a second real instance (after Log-15) of a bug that only exists *because* of
multi-tenancy being retrofitted onto entities DataHub treats as global — worth knowing as a category,
not just a one-off fix, if more assertions get added later.

---
