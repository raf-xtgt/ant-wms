# AI-Powered WMS — Agent Specifications

**Purpose of this document:** a platform-agnostic build spec for the four core agents plus two good-to-have features. Any AI coding tool (Claude Code, Kiro, Antigravity, etc.) should be able to implement this using whatever language/SDK it prefers. What matters is that the *behaviors* and *DataHub read/write points* described here are implemented faithfully, not which library does it.

No source code, framework choices, or library names are prescribed in the agent designs below on purpose — that stays deliberate even though implementation has since been decided to use Google's Agent Development Kit (ADK). ADK-specific structuring (agent classes, tool definitions, session state) belongs in a separate, implementation-facing companion doc, not here; this document should stay the thing you'd hand to a *different* framework if you ever needed to.

**Grounding note:** this revision replaces every placeholder table/field name (`wms.inventory`, `wms.orders`, `wms.floor_layout`, `wms.shuffle_tasks`) from the original draft with the actual tables in `schema.sql`. Two things fell out of that pass worth flagging up front:
- `app_nwms_data_import_job` already has `generated_script_path` and `process_urn` columns — the code-generation extension (Section 3) isn't a future add-on to the schema, it's already wired for.
- `app_nwms_wh_layout_node` already stores `x`/`y` grid coordinates for every zone/rack. That's a genuine, schema-native way to derive "pick path cost" (distance from a location to the nearest shipping/packing zone) without inventing a new column — see Section 6.
- Conversely, **no table stores a location's storage capacity**. Nothing in the current schema — agentic or manual — can check whether a suggested/confirmed location actually has room before assigning stock to it. This is a pre-existing gap in the already-built manual "Assign Location" flow too, not something the Putaway Planner Agent introduces; flagged here rather than silently worked around.

---

## 0. Shared Architecture & the One Rule That Matters

Two separate stores, always:

| Store | Holds | Example |
|---|---|---|
| **Postgres** | Operational rows — the actual data of record | inventory quantities, orders, bin locations, shuffle tasks |
| **DataHub** | Metadata *about* that data — schema, meaning, trust signals, and agent findings | canonical schema, glossary, lineage, tags, ownership |

**The one rule:** every agent must both **read from** and **write to** DataHub. An agent that only queries DataHub for context and never updates it is a lookup table with extra steps. An agent that only writes to DataHub without ever reading another agent's prior output is just logging, not a shared brain.

The loop this system is built around, with the Putaway Planner Agent now in it:

```
Data Engineer Agent          →  writes canonical product/inventory rows + lineage + quality notes
        ↓ (DataHub read: new inventory needing a location)
Putaway Planner Agent        →  reads demand-classification tags (if any) + floor layout,
                                 writes suggested location + confidence + rationale
        ↓ (DataHub read, independently of the above)
Market Trend Analyst         →  reads canonical schema + freshness, writes demand tags
        ↓ (DataHub read)
Warehouse Optimization Agent →  reads demand tags + lineage, writes reslot tags + tasks
        ↓ (DataHub read)
Floor-plan Heatmap           →  reads reslot/demand tags, renders them spatially
```

Note the Putaway Planner Agent's position is **not** strictly sequential before Market Trend Analyst — it reacts to newly-received inventory (from the Data Engineer Agent's commit or a finalized GRN) whenever that happens, independent of the demand-classification cycle. It *optionally* consults whatever demand tag already exists on a product (if Market Trend Analyst has run before) to bias placement toward a faster or slower pick zone, but a brand-new product with no classification yet still gets a perfectly good placement from pure pick-cost/consolidation heuristics. Each arrow above is still a DataHub read of another agent's DataHub write — that's the thing to protect while building. If time pressure ever tempts you to have one agent read another's output straight out of Postgres instead of through DataHub, that's the corner *not* to cut.

---

## 1. Prerequisite: DataHub Bootstrap

This must exist **before** any agent can run. It's shared infrastructure, not part of any one agent — build it first.

### 1.1 Dataset entities to register (mirroring the real Postgres tables)

| Dataset entity | Represents | Key fields to declare |
|---|---|---|
| `app_nwms_product` | SKU master, incl. demand classification | `sku`, `name`, `category`, `unit_cost`, `reorder_point`, `demand_classification`, `demand_rationale`, `last_analysis_date` |
| `app_nwms_inventory` | On-hand stock by location + batch | `product_guid`, `batch_guid`, `layout_node_location_guid`, `quantity_on_hand`, `last_movement_date` |
| `app_nwms_wh_layout_node` | Zones/racks/shelves (parent geometry) | `warehouse_guid`, `floor_guid`, `category`, `type`, `x`, `y`, `w`, `h`, `row_code`, `aisle_code` |
| `app_nwms_wh_layout_node_location` | Specific bins within a node | `layout_node_guid`, `location_code`, `row_code`, `aisle_code`, `shelf_number`, `bin_number`, `status` |
| `app_nwms_order` / `app_nwms_order_item` | Outbound order history (sales signal) | `order_number`, `channel`, `status`, `order_date`; item: `product_guid`, `quantity_requested`, `quantity_picked` |
| `app_nwms_putaway_task` | Placement work for unallocated stock | `product_guid`, `warehouse_guid`, `source`, `quantity`, `suggested_location_guid`, `ai_confidence`, `ai_allocation_rationale`, `status` |
| `app_nwms_grn_item` | Received goods line items, now matched against a PO when one exists | `product_guid`, `batch_number`, `quantity_received`, `target_location_guid`, `ai_confidence`, `ai_allocation_rationale`, `po_guid`, `matched_po_item_guid`, `match_status` |
| `app_nwms_shuffle_task` | Generated relocation tasks | `product_guid`, `from_location_guid`, `to_location_guid`, `reason`, `priority`, `status` |
| `app_nwms_entity_hdr` | Supplier and buyer master records | `entity_type` (`SUPPLIER` / `BUYER`), `name`, `address`, `phone`, `email`, `status` |
| `app_nwms_purchase_order` | Outbound PO to a supplier — what's expected before goods arrive | `po_number`, `supplier_entity_guid`, `warehouse_guid`, `status`, `doc_status` |
| `app_nwms_purchase_order_item` | PO line items — the expected quantity per SKU that a GRN gets matched against | `po_guid`, `product_guid`, `quantity_ordered`, `quantity_received` |

Each field should carry a description and, where applicable, be linked to a glossary term (below) — this is what lets the Data Engineer Agent map ambiguous incoming column names to the *right* concept instead of a same-ish-sounding one.

### 1.2 Glossary terms to define

`SKU` (`app_nwms_product.sku`), `Reorder Point` (`app_nwms_product.reorder_point`), `Bin Location` (`app_nwms_wh_layout_node_location.location_code`), `Unit Cost` (`app_nwms_product.unit_cost`), `Demand Classification` (`app_nwms_product.demand_classification`) — one sentence definition each, attached to the matching field(s).

Two terms from the original draft are **derived values, not stored columns** — define them as glossary terms anyway (agents need a shared definition of what they mean), but their definition should say how to compute them, not where to read them:
- **Pick Path Cost** — distance from a storage location's parent `app_nwms_wh_layout_node`'s `(x, y)` to the nearest zone of `type IN ('shipping', 'packing-station')` in the same warehouse/floor. Lower distance = lower cost = faster to pick from.
- **Inventory Aging** — `now() - app_nwms_inventory.last_movement_date` (or `created_date` if it's never moved) for a given inventory row.

### 1.3 Domains to define

`Inventory`, `Demand Forecasting`, `Warehouse Ops`, `Procurement` — used to group entities so the catalog stays navigable, and so a judge browsing the DataHub UI can immediately see the system's shape. `Procurement` is the newest: PO and receiving-match entities don't fit any of the other three (they're not product/stock master data, not demand signal, not physical floor work) — see Section 9.

### 1.4 Tag taxonomy — define once, reuse everywhere

This table is the contract between all four agents. Get the names right now; inconsistent tag naming later is exactly the kind of drift that makes a multi-agent system feel like disconnected prompt monoliths instead of one system.

| Tag | Written by | Read by | Meaning | Cleared by |
|---|---|---|---|---|
| `trending-up` | Market Trend Analyst | Putaway Planner, Warehouse Optimization Agent | Demand rising | Next Trend Analyst cycle (replaced) |
| `declining-demand` | Market Trend Analyst | Putaway Planner, Warehouse Optimization Agent | Demand falling | Next Trend Analyst cycle (replaced) |
| `stable-demand` | Market Trend Analyst | Putaway Planner, Warehouse Optimization Agent | No significant change | Next Trend Analyst cycle (replaced) |
| `reslot-candidate` | Warehouse Optimization Agent | Heatmap view, ops UI | A shuffle task has been generated for this SKU | Optimization Agent, on task completion |
| `reslot-resolved` | Warehouse Optimization Agent | Heatmap view (transient) | Task just completed — brief visual confirmation state | Cleared on next cycle |
| `po-quantity-variance` | Procurement matching (deterministic, Section 9) | Heatmap view, ops UI | A GRN line's SKU was on its linked PO, but the received quantity differed from what was ordered | Not automatically cleared — a human resolution on the GRN item clears it |
| `po-receiving-exception` | Procurement matching (deterministic, Section 9) | Heatmap view, ops UI | A GRN line's SKU was not on its linked PO at all | Not automatically cleared — a human resolution on the GRN item clears it |

The last two rows are the only tags in this table not written by an LLM agent — see Section 9's note on why that distinction matters here.

### 1.5 Ownership

Register the Data Engineer Agent, Putaway Planner Agent, Market Trend Analyst, and Warehouse Optimization Agent as distinct **technical owners / actors** in DataHub (custom ownership type: `AI Agent`), separate from any human owners (e.g. `Warehouse Manager` as business owner on `app_nwms_product`). This is what makes the audit trail meaningful: every tag, lineage edge, or document in the system should be traceable to *which* agent produced it and when.

One more actor, deliberately **not** typed `AI Agent`: `ACTOR_PROCUREMENT`, the identity behind Section 9's deterministic PO-vs-GRN matching. It's not an LLM agent — no model call is involved — but it still writes tags and a lineage edge, and the same auditability principle applies: a tag or edge it produced should be traceable to it, not silently attributed to nobody or misattributed to an agent that had nothing to do with it. Use a standard ownership type for it (e.g. `TECHNICAL_OWNER`), not `AI Agent` — the type itself is part of how a reader tells "an LLM decided this" apart from "arithmetic decided this."

---

## 2. Agent 1 — Data Engineer Agent

**Status: Implemented and verified**, both the inventory upload path (Log-3) and the GRN upload path (Log-13). See `documentation/datahub/DATAHUB_BUILD_LOG.md` for what was built on each and how it was verified against the live system. Treat everything in this section as real, existing code — `app/agents/data_engineer/agent.py` / `propose_mapping.py` (inventory) and `app/agents/data_engineer/grn_agent.py` / `grn_propose_mapping.py` (GRN), each with its own DataHub writer (`datahub_import_publisher.py` / `datahub_grn_import_publisher.py`) — to read and reuse, not a spec still to be built.

**The two are deliberately separate agents, not one parameterized by target** (Putaway Planner's GRN-vs-inventory *placement* mirroring is a different thing entirely and doesn't set precedent here). They share the ADK-plumbing pattern — Runner, session service, fenced-JSON-block parsing — but no business logic: a goods-receipt line is a *movement* (a quantity arriving, in a batch, on a date, against an expectation) while an inventory row is a *state*, their canonical fields barely overlap, and only the GRN agent ever has to reason about a linked purchase order. The GRN agent's unknown-SKU judgment call — described below — is switched off entirely, both by which instruction variant it's built with and by the parser discarding the field if volunteered anyway, whenever the GRN upload job has a linked PO (`app_nwms_grn_import_job.po_guid`, Log-13): Section 9's deterministic match answers that question there instead, and a stray LLM recommendation nobody will read is worse than none.

**Purpose:** turn a messy, arbitrary client spreadsheet into clean rows in `app_nwms_product`/`app_nwms_inventory`, grounded against the canonical schema and glossary stored in DataHub — and leave a durable, DataHub-visible record of how and why each mapping decision was made.

**Relationship to the existing manual pipeline:** the upload/staging/commit mechanics already exist and don't need to be rebuilt — `app_nwms_data_import_job` (inventory) and `app_nwms_grn_import_job` (GRN) already handle file storage (`storage_path`), streaming, and a manual `mapping_json`-driven column-mapping wizard. This agent's job is specifically to **propose** `mapping_json`'s content (with a confidence score per field) instead of requiring the human to pick every dropdown from scratch.

**Unknown-SKU handling, revised now that Section 9 exists:** the original plan had this agent also propose a resolution for every unrecognized SKU row (map to an existing product vs. create a new one). That job has mostly moved to Section 9's deterministic 2-way match: once a GRN is linked to a PO, a row's SKU is either on the PO (matched, or a quantity variance if the amount differs) or not (a `po-receiving-exception`) — both are exact comparisons, not a judgment call, so there's nothing left for an LLM to propose. This agent's unknown-SKU proposal is only still relevant for a GRN created **without** a linked PO (an off-PO / ad-hoc receipt, still supported — PRD §3.5's `po_guid` is nullable) — the original catalog-matching behavior described here applies to that case only.

**Trigger:** a file is uploaded via either wizard, at the point the mapping step would otherwise wait on a human to fill in every dropdown.

**Inputs:**
- Raw uploaded file (unknown column names, types, formats) — already staged via `storage_path`
- Canonical schema + glossary already in DataHub (from Bootstrap)
- Any prior mapping history from the same source, if it exists in DataHub

### Workflow

1. **Parse** the raw file into a column preview: header names, inferred types, sample values (this preview step already exists in both wizards — the agent consumes it, doesn't reimplement it).
2. **Register the raw upload** as a new dataset entity in DataHub (e.g. `raw_upload.<tenant>.<job_guid>`), with its detected schema written as that entity's schema fields. *(DataHub write)*
3. **Fetch the canonical target schema** for `app_nwms_product`/`app_nwms_inventory` (or, for GRN uploads, `app_nwms_grn_item`) — field names, types, descriptions — and the glossary term definitions attached to each field. *(DataHub read)*
4. **Check for prior mappings** from this same source (search DataHub for previous `raw_upload.<tenant>.*` entities and their recorded lineage) — reuse a known mapping as a starting point instead of guessing cold. *(DataHub read)*
5. **Propose a column mapping**: raw column → canonical field, with a confidence score per field, using the glossary definitions as the grounding reference. Flag any raw column with no confident match for human review. **Only for a GRN with no linked PO** (`po_guid` is null), additionally propose a resolution (map to existing `app_nwms_product` vs. create new) for every row whose `sku` doesn't already exist — a GRN linked to a PO gets this resolved deterministically by Section 9's match instead, and this step is skipped.
6. **Run data quality checks** against canonical constraints (non-null, type, uniqueness on `sku`, referential check that a supplied `location_code` exists in `app_nwms_wh_layout_node_location`). Produce a structured findings list — this slots into the existing `validation_findings` column.
7. **Human confirmation checkpoint**: surface the proposed mapping and quality findings in the existing wizard's Validation/Confirm steps for a human to approve or correct low-confidence fields before anything is committed. (This is a trust feature, not a limitation.)
8. **On confirmation, commit** (reusing the existing commit logic in `DataImportJobService`/`GrnImportJobService`):
   - Write the clean, mapped rows into Postgres.
   - Write **column-level lineage** from `raw_upload.<tenant>.<job_guid>` → `app_nwms_product`/`app_nwms_inventory` (or `app_nwms_grn_item`), one edge per mapped field. *(DataHub write)*
   - Attach a **document / structured note** to the raw upload entity summarizing what was found and how it was resolved (e.g. "3 columns auto-mapped at >90% confidence, 1 column manually corrected, 2 rows rejected for missing SKU"). *(DataHub write)*
   - Any human corrections made in step 7 become part of what's persisted — this is what step 4's future reuse depends on.

### DataHub capabilities used

- **Search** — find the canonical schema entity and prior mapping history from the same source
- **Schema retrieval** — read the canonical target schema
- **Business Glossary** — read term definitions to ground the mapping decision in meaning, not just naming similarity
- **Dataset registration** — write the raw upload as a first-class entity
- **Lineage (write)** — column-level edges from raw upload to the canonical target
- **Documents / custom properties (write)** — persist the quality findings and mapping rationale
- **Ownership** — tag the resulting dataset version with the Data Engineer Agent as technical owner, and the confirming human as approver

### Outputs / artifacts

- Clean rows in `app_nwms_product`/`app_nwms_inventory` (Postgres)
- A new dataset entity + lineage edges + findings document in DataHub
- (See Section 3 for the code-generation extension)

### Definition of done

Upload the same messy file twice with a deliberately different but semantically equivalent column layout (e.g. `"Qty On Hnd"` vs `"Quantity Available"`) and confirm: (a) both map to the same canonical field, (b) the second run's proposal is visibly informed by the first run's confirmed mapping, (c) both runs are independently visible as lineage edges in the DataHub UI.

---

## 3. Good-to-Have — Code Generation (extends the Data Engineer Agent)

**Status: Implemented and verified**, scoped to the inventory upload path (the GRN upload path
has no `generated_script_path`/`process_urn` columns and remains a separate, still-open gap — see
Section 2's status note). See `documentation/datahub/DATAHUB_BUILD_LOG.md` Log-7. This unblocks
Section 7 (Decision Provenance)'s process-entity pattern.

**Purpose:** stop treating the mapping/cleaning transform as an invisible one-off. Emit it as a real, reviewable artifact, and represent it as a first-class *process* node in the lineage graph.

**Already wired for in the schema:** `app_nwms_data_import_job` has `generated_script_path` and `process_urn` columns sitting unused — this extension's job is to populate them, not to design new storage for its output.

**Not the same pattern as Section 7:** Section 7 (Decision Provenance, extends the Warehouse Optimization Agent) reuses the process-entity primitive introduced here but for a fundamentally different kind of node — a one-time scored decision with no re-runnable artifact, not a transform script. It has no `script_path` equivalent and no output dataset. Read Section 7's comparison table before assuming the two are interchangeable.

**Trigger:** immediately after step 7's human confirmation in Section 2.

### Workflow

1. Generate a single, self-contained, human-readable transformation script that deterministically reproduces *this specific import's* mapping and cleaning rules (column renames, type casts, validation rules).
2. Save it as a versioned file (e.g. named by tenant + job guid + date) into the project's repository, and record its path in `app_nwms_data_import_job.generated_script_path`.
3. Register the transform itself as a **process entity** in DataHub (a "data job," distinct in kind from a dataset) with properties: generated-by, timestamp, confidence scores, mapping decisions, and a reference to the saved script. Record the resulting entity URN in `app_nwms_data_import_job.process_urn`.
4. Rewrite the lineage from Section 2 to route *through* this process entity rather than going straight dataset-to-dataset:

   `raw_upload.<tenant>.<job_guid>` → **[transform process entity]** → `app_nwms_product`/`app_nwms_inventory`

### DataHub capabilities used (in addition to Section 2's)

- **Process/job entity registration**
- **Lineage via a process node** rather than a direct dataset-to-dataset edge

### Outputs / artifacts

- A committed script file in the repo, per import, referenced by `generated_script_path`
- A process entity in DataHub (its URN stored in `process_urn`) sitting in the lineage graph between the two datasets it connects

---

## 4. Agent 2 — Putaway Planner Agent

**Status: Implemented and verified**, both trigger sources (`inventory_upload` and `grn_item`). See `documentation/datahub/DATAHUB_BUILD_LOG.md` Log-4. The scoring logic in step 3 below (`app/agents/putaway_planner/suggest_location.py`: pick-path-cost + demand-tag bias + consolidation bonus) is real, tested code — the Warehouse Optimization Agent (Section 6) is specified to reuse these exact criteria, not redefine them, so read that file before implementing Section 6's mis-slot scoring.

**Purpose:** suggest a storage location for newly-received or newly-uploaded stock that has no location yet, populating the `suggested_location_guid` / `ai_confidence` / `ai_allocation_rationale` columns that `app_nwms_putaway_task` (and `app_nwms_grn_item`) already reserve for exactly this. This is the agent the PRD's §3.5 note flags as previously unowned — Warehouse Optimization (Section 6) only *reslots stock that's already placed*; this agent handles the *first* placement.

**Relationship to the existing manual flow:** the "Assign Location" action in the Putaway tab already exists and already writes to these same fields — this agent doesn't replace that human action, it **pre-fills** it. A suggestion here still leaves `app_nwms_putaway_task.status = "pending"` (never jumps straight to `"allocated"`); a human still has to review and confirm via the same modal, now pre-populated with a suggestion, confidence score, and rationale instead of a blank search field. Same human-confirmation philosophy as Agent 1.

**Trigger:** a new `app_nwms_putaway_task` row is created with `status = "pending"` — from the Data Engineer Agent's inventory-upload commit, or a finalized GRN. Can run per-task (event-driven) or batched per commit.

**Inputs:**
- Postgres: the pending task's `product_guid`/`warehouse_guid`; candidate `app_nwms_wh_layout_node_location` rows (`status = "active"`) in that warehouse, joined to their parent `app_nwms_wh_layout_node` for `(x, y)`; existing `app_nwms_inventory` rows for the same product (to check whether it's already stored elsewhere, for consolidation)
- DataHub: the product's current demand-classification tag, if one exists (read — not the Postgres column, to keep the handoff going through DataHub rather than a cross-agent Postgres read)

### Workflow

1. **On trigger**, load the pending task and its product/warehouse.
2. **Check for an existing demand tag** on the product in DataHub. *(DataHub read)* If `trending-up`, bias candidate scoring toward lower pick-path-cost (fast-pick) zones; if `declining-demand`, bias toward higher-cost (back/slow) zones; if no tag exists yet (product never classified), skip the bias entirely — score on pick-cost and consolidation only.
3. **Score every active candidate location** in the task's warehouse: pick-path-cost (distance from the location's parent node's `(x, y)` to the nearest `shipping`/`packing-station` zone node — see Section 1.2), adjusted by the demand bias from step 2, with a bonus for locations already holding the same product (consolidation).

   **Known gap, not solved here:** no column anywhere stores a location's storage capacity, so this scoring cannot check whether a candidate has room left. This mirrors a gap already present in the manual "Assign Location" flow — flagged, not silently patched, since fixing it means a schema decision (a capacity field, and where quantity-committed-so-far gets tracked) that's bigger than this agent's scope.
4. **Pick the top-scored candidate.** Compute a confidence score reflecting how decisively it beat the runner-up and how much consolidation/demand signal was available (a product with an existing location and a fresh demand tag yields a high-confidence suggestion; a brand-new product with no tag and many similarly-scored empty locations yields a low one).
5. **Write the suggestion**: `suggested_location_guid`, `ai_confidence`, `ai_allocation_rationale` on the `app_nwms_putaway_task`. If `source = "grn_item"`, mirror the same three values onto the linked `app_nwms_grn_item` for audit consistency. `status` stays `"pending"`.
6. **Write back to DataHub:** replace (clear-then-write, same pattern as Market Trend Analyst's tag cycling) a document/note on the product entity summarizing the current suggestion — location, confidence, rationale — so "why is this suggested here" stays visible in the catalog, not just in a Postgres column. *(DataHub write)*

### DataHub capabilities used

- **Tags (read)** — demand classification, if present
- **Documents / custom properties (write)** — current suggestion rationale on the product entity

### Outputs / artifacts

- `suggested_location_guid` / `ai_confidence` / `ai_allocation_rationale` populated on `app_nwms_putaway_task` (and mirrored on `app_nwms_grn_item` when applicable) — ready for a human to confirm via the existing Assign Location UI
- A rationale document on the product entity in DataHub

### Definition of done

Create two pending putaway tasks for the same warehouse: one for a product tagged `trending-up`, one for a product tagged `declining-demand`. Run the agent and confirm the `trending-up` product's suggested location has a demonstrably lower pick-path-cost (closer to shipping) than the `declining-demand` product's.

---

## 5. Agent 3 — Market Trend Analyst

**Status: Implemented and verified**, including step 9's lineage-write retrofit. See `documentation/datahub/DATAHUB_BUILD_LOG.md` Log-5. The Warehouse Optimization Agent's staleness check (Section 6, step 2) depends on this agent's step 9 having already run for a tag to be checkable — if a SKU's demand tag predates this retrofit, it has no lineage edge to walk and Section 6 should treat that the same as "no prior classification," not as an error.

**Purpose:** classify each SKU's demand trajectory using internal sales data *whose trustworthiness is checked against DataHub first*, combined with an external market signal — and persist the verdict back into the catalog.

**Trigger:** scheduled run (e.g. daily/weekly) or on-demand.

**Inputs:**
- Internal: `app_nwms_order` + `app_nwms_order_item` (only orders with `status = "shipped"` represent completed sales velocity — `pending`/`picking`/`packed` orders haven't actually sold yet and would overstate demand if counted)
- DataHub: freshness, ownership, and any existing quality signal on `app_nwms_order`/`app_nwms_order_item` (including anything the Data Engineer Agent left behind, if orders are ever bulk-imported the same way inventory is)
- External: web/trend signal source (outside DataHub entirely)

### Workflow

1. **Discover the right dataset(s)** by searching DataHub (e.g. for "order," "sales") rather than hardcoding table names. *(DataHub read)*
2. **Trust check before querying:** inspect `app_nwms_order`/`app_nwms_order_item`'s DataHub metadata — freshness, owner, existing quality findings. If stale or previously flagged, mark this cycle's output as low-confidence rather than proceeding as if the data were fine. *(DataHub read)*
3. **Query Postgres** for per-SKU sales velocity: `SUM(quantity_picked)` grouped by `product_guid` over a trailing window, filtered to `app_nwms_order.status = "shipped"`.
4. **Query the external trend signal source** per product/category.
5. **Synthesize** a classification per SKU — `trending-up`, `declining-demand`, or `stable-demand` — with a short rationale.
6. **Clear this agent's previous cycle's tags** on entities it's about to re-classify, before applying new ones. *(DataHub write)*
7. **Write the new classification tag** to each analyzed product entity, and update `app_nwms_product.demand_classification`, `demand_rationale`, `last_analysis_date` in Postgres in the same cycle. *(DataHub write)*
8. **Attach the rationale** as a short document/note on the entity. *(DataHub write)*
9. **Write a lineage edge** from the source dataset(s) queried in step 1 (`app_nwms_order`/`app_nwms_order_item`) to the classified product's DataHub entity. *(DataHub write)* Added specifically so the Warehouse Optimization Agent (Section 6) has a real edge to walk for its staleness check — without this edge, "walk the tag's lineage back to the source" in Section 6 has nothing to walk.

### DataHub capabilities used

- **Search** — dynamic discovery of the correct internal dataset
- **Metadata read** — freshness, ownership, prior quality findings (trust gate)
- **Tags (read + write)** — read prior cycle's tags to clear them, write the new classification
- **Documents / custom properties (write)** — rationale for each classification
- **Lineage (write)** — one edge per classified product, from its source data to the classification; exists to make Section 6's staleness check a real graph traversal rather than a second copy of this agent's own trust gate

### Outputs / artifacts

- Tags + rationale documents + lineage edges on product entities in DataHub (this *is* the output)
- `app_nwms_product.demand_classification` / `demand_rationale` / `last_analysis_date` updated in Postgres

### Definition of done

Manually mark `app_nwms_order`/`app_nwms_order_item` as stale/untrusted in DataHub, run the agent, and confirm it visibly declines to confidently classify SKUs drawing from that dataset.

---

## 6. Agent 4 — Warehouse Optimization Agent

**Status: Implemented and verified.** This is the fourth and last core agent — all four are now
done. See `documentation/datahub/DATAHUB_BUILD_LOG.md` Log-6, including a note there worth
reading: verifying this agent live surfaced that Section 5's step 9 (lineage write) had actually
never been implemented despite being recorded as done in Log-5 — fixed as a prerequisite for this
agent's own staleness check to have anything real to read.

**Purpose:** turn demand classifications into concrete relocation tasks for stock that's *already placed*, while explicitly checking that the classification it's acting on wasn't built on data that's since gone stale.

**Build sequencing note:** this agent ships in two tiers. The core loop below — tags, shuffle tasks, rationale documents, the literal staleness check, the completion action — is buildable now with no dependency on anything else. One piece, the lineage edge that completes the full `raw_upload → transform → canonical table → classification → decision` graph, is deliberately deferred until *after* the Section 3 Code Generation extension exists (see step 6 below and Section 7, Decision Provenance, for its design). Building a one-off process-entity pattern here first and redoing it once Section 3's real one lands would be wasted work.

**Trigger:** on-demand only for this build, and independently callable — running this agent does not require Market Trend Analyst to have just run, and Market Trend Analyst's cycle does not auto-trigger this one. The original two trigger modes (scheduled cron; event-driven via DataHub Actions on a new tag write) remain the eventual target but aren't built now, the same "no scheduler infrastructure yet" scoping every other agent in this document has followed.

**Inputs:**
- DataHub: current demand-classification tags + the lineage edge Market Trend Analyst now writes alongside each one (Section 5, step 9) + any `reslot-candidate` tags already open
- Postgres: `app_nwms_inventory.layout_node_location_guid` (current location per product/batch), `app_nwms_wh_layout_node.x/y` (for the pick-path-cost calculation defined in Section 1.2), inventory aging (`now() - last_movement_date`)

### Workflow

1. **On trigger**, pull the set of products with a demand-classification tag change since the last run.
2. **Staleness/trust check — literal, timestamp-based:** for each tagged product, follow the lineage edge Market Trend Analyst wrote (Section 5, step 9) back to its source dataset (`app_nwms_order`/`app_nwms_order_item`), and read that dataset's assertion run-event history. If any assertion recorded a `FAILURE` result **after** the tag's own write timestamp, the classification was made on data that has since gone stale — skip acting on that tag this cycle. A source that was already failing *before* the tag was written is a different, separate finding that Market Trend Analyst's own trust gate should already have caught at classification time; this check is specifically about staleness that happened *after* the fact. *(DataHub read — lineage + assertions)*
3. **Cross-reference** each still-trusted tagged product against Postgres: current location (`app_nwms_inventory.layout_node_location_guid`), pick-path-cost of that location, inventory aging. Score whether it's mis-slotted using **the same scoring criteria as the Putaway Planner Agent** (Section 4, step 3: pick-path-cost adjusted by demand-tag bias, with a consolidation bonus) rather than a second, separately-defined rule — a product is mis-slotted if its current location scores worse than what that same scoring would pick fresh, right now, given its current tag. "Well-slotted" should mean the same thing whether Putaway Planner is placing new stock or this agent is judging stock already placed.
4. **Skip products that already have an open `reslot-candidate` tag** from a prior, still-pending run.
5. **Generate a shuffle task** (`from_location_guid`, `to_location_guid`, `product_guid`, `quantity`, `reason`, `priority`) and write it to `app_nwms_shuffle_task`. One task per **(product, from_location)** — aggregated across any batches sharing that location, not one task per `app_nwms_inventory` row. The `to_location_guid` is the best-scoring candidate (excluding the current location) from the same shared scoring as step 3.
6. **Write back to DataHub:**
   - Apply `reslot-candidate` to the product entity. *(DataHub write)*
   - Attach the task's rationale and suggested move as a document/note, referencing the shuffle task's guid. *(DataHub write)*
   - **Deferred until Section 3 exists — see Section 7 (Decision Provenance Extension) for the design:** register the shuffle recommendation as a process entity — named `Decision Provenance`, a distinct kind of process node from Section 3's transform script, not a copy of it — and write a real lineage edge through it, completing the chain named in PRD §5.3. Until Section 3 lands, the document from the previous bullet is the only DataHub-visible link between a classification and the task it produced — a real artifact, just not yet a graph edge.
7. **On task completion:** a dedicated completion action — triggered when a human marks the physical move done (e.g. a `POST .../shuffle-tasks/{guid}/complete`-style endpoint) — clears `reslot-candidate`, briefly applies `reslot-resolved`, and the next cycle clears it. This is in scope for this build, not deferred: without it, `reslot-candidate` tags accumulate and step 4's dedup check eventually blocks everything.

### DataHub capabilities used

- **Tags (read + write)** — read demand tags, write/clear `reslot-candidate` / `reslot-resolved`
- **Lineage (read)** — the literal, timestamp-based staleness check, made possible by Section 5's step 9
- **Documents / custom properties (write)** — task rationale
- **Lineage (write)** — *deferred until Section 3 exists*, see step 6 and Section 7
- **Actions/event trigger** — *deferred*, see Trigger above

### Outputs / artifacts

- Shuffle tasks in `app_nwms_shuffle_task`
- `reslot-candidate` tags + rationale in DataHub (drives Section 8's heatmap)
- A shuffle-task completion action that clears the tag lifecycle
- (Once Section 3 and Section 7 exist) a complete, walkable lineage chain from raw import to relocation decision

### Definition of done

Deliberately stale a demand tag's source dataset in DataHub **after** the tag was written, trigger the agent, and confirm it skips acting on that specific tag while still processing others normally.

---

## 7. Good-to-Have — Decision Provenance (extends the Warehouse Optimization Agent)

**Status: Implemented and verified.** See `documentation/datahub/DATAHUB_BUILD_LOG.md` Log-8. This closes PRD §5.3's lineage chain end to end — every edge in `raw_upload → transform → canonical table → classification → decision` is now real, not just documented.

**Purpose:** complete the lineage chain from raw import through to a warehouse-optimization decision, the same way Section 3 completes it for the Data Engineer Agent's transform step. This is a *different kind* of process entity from Section 3's, not a reuse of it verbatim — a shuffle recommendation has no re-runnable script behind it, only a scored decision. Read the comparison below before implementing.

**How this differs from Section 3's Code Generation Extension:**

| | Section 3 — Code Generation | Section 7 — Decision Provenance |
|---|---|---|
| What the process entity represents | A reusable, re-runnable transform script | A one-time scored decision, not re-runnable |
| Generated artifact | A versioned script file on disk, path recorded in `generated_script_path` | None — the process entity's own properties *are* the artifact |
| Process entity's outputs | A real downstream dataset (`app_nwms_product`/`app_nwms_inventory`) | None — terminal node, no downstream dataset (see step 3 below) |
| DataFlow grouping in DataHub | `ant-wms-data-import` | `ant-wms-warehouse-optimization` |

**Trigger:** immediately after Section 6 step 5 (shuffle task creation), as part of step 6's DataHub writes.

### Workflow

1. Register the shuffle recommendation as a **process entity** (data job), URN-named `reslot-decision-<tenant>-<shuffle_task_guid>`, grouped under a `ant-wms-warehouse-optimization` DataFlow — a distinct DataFlow from Section 3's `ant-wms-data-import`, so the two extensions show up as visibly separate pipelines when browsing DataHub's job list, not one undifferentiated bucket of "process entities."
2. Set its properties: `generated-by` (`urn:li:corpuser:ant-wms-warehouse-optimization-agent`), `timestamp`, `scoring_breakdown` (from-location pick-path-cost, to-location pick-path-cost, demand-tag bias applied, consolidation bonus applied — the real inputs behind the decision, not just its outcome), `shuffle_task_guid` (reference to the Postgres row this decision produced). Deliberately no `script_path` — there is no script.
3. Write a lineage edge with the classified SKU entity as the **only** input to this process entity. The process entity has **no output dataset** — it's a terminal node. A shuffle task is a transient Postgres row, cleared on completion (Section 6 step 7), not a queryable dataset worth minting a permanent DataHub entity for; the process entity's properties from step 2 already record everything a downstream entity would have shown.

### DataHub capabilities used

- **Process/job entity registration** — same primitive Section 3 uses, different property schema, no output dataset
- **Lineage via a process node**, terminal (input only, no outlet)

### Outputs / artifacts

- A process entity in DataHub per shuffle task, grouped under its own `ant-wms-warehouse-optimization` DataFlow, holding the full scoring rationale as structured properties
- A lineage edge from the classified SKU entity into that process entity, completing the walkable chain named in PRD §5.3: raw import → transform → canonical table → classification → decision

---

## 8. Good-to-Have — Warehouse Floor-Plan / Heatmap View

**Purpose:** give judges (and real users) a spatial, live view of the catalog's state.

**Data sources — deliberately split:**
- **Geometry** (`x`, `y`, `w`, `h` per zone/rack, plus each bin's `location_code`) comes from Postgres (`app_nwms_wh_layout_node` + `app_nwms_wh_layout_node_location`) — this never changes at runtime.
- **Color/state** of each shelf comes from DataHub — whether the product(s) currently stored there (via `app_nwms_inventory.layout_node_location_guid`) carry `declining-demand`, `trending-up`, or `reslot-candidate` tags. This is what makes the view DataHub-driven rather than a static map — the same query Warehouse Optimization uses to *read* tags is what feeds this view.

### Behavior

- On load (and on periodic refresh), query DataHub for current tags on every product present in the floor layout, join against its stored location(s) from Postgres, and color each shelf accordingly.
- Clicking a shelf opens a detail panel sourced directly from DataHub: current tags, the rationale document attached by whichever agent set them, and — if available — a lineage trace back to the data that justified the tag.
- As agents run and write new tags, the view should visibly update on next refresh.

### Suggested color legend

| State | Meaning |
|---|---|
| Red | `declining-demand` in a low-cost/fast-pick zone — mis-slotted, action needed |
| Amber | `reslot-candidate` — a task has already been generated, pending completion |
| Blue | `trending-up` in a high-cost/slow zone — an opportunity, not yet actioned |
| Green | No flags — well-slotted |

### DataHub capabilities used

- **Tags (read)** — the entire coloring layer
- **Documents / lineage (read)** — the detail panel on click

---

## 9. Deterministic — Purchase Order & Goods-Receipt Matching (not an agent)

**Status: Implemented and verified.** See `documentation/datahub/DATAHUB_BUILD_LOG.md` Log-10, including a real bug this review found and fixed: step 2 below originally required exact-equality to count as `matched`, which silently mislabeled every normal partial delivery on a multi-delivery PO as a `quantity_variance`. The corrected rule (below) is received-exceeds-outstanding, not not-equal. Extended in Log-13 to run on the bulk-upload path too — see the Trigger note below — which previously had no way to link a PO at all and always created downstream records unmatched, a real cross-flow gap this section's design didn't originally cover.

**Purpose:** ground GRN receiving in what was actually ordered. A GRN linked to a PO gets its line items reconciled against that PO's line items — matched, quantity-variance, or receiving-exception — instead of every unrecognized SKU falling to a catalog-wide guess.

**Why this section exists outside the four-agent structure:** comparing two structured line-item lists by SKU and quantity is exact arithmetic, not judgment — there is nothing here for an LLM to be right or wrong about the way column-mapping or demand classification are. Calling this an agent would misrepresent it the same way Section 7's comparison table exists to keep Section 3 and Section 7 from being conflated. It still writes to DataHub under its own traceable identity (`ACTOR_PROCUREMENT`, §1.5) — the two-store rule (Postgres = operational state, DataHub = metadata about it) applies regardless of whether an LLM was involved in producing the write.

**Trigger:** two entry points, same gating rule and the same underlying `PurchaseOrderMatchingService.match_grn_items()` call. Manually: `POST /grns/{guid}/finalize`, inside `GrnService.finalize()`. Via bulk upload (Log-13): `GrnImportJobService.commit_import()`, at the equivalent point — immediately after the flush that gives every uploaded `GrnItem` a guid, before `create_downstream_records()` is called. Both run **before** `create_downstream_records()` creates `Inventory`/`PutawayTask` rows — the match's outcome gates what those downstream writes are allowed to do per line. Only runs when the GRN (manual path) or the `GrnImportJob` (upload path) has a linked `po_guid` — on upload, resolved server-side from an optional `po_number` field on the request, refused with an error rather than silently dropped if it doesn't match an existing PO for the tenant. A GRN with no PO linked (either path — still supported, an off-PO/ad-hoc receipt) skips this section entirely and falls back to Section 2's catalog-based unknown-SKU handling.

**Inputs:**
- Postgres: the linked `app_nwms_purchase_order`'s line items (`product_guid`, `quantity_ordered`, `quantity_received` so far), the GRN's own line items being finalized
- Nothing from DataHub — this step doesn't need to read the catalog, since every SKU it's comparing already exists in Postgres by definition (both a PO line and a GRN line reference `app_nwms_product.guid` directly)

### Workflow

1. **For each GRN line item**, look up whether its `product_guid` appears among the linked PO's line items.
2. **SKU on the PO, received quantity does not exceed what's outstanding** (`quantity_ordered - quantity_received` on that PO line): `match_status = "matched"`. Accumulate `quantity_received` onto the PO item. Proceeds to `create_downstream_records()` as today. This covers both a full close-out and a legitimate partial delivery — a supplier shipping part of a large order, more to come, is normal mid-fulfillment behavior, not an anomaly, and must not be flagged as one.
3. **SKU on the PO, received quantity exceeds what's outstanding** (an over-receipt): `match_status = "quantity_variance"`. Still proceeds to `create_downstream_records()` — real goods arrived and need a location — but the `GrnItem` carries the variance flag and delta for review. *(DataHub write: `po-quantity-variance` tag on the product's SKU entity)*
4. **SKU not on the PO at all:** `match_status = "receiving_exception"`. Does **not** proceed to `create_downstream_records()` — no `Inventory`/`PutawayTask` row is created for this line until a human resolves it, mirroring FR-3.5.8's "never silently created or rejected" principle, now applied to PO mismatches instead of catalog-unknown SKUs. *(DataHub write: `po-receiving-exception` tag on the product's SKU entity)*
5. **Write a lineage edge**, `app_nwms_purchase_order_item → app_nwms_grn_item`, item-level (matching Data Engineer Agent's own column-level granularity precedent) — with a real `auditStamp` set to when the match ran, not the SDK convenience wrapper's `time=0` default (Log-6/Log-5 already found and fixed this exact gap once; don't reintroduce it here). *(DataHub write)*

### DataHub capabilities used

- **Tags (write)** — `po-quantity-variance` / `po-receiving-exception`, applied to the product's SKU entity (same per-SKU entity every other agent already tags — no new entity scheme needed)
- **Lineage (write)** — PO item → GRN item, with an explicit audit timestamp via raw `MetadataChangeProposalWrapper` emission, not `client.lineage.add_lineage()`

### Outputs / artifacts

- `app_nwms_grn_item.match_status` / `matched_po_item_guid` populated in Postgres
- `app_nwms_purchase_order_item.quantity_received` accumulated
- Two new tags on the affected SKU's DataHub entity, and a real, timestamped item-level lineage edge from the PO into the GRN

### Deferred — explicitly out of scope

Full 3-way matching (PO vs. GRN vs. supplier invoice, adding price/billing verification) is **not** built here. It's an Accounts Payable concern — approving or disputing payment — not a warehouse-ops one, and doesn't serve any of PRD §1.1's three stated pain points (data ingestion chaos, reactive slotting, no shared context). Revisit only if a Purchase Invoice entity is ever added.

### Definition of done

Create a PO for three SKUs, finalize it, then finalize a linked GRN that: receives SKU A at exactly the ordered quantity, SKU B at *less* than ordered (a normal partial delivery), SKU D at *more* than ordered (a genuine over-receipt), and includes a fourth SKU (C) never on the PO. Confirm: A and B both get a normal `Inventory`/`PutawayTask` row and **no** tag — a partial delivery is `matched`, not a variance; D gets a row too, plus a `po-quantity-variance` tag; C gets **no** downstream row and a `po-receiving-exception` tag instead. Confirm the PO item → GRN item lineage edge is visible in DataHub with a non-zero `auditStamp.time` for A, B and D.

---

## 10. Cross-Agent Walkthrough (why this is a shared brain, concretely)

1. A client uploads a messy spreadsheet → **Data Engineer Agent** reads the canonical schema + glossary from DataHub, writes clean rows to `app_nwms_product`/`app_nwms_inventory`, and writes lineage + a findings document back to DataHub.
2. The new unlocated inventory produces `app_nwms_putaway_task` rows → **Putaway Planner Agent** checks DataHub for an existing demand tag on each product (none yet, for a brand-new import), scores candidate locations by pick-path-cost, and writes a suggested location + confidence + rationale, ready for a human to confirm.
3. On its next cycle, **Market Trend Analyst** reads DataHub to find the right dataset and check its freshness, analyzes Postgres + external signal, and writes a `declining-demand` tag + rationale + a lineage edge back to the source data to a product in DataHub.
4. Run on demand (not auto-triggered by step 3 — see Section 6's Trigger), **Warehouse Optimization Agent** reads the tag, walks the lineage edge step 3 just wrote back through DataHub to confirm the source data hasn't gone stale *since* the tag was written, cross-references Postgres for physical location and pick-path-cost, and writes a `reslot-candidate` tag + shuffle task + rationale document back to DataHub, including a Decision Provenance process node completing a real lineage edge into the graph (Section 7, Log-8).
5. A future putaway suggestion for the *same* product now picks up its `declining-demand` tag in step 2's flow, biasing the next placement toward a slower zone from the start — the Putaway Planner and Warehouse Optimization agents converge on the same preference without ever talking to each other directly.
6. Separately, on the inbound side: a buyer issues a PO, and when the linked GRN is finalized — manually, or via a bulk upload naming the PO by number (Log-13) — **Section 9's deterministic match** reconciles it against the PO and writes its own tags + lineage edge — the same DataHub-as-shared-brain principle applied to a step with no LLM in it at all.
7. The **Heatmap** reads DataHub's current tag state on next refresh and turns the affected shelf red.

No step in that chain reads another agent's output directly from Postgres or from private application state — every handoff goes through DataHub.

---

## 11. Build Priority (if time gets tight)

1. DataHub Bootstrap (Section 1) — nothing else works without it
2. Data Engineer Agent core (Section 2) — the strongest single judging-criteria hit
3. Putaway Planner Agent (Section 4) — closes the PRD's flagged unowned-agent gap, and is usable immediately after Section 2 with no dependency on the demand-classification cycle
4. Market Trend Analyst (Section 5) — needed to have anything for Section 6 to act on, and for Section 4's demand-bias to have real signal
5. Warehouse Optimization Agent (Section 6) — the payoff of the chain. Its core ships here with no dependency on item 6; only its deferred lineage-completion piece (step 6's second bullet) waits on Code Generation below.
6. Code generation (Section 3) — cheap once Section 2 exists, strong track alignment. Also now a prerequisite for Section 7's deferred lineage edge — that one sub-feature is built after this item even though the agent itself ships at position 5.
7. Decision Provenance (Section 7) — cheap once Section 3's process-entity pattern exists; completes the lineage chain's last edge
8. Purchase Order & Goods-Receipt Matching (Section 9) — **Done, Log-10.** Was independent of every agent above, since it's deterministic; needed the Entity/PO schema work first (PRD §3.12/§3.13, Log-9).
9. GRN Upload: PO-Linked Matching + Agent-Driven Column Mapping (Sections 2 + 9) — **Done, Log-13.** Closed a real gap where the bulk-upload path never ran Section 9's match at all, and layered Section 2's GRN counterpart mapping agent on top of that fix.
10. Heatmap (Section 8) — cheap once tags exist, strongest visual differentiator
