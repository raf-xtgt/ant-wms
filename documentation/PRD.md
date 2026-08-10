# Product Requirements Document (PRD)

## Ant WMS — AI-Powered Warehouse Management System

**Version:** 1.0
**Date:** 2026-07-26
**Context:** Build with DataHub: The Agent Hackathon

---

## 1. Product Overview

Ant WMS is a multi-tenant, AI-powered Warehouse Management System designed for micro-warehouses, 3PL startups, and boutique e-commerce brands. It combines traditional WMS operations (floor layout, inventory, goods allocation, order fulfillment) with four AI agents that use DataHub as a shared metadata brain to automate inventory ingestion, initial putaway placement, demand classification, and warehouse reslotting.

### 1.1 Problem Statement

Small and mid-sized warehouses face three recurring problems:
1. **Data ingestion chaos** — every supplier, client, or internal system sends inventory data in different formats with inconsistent column names, forcing manual mapping that introduces errors.
2. **Reactive slotting** — products sit in the wrong zones because demand shifts are noticed too late. High-demand items languish in slow-pick zones while declining items occupy prime real estate.
3. **No shared context** — the insights one system or person has about data quality, demand trends, or slotting decisions stay siloed. There is no single place where the reasoning behind a decision is visible to the next person or system that needs it.

### 1.2 Solution

A four-agent pipeline where each agent reads another agent's DataHub output, creating a chain of trust-checked, auditable decisions. Putaway Planner isn't strictly sequential — it reacts to new unlocated inventory whenever that happens, independent of the demand-classification cycle — but every arrow below is still a DataHub read of another agent's DataHub write:

```
Raw spreadsheet → [Data Engineer Agent] → clean inventory + lineage
                                                     ↓
                  [Putaway Planner Agent] ← reads demand tag (if any), writes suggested location
                                                     ↓ (independently of the above)
                  [Market Trend Analyst] ← reads freshness, writes demand tags + lineage
                                                     ↓
            [Warehouse Optimization Agent] ← reads tags + lineage, writes shuffle tasks
                                                     ↓
                        [Heatmap View] ← reads tags, renders spatially
```

### 1.3 Key Differentiator

Every handoff between agents goes through DataHub. No agent reads another agent's output directly from PostgreSQL. This makes the system a demonstrable shared brain — not four disconnected scripts.

---

## 2. User Roles & Personas

| Role | Description | Key Activities |
|------|-------------|---------------|
| **Owner** | Warehouse owner or tenant admin | Tenant configuration, user management, full system access |
| **Manager** | Operations manager | Upload inventory/GRN files, configure floor layout, review AI recommendations, approve mappings |
| **Picker** | Warehouse floor associate | Execute picking routes, confirm putaway tasks, complete shuffle tasks |
| **Viewer** | Read-only stakeholder | View dashboards, floor layout, reports |

---

## 3. Functional Requirements

### 3.1 Warehouse Floor Layout Setup

**Priority:** P0 (Core)
**Status:** Implemented

**Description:** Users configure the physical warehouse layout using a grid-based visual editor. The layout defines storage locations that all other features depend on.

**Requirements:**
- FR-3.1.1: Create and manage multiple warehouses per tenant
- FR-3.1.2: Support multiple floors per warehouse with configurable grid dimensions (default: 60x40 units)
- FR-3.1.3: Drag-and-drop placement of layout nodes on a 2D grid canvas
- FR-3.1.4: Two node categories: `storage` (rack, shelf, pallet) and `zone` (receiving, shipping, staging)
- FR-3.1.5: Each storage node generates specific bin locations using the RASB hierarchy (Row-Aisle-Shelf-Bin), e.g., `A-01-01-01`
- FR-3.1.6: Each generated location has a unique QR code token for mobile scanning
- FR-3.1.7: Layout nodes have spatial coordinates (x, y, w, h) for grid rendering
- FR-3.1.8: Each layout node and location receives a tenant-scoped `running_number` for identification

**Data Model:**
- `app_nwms_warehouse` — warehouse instances
- `app_nwms_wh_floor` — floors with grid_width/grid_height
- `app_nwms_wh_layout_node` — placed entities with category, type, coordinates, RASB codes
- `app_nwms_wh_layout_node_location` — generated bin locations with location_code, qr_code_token

---

### 3.2 Inventory & Product Management

**Priority:** P0 (Core)
**Status:** CRUD implemented; AI upload flow implemented — see §3.3 (Data Engineer Agent, Log-3)

**Description:** Manage product definitions (SKUs) and track on-hand inventory quantities by location, with optional batch-level tracking for expiration and manufacturing dates.

**Requirements:**
- FR-3.2.1: Define products with SKU, name, description, unit cost, category, and reorder point
- FR-3.2.2: Each product has a `demand_classification` field (default: `stable-demand`) updated by the Market Trend Analyst agent
- FR-3.2.3: Track inventory batches with batch number, expiration date, and manufacturing date
- FR-3.2.4: Record on-hand stock quantities by specific storage location and optional batch
- FR-3.2.5: Enforce `quantity_on_hand >= 0` at the database level
- FR-3.2.6: SKUs are unique per tenant (tenant-scoped uniqueness)

**Data Model:**
- `app_nwms_product` — SKU definitions with demand_classification, demand_rationale, last_analysis_date
- `app_nwms_inventory_batch` — batch tracking (batch_number unique per tenant)
- `app_nwms_inventory` — on-hand stock by location + batch

---

### 3.3 Inventory Data Upload & AI Mapping (Agent 1 — Data Engineer Agent)

**Priority:** P0 (Core — strongest single judging-criteria hit)
**Status:** Implemented (inventory upload path) — see `documentation/datahub/DATAHUB_BUILD_LOG.md` Log-3. The GRN upload path's counterpart — its own agent, its own DataHub writer, deliberately sharing no mapping logic with this one — is implemented too; see §3.5 and Log-13.

**Description:** Transform messy, arbitrary client spreadsheets into clean inventory rows, grounded against the canonical schema and glossary stored in DataHub. Leave a durable, auditable record of every mapping decision.

**Trigger:** User uploads an inventory file (xlsx/csv) during onboarding or routine restock.

**Requirements:**
- FR-3.3.1: Parse uploaded file into column preview (header names, inferred types, sample values)
- FR-3.3.2: Register the raw upload as a new dataset entity in DataHub (`raw_upload.<client>.<timestamp>`) — **DataHub write**
- FR-3.3.3: Fetch canonical target schema for `app_nwms_product`/`app_nwms_inventory` from DataHub (field names, types, descriptions, glossary terms) — **DataHub read**
- FR-3.3.4: Search DataHub for prior mappings from the same source (`raw_upload.<client>.*` entities and their lineage) to reuse known mappings — **DataHub read**
- FR-3.3.5: Propose column mapping (raw column → canonical field) with confidence scores per field, using glossary definitions as grounding reference
- FR-3.3.6: Flag low-confidence matches for human review
- FR-3.3.7: Run data quality checks: non-null validation, type checking, uniqueness on SKU, referential check that bin_location exists in floor layout
- FR-3.3.8: **Human confirmation checkpoint** — surface proposed mapping and quality findings for approval before committing
- FR-3.3.9: On confirmation, write clean rows to PostgreSQL (`app_nwms_product`/`app_nwms_inventory`)
- FR-3.3.10: Write column-level lineage from raw upload to `app_nwms_product`/`app_nwms_inventory` (one edge per mapped field) — **DataHub write**
- FR-3.3.11: Attach findings document to the raw upload entity summarizing results — **DataHub write**
- FR-3.3.12: Persist human corrections for future reuse (step FR-3.3.4 depends on this)
- FR-3.3.13: Tag datasets with Data Engineer Agent as technical owner — **DataHub write**

**Validation Criteria:** Upload the same file twice with different but semantically equivalent column names (e.g., "Qty On Hnd" vs "Quantity Available"). Both must map to the same canonical field, the second run's proposal must be informed by the first, and both must be visible as lineage edges in DataHub.

**Data Model:**
- `app_nwms_data_import_job` — tracks upload (filename, raw_dataset_urn, mapping_json, validation_findings, status)

---

### 3.4 Code Generation Extension (Extends Agent 1)

**Priority:** P1 (Good-to-have — cheap once Agent 1 exists)
**Status:** Implemented and verified, scoped to the inventory upload path — see Log-7. Unblocks §3.8.

**Description:** Emit the mapping/cleaning transform as a reviewable script artifact and represent it as a process entity in DataHub's lineage graph.

**Requirements:**
- FR-3.4.1: After human confirmation, generate a self-contained transformation script that deterministically reproduces the mapping and cleaning rules
- FR-3.4.2: Save the script as a versioned file (named by client + date)
- FR-3.4.3: Register the transform as a **process entity** (data job) in DataHub with metadata: generated-by, timestamp, confidence scores, script path
- FR-3.4.4: Rewrite lineage to route through the process entity: `raw_upload → [transform process] → app_nwms_product`/`app_nwms_inventory`

**Data Model:**
- `app_nwms_data_import_job.generated_script_path` — path to generated script
- `app_nwms_data_import_job.process_urn` — DataHub URN for the process entity

---

### 3.5 Goods Received Note (GRN) Upload & AI Putaway Planning

**Priority:** P0 (Core)
**Status:** CRUD implemented; AI allocation (FR-3.5.3) implemented via the Putaway Planner Agent (see the resolved-gap note below) — see Log-4. Bulk-upload PO linkage, 2-way matching, and agent-driven column mapping implemented and verified — see Log-13.

**Description:** Upload purchase GRN documents and use AI to recommend optimal storage locations for received goods.

**Note — Purchase Order flow, resolved:** §3.12/§3.13 add a minimal PO entity and deterministic 2-way matching. A GRN's `po_guid` is nullable — linking one is optional, not required — so an off-PO/ad-hoc receipt is still fully supported and falls back to FR-3.5.8's catalog-based unknown-SKU handling unchanged. When a PO *is* linked, matching (§3.13) supersedes FR-3.5.8 for that GRN: an unrecognized SKU becomes a deterministic `po-receiving-exception`, not a human/AI guess against the whole catalog.

**Requirements:**
- FR-3.5.1: Upload GRN with a unique GRN number per tenant
- FR-3.5.2: Each GRN contains line items with product reference, batch number, expiration date, and received quantity
- FR-3.5.3: AI recommends target storage locations for each GRN item with confidence score and rationale
- FR-3.5.4: GRN status progression: `uploaded → allocated → partially_stored → completed` — only meaningful once `doc_status = FINAL` (see FR-3.5.7)
- FR-3.5.5: Track quantity stored vs quantity received per item
- FR-3.5.6: Generate putaway planning report for floor associates showing where to place each item
- FR-3.5.7: GRN document lifecycle via `doc_status` (`DRAFT` / `FINAL`). Header and line items are editable only while `DRAFT`. A manually created GRN starts `DRAFT`; a GRN created via file upload is set `FINAL` immediately on import (the upload wizard's validation/confirm step is the review checkpoint, so there's no separate draft pause). `Inventory` and `PutawayTask` rows are only created — for either creation path — once `doc_status = FINAL`.
- FR-3.5.8: Unknown-SKU handling (upload and manual entry), **for a GRN with no linked PO only**: a GRN line referencing a SKU not yet in `app_nwms_product` is flagged for the user to skip, map to an existing product, or create a new minimal product stub — never silently created or silently rejected
- FR-3.5.9: A GRN may optionally reference a `app_nwms_purchase_order` via `po_guid`, set at creation. When set, `finalize` (FR-3.5.7) runs §3.13's 2-way match before creating any downstream `Inventory`/`PutawayTask` rows.
- FR-3.5.10: **Implemented and verified, see Log-13.** The bulk GRN upload wizard (`app_nwms_grn_import_job`) supports the same optional PO link as the manual path, via a `po_number` field on the upload request — resolved server-side to `po_guid`, refused with an error if it doesn't match an existing PO for the tenant (never silently dropped, which would receive every line unmatched and be indistinguishable from a legitimate off-PO receipt). When linked, `commit_import()` runs §3.13's 2-way match immediately after the uploaded lines are persisted and before any downstream `Inventory`/`PutawayTask` row is created — gating those rows on the match outcome exactly like the manual path's `finalize()`.
- FR-3.5.11: **Implemented and verified, see Log-13.** The GRN upload wizard's column-mapping step is agent-assisted — the GRN counterpart of §3.3's Data Engineer Agent, sharing its ADK plumbing but no mapping logic (a goods-receipt line and an inventory row are different things). The agent's unknown-SKU judgment (`create` or `skip` — the only two the wizard's contract accepts, per FR-3.5.8) is offered only when the upload has no linked PO; a PO-linked upload gets that question answered deterministically by FR-3.5.10's match instead, and the agent is instructed not to propose one.
- FR-3.5.12: The Putaway Planner Agent can be run in batch over every pending, unsuggested task (`status = "pending"` **and** `suggested_location_guid IS NULL`) via `POST /putaway-tasks/suggest-pending` — auto-triggered from both the Inventory and GRN upload wizards' success screen immediately after commit. This chains Data Engineer Agent → Putaway Planner Agent into one visible sequence, so the tasks an upload just created arrive already planned instead of needing a manual per-task click through FR-3.5.3's Assign Location modal. The `IS NULL` half of the filter is load-bearing: single-task suggestion only refuses on status, so without it every already-suggested-but-unconfirmed task would be re-planned — at the cost of a fresh LLM call each — on every subsequent upload. Per-task failures are isolated and reported per task; one task that can't be planned never fails the batch, because this rides on an import that has already succeeded.

**Note — background execution deferred:** the FR-3.5.12 batch call is currently **synchronous and blocking** — it runs each task's suggestion sequentially inside the one request, and each carries an LLM call for its rationale. It is therefore only viable at small scale, and is capped server-side (11 tasks per call, lowered from an initial 25) so a large upload can't hang the request past the tunnel's timeout; anything past the cap stays pending and remains reachable one task at a time. A 2-second gap is spent between each task's LLM call (not before the first or after the last) so the batch trickles against Vertex AI's per-minute quota instead of bursting it — a real run tripped a `429 RESOURCE_EXHAUSTED` from a 6-task burst landing right after the Data Engineer Agent's own call had already used part of the same quota. That failure was never user-visible: `suggest_location()`'s rationale call already falls back to a deterministic string on any error, so the location suggestion itself still lands and only the prose degrades — the cap and the pacing exist to make the 429 rarer, not to handle it, since it was already handled. Converting this to a non-blocking background process (a queue or task worker, with polled or pushed status back to the wizard) is deferred until real upload volumes require it — the same reasoning as §3.13's 3-way-match deferral: build it when there's a workload that needs it, not on speculation.

**Data Model:**
- `app_nwms_grn` — GRN header (grn_number, uploaded_by, status, doc_status, **`po_guid`**)
- `app_nwms_grn_item` — line items (product_guid, batch_number, expiration_date, quantity_received, quantity_stored, target_location_guid, ai_confidence, ai_allocation_rationale, **`matched_po_item_guid`, `match_status`**)
- `app_nwms_grn_import_job` — bulk upload wizard job (filename, storage_path, mapping_json, validation_findings, status, **`po_guid`**, grn_guid)

**Note — unowned agent gap, resolved:** FR-3.5.3's AI-driven location suggestion was originally unowned by any of this PRD's three original named agents — Warehouse Optimization only reslots stock that's *already placed*. Resolved by adding a fourth agent, the **Putaway Planner Agent** (see `documentation/agent_specifications.md` §4), which reads floor layout + any existing demand tag and writes `suggested_location_guid`/`ai_confidence`/`ai_allocation_rationale` on `PutawayTask` (mirrored onto `GrnItem` when the task's source is a GRN). Implemented and verified — see `documentation/datahub/DATAHUB_BUILD_LOG.md` Log-4.

---

### 3.6 Market Trend Analysis (Agent 3 — Market Trend Analyst)

**Priority:** P0 (Core — needed for Agent 4)
**Status:** Implemented — see Log-5

**Description:** Classify each SKU's demand trajectory using trust-checked internal sales data plus external market signals. Persist classifications as DataHub tags so other agents and humans can query them directly.

**Trigger:** Scheduled (daily/weekly) or on-demand.

**Requirements:**
- FR-3.6.1: Discover relevant dataset(s) by searching DataHub (dynamic discovery, not hardcoded table names) — **DataHub read**
- FR-3.6.2: **Trust gate** — inspect source dataset's DataHub metadata (freshness, ownership, quality findings). If stale or flagged, decline confident classification — **DataHub read**
- FR-3.6.3: Query PostgreSQL for per-SKU sales velocity over trailing window
- FR-3.6.4: Query external trend signal source per product/category
- FR-3.6.5: Synthesize classification per SKU: `trending-up`, `declining-demand`, or `stable-demand` with rationale
- FR-3.6.6: Clear previous cycle's tags before applying new ones (prevent stale tag accumulation) — **DataHub write**
- FR-3.6.7: Write new classification tag to each analyzed SKU entity — **DataHub write**
- FR-3.6.8: Attach rationale as document/note on the entity — **DataHub write**
- FR-3.6.9: Update `app_nwms_product.demand_classification`, `demand_rationale`, and `last_analysis_date` in PostgreSQL
- FR-3.6.10: Write a lineage edge from the source dataset (`app_nwms_order`/`app_nwms_order_item`) to the classified SKU entity — **DataHub write**. Added specifically so the Warehouse Optimization Agent's staleness check (FR-3.7.2) has a real edge to walk instead of re-running this agent's own trust gate.

**Validation Criteria:** Mark an internal dataset as stale/untrusted in DataHub, run the agent, and confirm it visibly declines to confidently classify SKUs from that dataset.

---

### 3.7 Warehouse Optimization & Shuffling (Agent 4 — Warehouse Optimization Agent)

**Priority:** P0 (Core — payoff of the agent chain)
**Status:** Implemented — see Log-6. All four core agents are now done.

**Description:** Turn demand classifications into concrete relocation tasks, with explicit staleness/trust checking on the classifications being acted on.

**Build sequencing:** shipped in two tiers, both now done. FR-3.7.9 (the lineage edge that completes the full chain) landed after §3.4 (Code Generation) — see §3.8 (Decision Provenance Extension, Log-8) for its design and verification.

**Trigger:** on-demand only for this build, independently callable — not auto-triggered by Market Trend Analyst's cycle, and does not itself auto-trigger on a tag write. Scheduled (cron) and event-driven (DataHub Actions) modes remain the eventual target but aren't built in this pass, consistent with every other agent's scheduling scope in this document.

**Requirements:**
- FR-3.7.1: Pull SKUs with demand-classification tag changes since last run
- FR-3.7.2: **Staleness check, literal and timestamp-based** — for each tagged SKU, walk the lineage edge Market Trend Analyst writes (FR-3.6.10) back to the source dataset, and check whether any assertion on it recorded a `FAILURE` result **after** the tag's own write timestamp. Skip that SKU if so — a source that was already failing *before* the tag was written is a separate finding Market Trend Analyst's own trust gate should have caught. — **DataHub read (lineage + assertions)**
- FR-3.7.3: Cross-reference trusted tagged SKUs against PostgreSQL: current bin location, zone pick-cost, inventory aging
- FR-3.7.4: Score whether each SKU is mis-slotted, using the **same scoring criteria as the Putaway Planner Agent** (pick-path-cost + demand-tag bias + consolidation bonus, §3.5 / `agent_specifications.md` §4) rather than a second, separately-defined rule — "well-slotted" means the same thing whichever agent is asking.
- FR-3.7.5: Skip SKUs with existing open `reslot-candidate` tag (prevent duplicate tasks) — **DataHub read**
- FR-3.7.6: Generate shuffle task (from-location, to-location, sku, quantity, reason, priority) and write to PostgreSQL. One task per **(SKU, from-location)**, aggregated across batches sharing that location — not one task per batch/inventory row. The to-location is the best-scoring candidate (excluding the current one) from the same shared scoring as FR-3.7.4.
- FR-3.7.7: Apply `reslot-candidate` tag to SKU entity — **DataHub write**
- FR-3.7.8: Attach task rationale and suggested move as document/note, referencing the shuffle task — **DataHub write**
- FR-3.7.9: **Implemented — see §3.8 (Log-8).** Registers the shuffle recommendation as a process entity — a distinct kind from §3.4's transform script, not a copy of it — with a real lineage edge through it, completing the end-to-end chain (§5.3).
- FR-3.7.10: A dedicated completion action (human marks the physical move done, e.g. a `POST .../shuffle-tasks/{guid}/complete`-style endpoint) clears `reslot-candidate`, briefly applies `reslot-resolved`, cleared on next cycle. In scope for this build — without it, `reslot-candidate` tags accumulate and FR-3.7.5's dedup check eventually blocks everything.

**Validation Criteria:** Stale a demand tag's source dataset in DataHub **after** the tag was written, trigger the agent, and confirm it skips acting on that tag while still processing others normally.

**Data Model:**
- `app_nwms_shuffle_task` — relocation tasks (from_location_guid, to_location_guid, product_guid, quantity, reason, priority, status, assigned_user_guid)

---

### 3.8 Decision Provenance Extension (Extends Agent 4 — Warehouse Optimization Agent)

**Priority:** P1 (Good-to-have — cheap once §3.4 exists)
**Status:** Implemented and verified — see Log-8. §5.3's lineage chain is now fully walkable end to end.

**Description:** Complete the lineage chain from raw import through to a warehouse-optimization decision, the same way §3.4 completes it for the Data Engineer Agent's transform step. This is a **different kind** of process entity from §3.4's, not a reuse of it verbatim — a shuffle recommendation has no re-runnable script behind it, only a scored decision.

**How this differs from §3.4's Code Generation Extension:**

| | §3.4 — Code Generation | §3.8 — Decision Provenance |
|---|---|---|
| What the process entity represents | A reusable, re-runnable transform script | A one-time scored decision, not re-runnable |
| Generated artifact | A versioned script file, path recorded in `generated_script_path` | None — the process entity's own properties *are* the artifact |
| Process entity's outputs | A real downstream dataset (`app_nwms_product`/`app_nwms_inventory`) | None — terminal node, no downstream dataset |
| DataFlow grouping in DataHub | `ant-wms-data-import` | `ant-wms-warehouse-optimization` |

**Requirements:**
- FR-3.8.1: Register the shuffle recommendation as a **process entity** (data job), URN-named `reslot-decision-<tenant>-<shuffle_task_guid>`, grouped under an `ant-wms-warehouse-optimization` DataFlow distinct from §3.4's `ant-wms-data-import` — so the two extensions are visibly separate pipelines in DataHub's job browser, not one undifferentiated bucket
- FR-3.8.2: Set process entity properties: generated-by, timestamp, scoring breakdown (from-location pick-path-cost, to-location pick-path-cost, demand-tag bias applied, consolidation bonus applied), and the shuffle task's guid — deliberately no script path, since there is no script
- FR-3.8.3: Write a lineage edge with the classified SKU entity as the **only** input to this process entity. The process entity has **no output dataset** — it's a terminal node, since a shuffle task is a transient Postgres row (cleared on completion, FR-3.7.10) and not worth minting a permanent DataHub dataset entity for

**Data Model:**
- No new columns — the process entity's URN could optionally be recorded on `app_nwms_shuffle_task` for traceability, mirroring `process_urn` on `app_nwms_data_import_job`, but isn't required for the lineage edge itself to exist

---

### 3.9 Order Fulfillment & Picking

**Priority:** P0 (Core)
**Status:** CRUD implemented; AI route optimization pending

**Requirements:**
- FR-3.9.1: Create outbound orders with order number, channel, and line items
- FR-3.9.2: Each order item specifies product and quantity requested
- FR-3.9.3: Generate optimized picking routes with step-by-step walking paths
- FR-3.9.4: Store route optimization as `optimized_path_json` (JSONB)
- FR-3.9.5: Each picking step specifies: sequence, product, storage location, quantity to pick
- FR-3.9.6: Track actual quantity picked vs requested for discrepancy reporting
- FR-3.9.7: Order status progression: `pending → picking → packed → shipped`
- FR-3.9.8: Associate/employee uses the picking list to collect items from shelves
- FR-3.9.9: Generate discrepancy report on items collected during picking
- FR-3.9.10: Generate packing list from completed picks
- FR-3.9.11: Generate delivery order from packed items
- FR-3.9.12: Route generation method is user-selectable per generation action — `deterministic` (available now) or `agentic` (reserved for a future agent) — recorded on `app_nwms_picking_route.generation_method`
- FR-3.9.13: **Implemented and verified, see Log-12.** An order references the `app_nwms_entity_hdr` (§3.12) it ships to via `buyer_entity_guid` — the customer, not the tenant's own operational identity. Nullable, and deliberately not exposed on `OrderUpdate` — mirrors `warehouse_guid`'s own treatment in this same schema: a structural FK set once at creation, not mutated later.
- FR-3.9.14: **Inventory decrement — implemented and verified, see Log-11.** On the transition to `status = "shipped"` (FR-3.9.7), reduces `app_nwms_inventory.quantity_on_hand` for each order item by its actually-picked quantity (`PickingStep.quantity_actually_picked`), FIFO by `last_movement_date` across `Inventory` rows sharing a `(product, location)` when more than one exists (a picking step records no batch). Closed a real, pre-existing gap — `quantity_on_hand` was previously only ever incremented (import, GRN, putaway), never decremented anywhere in this path. Decrementing at `shipped` rather than at order creation or at `picking` keeps one consistent definition of "sold" across the system — Market Trend Analyst (§3.6) already only counts `shipped` orders as real sales velocity. A shortfall (picked more than located stock could cover) is logged, not raised — no stock-reservation exists at order-creation time yet, a known, flagged limitation.

**Data Model:**
- `app_nwms_order` — order header (**`buyer_entity_guid`** references `app_nwms_entity_hdr`)
- `app_nwms_order_item` — line items
- `app_nwms_picking_route` — route per order, tagged with `generation_method` (`deterministic` / `agentic`)
- `app_nwms_picking_step` — individual pick steps with sequencing

**Note — unowned agent gap (this one still open, unlike §3.5's):** FR-3.9.3's "AI-generated" picking route isn't covered by any of the four named agents — none of their requirement lists (§3.3, §3.5, §3.6, §3.7) touch orders, routes, or picking. Unlike `GrnItem`/`PutawayTask`, `PickingRoute`/`PickingStep` don't even reserve `ai_confidence`/`ai_allocation_rationale` columns, which is fitting: route optimization (minimizing walking distance across shelf locations) is more naturally a deterministic pathfinding problem than something that benefits from LLM judgment the way demand classification or column mapping do. The non-agentic implementation is a real, permanent deterministic generator, not a placeholder — `generation_method` records which approach produced a given route, exposed as a user-facing toggle at generation time, so an agentic option can be added later without a redesign. Revisit agent ownership once the core four-agent loop is done: scope a fifth agent, or extend Agent 4's (Warehouse Optimization) responsibilities to cover this too.

---

### 3.10 Warehouse Floor-Plan Heatmap View

**Priority:** P1 (Good-to-have — strongest visual differentiator)
**Status:** Not implemented

**Description:** Spatial, live view of DataHub tag state overlaid on warehouse floor geometry. Turns DataHub tags into a literal picture of the warehouse.

**Data Sources (deliberately split):**
- Geometry (shelf positions, zones) → PostgreSQL
- Color/state (demand tags, reslot status) → DataHub tag queries

**Requirements:**
- FR-3.10.1: On load and periodic refresh, query DataHub for current tags on every SKU in floor layout
- FR-3.10.2: Join tag data against stored locations from PostgreSQL and color each shelf:
  - **Red:** `declining-demand` in a prime/fast-pick zone (mis-slotted, action needed)
  - **Amber:** `reslot-candidate` (task generated, pending completion)
  - **Blue:** `trending-up` in a slow/back zone (opportunity, not yet actioned)
  - **Green:** No flags (well-slotted)
- FR-3.10.3: Click a shelf to open detail panel sourced from DataHub: current tags, rationale document, lineage trace
- FR-3.10.4: View updates visibly as agents write new tags (on next refresh)

---

### 3.11 Dashboard & Reporting

**Priority:** P2 (Placeholder exists)
**Status:** Not implemented

**Requirements:**
- FR-3.11.1: Overview metrics: total SKUs, total inventory value, items below reorder point
- FR-3.11.2: Agent activity summary: recent imports, demand classifications, shuffle tasks
- FR-3.11.3: Item-space allocation report showing where each item is in the warehouse
- FR-3.11.4: Inventory aging report

---

### 3.12 Entity Management (Supplier & Buyer)

**Priority:** P0 (Core — prerequisite for §3.13)
**Status:** Implemented and verified — see Log-9

**Description:** A single, minimal master-record table for both sides of a transaction: suppliers (who a PO is issued to) and buyers (who an outbound order ships to — the customer, not the tenant itself).

**Requirements:**
- FR-3.12.1: Create/list/update entity records, each typed `SUPPLIER` or `BUYER` via `entity_type`
- FR-3.12.2: Minimal fields only: `name`, `address`, `phone`, `email`, `status` — no vendor-management workflow (approval chains, terms, ratings) in this pass
- FR-3.12.3: An entity is tenant-scoped, like every other business table in this system

**Data Model:**
- `app_nwms_entity_hdr` — `entity_type` (`SUPPLIER` / `BUYER`), `name`, `address`, `phone`, `email`, `status`

---

### 3.13 Purchase Order & Goods-Receipt 2-Way Matching

**Priority:** P0 (Core — grounds §3.5's receiving in what was actually ordered)
**Status:** Implemented and verified — see Log-10. One real bug found and fixed during review: the match rule originally required exact-equality, which mislabeled every partial delivery on a multi-delivery PO as a variance — see FR-3.13.4's note.

**Description:** A minimal PO entity, plus deterministic reconciliation of a linked GRN's line items against it. **Deliberately not agentic** — comparing two structured line-item lists by SKU and quantity is exact arithmetic, not judgment, unlike column-mapping or demand classification. See `agent_specifications.md` §9 for the full design and the reasoning behind keeping this out of the four-agent structure.

**Note — 3-way matching explicitly deferred:** a full PO/GRN/Invoice match (adding price and billing verification) is future work, not built here — it's an Accounts Payable concern, and doesn't serve any of §1.1's three stated pain points (data ingestion chaos, reactive slotting, no shared context). Revisit only if a Purchase Invoice entity is ever added.

**Requirements:**
- FR-3.13.1: Create/list/update a PO (`po_number`, `supplier_entity_guid`, `warehouse_guid`) and its line items (`product_guid`, `quantity_ordered`), editable only while `doc_status = DRAFT` — mirrors §3.5's GRN lifecycle exactly
- FR-3.13.2: `POST /purchase-orders/{guid}/finalize` — flips `doc_status` to `FINAL` and locks editing. Unlike GRN's finalize, this creates no downstream Postgres records by itself; a PO only produces an *expectation* to match against later
- FR-3.13.3: A GRN may optionally link to a PO via `po_guid` (§3.5, FR-3.5.9). When linked, `GrnService.finalize()` runs the match below **before** `create_downstream_records()` — the match's outcome gates what downstream `Inventory`/`PutawayTask` rows get created per line
- FR-3.13.4: **Matched** — GRN line's SKU is on the PO and the received quantity does **not exceed** what's currently outstanding on that PO line (`quantity_ordered - quantity_received`): `match_status = "matched"`, `quantity_received` accumulates onto the PO item, downstream records created as today. This covers both a full close-out and a legitimate partial delivery (FR-3.13.8) — a partial receipt is normal mid-fulfillment behavior, not an anomaly, so it is **not** a variance. (Corrected during implementation review, Log-10: the original rule required exact equality, which mislabeled every partial delivery on a multi-delivery PO as a variance — directly contradicting FR-3.13.8.)
- FR-3.13.5: **Quantity variance** — SKU is on the PO, but the received quantity **exceeds** what's outstanding on that line (an over-receipt — more arrived than was actually left to fulfill): `match_status = "quantity_variance"`, downstream records still created (real goods still need a location), variance flagged for review — **DataHub write:** `po-quantity-variance` tag
- FR-3.13.6: **Receiving exception** — SKU is not on the linked PO at all: `match_status = "receiving_exception"`, **no** downstream `Inventory`/`PutawayTask` row created until a human resolves it — mirrors FR-3.5.8's "never silently created or rejected" principle, now applied to PO mismatches — **DataHub write:** `po-receiving-exception` tag
- FR-3.13.7: Write an item-level lineage edge, `app_nwms_purchase_order_item → app_nwms_grn_item`, with a real `auditStamp` set to when the match ran (raw `MetadataChangeProposalWrapper` emission, not `client.lineage.add_lineage()`'s `time=0` default) — **DataHub write**. Written for both matched and quantity-variance lines (both have a real PO line to point at); a receiving exception gets no lineage edge, since there is no PO line for it to be downstream of.
- FR-3.13.8: A PO's `status` (`open` / `partially_received` / `closed`) reflects whether all its line items have accumulated their full `quantity_ordered` across one or more linked GRNs — a supplier may ship an open PO across multiple deliveries, and each partial delivery is `matched`, not flagged, per FR-3.13.4

**Validation Criteria:** Create a PO with three line items, finalize it, then finalize a linked GRN receiving: one at exactly the ordered quantity, one at *less* than ordered (a normal partial delivery), one at *more* than ordered (a genuine over-receipt), plus a fourth SKU never on the PO. Confirm the first two are both `matched` with a normal downstream row and no tag, the third gets a downstream row plus a `po-quantity-variance` tag, and the fourth gets no downstream row and a `po-receiving-exception` tag instead. Confirm the PO-item-to-GRN-item lineage edge is visible in DataHub with a non-zero `auditStamp.time` for every matched/variance line.

**Data Model:**
- `app_nwms_purchase_order` — PO header (`po_number`, `supplier_entity_guid`, `warehouse_guid`, `status`, `doc_status`)
- `app_nwms_purchase_order_item` — PO line items (`po_guid`, `product_guid`, `quantity_ordered`, `quantity_received`)

---

### 3.14 Per-SKU DataHub Audit Trail

**Priority:** P1 (Good-to-have — the concrete proof point for the "DataHub as shared brain" claim,
distinct from the two-tab Demand Report / Reslot Tasks UX in §3.6/§3.7, which reports *what each
agent did across every SKU*; this reports *everything every agent has done to one SKU*)
**Status:** Phase 1 (deep link) — planned, not yet built. Phase 2 (in-app) — deferred, not started.

**Description:** For a single SKU, DataHub already holds a complete, real audit trail across every
agent that has touched it — current demand/reslot tags, a rationale document per agent
(`ant-wms-putaway-rationale-{tenant}-{sku}`, `ant-wms-trend-rationale-{tenant}-{sku}`, and the
Warehouse Optimization Agent's per-task rationale/Decision Provenance documents), and the lineage
chain from source sales data through classification to relocation decision (PRD §5.3). All of it is
already real, already written by shipped agent code (`agent_specifications.md` §1.5, §5, §6) — this
requirement is only about how a human reaches it, not about writing anything new to the catalog.

**Design history:** originally scoped as a fully custom in-app widget (tags/documents/lineage
rendered inside Ant WMS, defaulting to the best-selling SKU, with search to override). Reduced to a
two-phase plan after establishing that DataHub's own entity page already renders all three of
those facets natively and correctly for the per-SKU entity (`sku_dataset_urn(tenant, sku)`) —
building a custom re-rendering of data DataHub already displays, before validating anyone needs
that instead of the real thing, was judged not worth doing first.

#### Phase 1 — Deep link (this build)

Unlike the Data Engineer Agent's raw-upload lineage link (§3.3, deliberately console-only — not
manager-facing, since a raw import audit trail is an engineering/judging artifact), a **per-SKU**
audit trail is manager-relevant on its own terms: "why was this SKU flagged or moved" is a question
a warehouse manager plausibly asks. This phase is a visible, in-app **"View Audit Trail"** button,
not a console-only helper.

**Requirements:**
- FR-3.14.1: A `[ View Audit Trail ]` button, on the Demand Report and Reslot Tasks tabs (§3.6/§3.7
  UX), opens the given SKU's DataHub entity page (`getDataHubEntityUrl` pattern from
  `lib/datahub.ts`, extended with a `getSkuEntityUrl(sku)` helper using the same
  `sku_dataset_urn` naming — no new backend endpoint needed for the URL itself) in a new tab.
- FR-3.14.2: A `GET /products/top-selling` endpoint (or equivalent query param on the existing
  products endpoint) returning the single SKU with the highest trailing sales velocity — same
  `SUM(quantity_picked)` grouped by `product_guid`, filtered to `app_nwms_order.status = "shipped"`
  query Market Trend Analyst's own velocity check already uses (§3.6, FR-3.6.3) — so the UX has a
  real, non-empty SKU to point the button at by default without the presenter having to remember
  which SKU was manually classified in a demo setup.
- FR-3.14.3: The Demand Report / Reslot Tasks tabs default their "audit trail" focus to that
  top-selling SKU, with a search box to point the same button at any other SKU on demand.

#### Phase 2 — In-app view (deferred)

A curated, minimal, read-only in-app rendering of the same three facts (current tags, one
rationale line per agent, lineage as a narrated linear timeline — explicitly **not** an interactive
graph widget, which would duplicate DataHub's own lineage UI worse than DataHub's own UI does it),
for the manager persona that Phase 1's DataHub redirect doesn't fully serve — DataHub's entity page
has no notion of "top-selling," doesn't cross-reference Postgres operational state (e.g. whether the
resulting shuffle task is still open or already completed), and is a general enterprise-catalog UI,
not one curated for this audience.

**Requirements (not yet built, revisit after Phase 1 and §3.6/§3.7 ship):**
- FR-3.14.4: A single backend aggregation endpoint returning, for one SKU: current tags, each
  agent's rationale text, and the lineage chain's hop sequence with timestamps — one read
  fanning out to the necessary DataHub calls server-side, not N frontend round trips (same
  discipline as the board endpoints in §3.6/§3.7's backend groundwork).
- FR-3.14.5: A minimal in-app panel rendering that response — one SKU, read-only, no per-hop graph
  rendering, no editing. Explicitly scoped small to avoid becoming a second DataHub UI.

---

## 4. Non-Functional Requirements

### 4.1 Multi-Tenancy
- NFR-4.1.1: Complete tenant isolation — all data queries filtered by `tenant_guid`
- NFR-4.1.2: Unique constraints are tenant-scoped (e.g., SKU uniqueness per tenant)
- NFR-4.1.3: RLS policies at the database level for defense-in-depth
- NFR-4.1.4: Tenant context derived from JWT claims, not URL or header

### 4.2 Security
- NFR-4.2.1: Passwords hashed with bcrypt
- NFR-4.2.2: Stateless JWT authentication (HS256)
- NFR-4.2.3: AI agents use service role key to bypass RLS (server-side only)
- NFR-4.2.4: No secrets in frontend code or URL parameters

### 4.3 Performance
- NFR-4.3.1: Async I/O throughout (asyncpg, FastAPI async endpoints)
- NFR-4.3.2: Connection pooling: pool_size=10, max_overflow=20, pool_recycle=1800
- NFR-4.3.3: Pagination on all list endpoints (skip/limit)
- NFR-4.3.4: Indexes on all foreign keys and frequently filtered columns

### 4.4 Data Integrity
- NFR-4.4.1: CHECK constraints on quantities (non-negative stock, positive requested amounts)
- NFR-4.4.2: Cascading deletes on parent-child relationships
- NFR-4.4.3: Idempotent schema migrations (IF NOT EXISTS guards)

### 4.5 Auditability
- NFR-4.5.1: Every dataset and tag in DataHub is traceable to which agent produced it and when
- NFR-4.5.2: DataHub ownership model: `AI Agent` type for agents, `Warehouse Manager` for humans
- NFR-4.5.3: Import jobs store mapping decisions (mapping_json) and validation findings (validation_findings) as JSONB

---

## 5. DataHub Integration Requirements

### 5.1 Bootstrap (Day 1 — prerequisite for all agents)

**Status: Implemented and verified** — see `documentation/datahub/DATAHUB_BUILD_LOG.md` Log-2 and `ant-wms/backend/app/scripts/bootstrap_datahub.py` (idempotent, safe to re-run). The placeholder names below from the original draft (`wms.inventory`, `wms.orders`, `wms.floor_layout`, `wms.shuffle_tasks`) were replaced with the actual `schema.sql` tables during a grounding pass — see `documentation/agent_specifications.md` §1.1 for the authoritative, current list.

- DR-5.1.1: Register dataset entities mirroring the real Postgres tables: `app_nwms_product`, `app_nwms_inventory`, `app_nwms_wh_layout_node`, `app_nwms_wh_layout_node_location`, `app_nwms_order`/`app_nwms_order_item`, `app_nwms_putaway_task`, `app_nwms_grn_item`, `app_nwms_shuffle_task`, plus (§3.12/§3.13, not yet built) `app_nwms_entity_hdr`, `app_nwms_purchase_order`, `app_nwms_purchase_order_item` (12 entities total)
- DR-5.1.2: Define glossary terms: SKU, Reorder Point, Bin Location, Unit Cost, Demand Classification, Pick Path Cost, Inventory Aging, plus (not yet built) Purchase Order, Receiving Variance
- DR-5.1.3: Create domains: Inventory, Demand Forecasting, Warehouse Ops, plus (not yet built) Procurement — see `agent_specifications.md` §1.3 for why PO/matching entities need their own domain
- DR-5.1.4: Define tag taxonomy (contract between agents): `trending-up`, `declining-demand`, `stable-demand`, `reslot-candidate`, `reslot-resolved`, plus (not yet built) `po-quantity-variance`, `po-receiving-exception` — the only two tags in the taxonomy not written by an LLM agent (§3.13 is deterministic)
- DR-5.1.5: Register agents as distinct technical owners (custom ownership type: `AI Agent`), plus (not yet built) `ACTOR_PROCUREMENT` as a standard (non-`AI Agent`) technical owner for §3.13's deterministic writes — the ownership *type* itself is part of how a reader tells an LLM decision apart from an arithmetic one

Also bootstrapped, beyond the original requirements — demo-quality additions, not required for any agent to function: a Data Product bundling all 9 dataset entities, and Institutional Knowledge documents. See Log-2 for the full list.

The freshness assertion on `app_nwms_order` — the artifact Market Trend Analyst's trust gate and Warehouse Optimization's staleness check both exercise — was originally bootstrapped once as a global URN seeded with a hardcoded failing result. It no longer is. It is now **one assertion per tenant**, created lazily the first time that tenant's trust gate runs, and evaluated against Postgres on every run: newest `order_date` vs a 6h window, reported to DataHub, then read back. A tenant fails the gate because its orders really are stale, and one tenant's order activity cannot decide another's.

### 5.2 Per-Agent DataHub Operations
| Agent | DataHub Reads | DataHub Writes |
|-------|--------------|----------------|
| Data Engineer (inventory) | Canonical schema, glossary, prior mappings | Raw upload entity, findings document, ownership; column-level lineage now routed through the §3.4 transform process entity (Log-7), not a direct edge |
| Data Engineer (GRN, Log-13) | Canonical GRN schema, glossary, prior GRN-specific raw uploads (filtered by `import_kind=grn`) | Raw upload entity, findings document, ownership; direct column-level lineage into `app_nwms_grn_item` — no code-generation/process-entity hop exists on this path, so a one-hop edge is the only correct one |
| Putaway Planner | Demand-classification tag (if present) | Rationale document |
| Market Trend Analyst | Dataset discovery (search), metadata freshness, prior quality findings | Demand classification tags, rationale documents, lineage edge (source → SKU entity) |
| Warehouse Optimization | Demand tags, lineage (literal timestamp-based staleness check), existing reslot tags | reslot-candidate/resolved tags, rationale documents, and (Log-8) a terminal Decision Provenance process node per shuffle task |
| Heatmap View | Tag state on SKUs, documents, lineage | None (read-only) |
| Procurement Matching (§3.13, **not an agent** — deterministic, no LLM call) | Nothing — every input is Postgres (PO + GRN line items) | `po-quantity-variance`/`po-receiving-exception` tags, item-level lineage edge (PO item → GRN item) with a real audit timestamp, under `ACTOR_PROCUREMENT` |

### 5.3 End-to-End Lineage Chain
The following chain is walkable in one graph in DataHub, end to end, as of Log-8:

```
raw_upload → [transform process] → app_nwms_product/inventory → [demand classification] → [decision process]
   done             done                        done                       done                  done (Log-8)
```

- `raw_upload → [transform process] → app_nwms_product/inventory`: real (§3.4, Log-7) — routed through a `DataJob` process entity with column-level lineage preserved via `fineGrainedLineages`, replacing the direct edge FR-3.3.10 used to write.
- `app_nwms_product/inventory → [demand classification]`: real (FR-3.6.10) — the edge that makes Warehouse Optimization's staleness check (FR-3.7.2) a genuine graph traversal instead of a re-run of Market Trend Analyst's own trust gate.
- `[demand classification] → [decision process]`: real (FR-3.7.9 / §3.8, Log-8). §3.8's process entity is a *different kind* of node than §3.4's — a terminal, non-re-runnable decision, not a transform script (see §3.8's comparison table). It's the chain's final node, not a passthrough to a further dataset: there's no `[shuffle recommendation]` dataset on the other side of it, only the process entity's own recorded properties, and it was proven genuinely terminal against the real server's own lineage traversal, not just by the aspect this system wrote.

Every edge in the chain is real. This was the last deferred piece across all four core agents and their extensions.

**A second, separate strand — the inbound side (§3.13, implemented — Log-10):**

```
app_nwms_purchase_order_item → [2-way match, deterministic] → app_nwms_grn_item
```

This is a parallel strand, not a continuation of the chain above — it feeds *into* the point where goods enter the system (a GRN), upstream of where the outbound chain's `raw_upload`/`app_nwms_product`/`app_nwms_inventory` nodes already sit, not chained onto its far end. Written with a real `auditStamp` at match time, same discipline as every other lineage edge in this system (Log-6 already found and fixed one edge silently writing `time=0` — this one is designed correctly from the start rather than repeating that mistake).

**A third strand — the GRN raw upload itself (§3.5, implemented — Log-13):**

```
raw_upload.<tenant>.<grn_import_job_guid> → app_nwms_grn_item
```

A direct edge, not routed through a process entity the way the outbound chain's §3.4 transform is — there is no code-generation step on the GRN upload path, so a one-hop edge is the only correct one; routing it through a process entity that doesn't exist would be a lineage node claiming to do work it doesn't. This is what makes a GRN upload's confirmed column mapping traceable the same way an inventory upload's already is, and it merges onto `app_nwms_grn_item` alongside every other GRN import's own edge rather than overwriting them (same merge-not-clobber discipline as the second strand above).

---

## 6. Implementation Priority

If time gets tight, build in this order:

| Priority | Feature | Rationale |
|----------|---------|-----------|
| 1 | DataHub Bootstrap (Section 5.1) | Nothing else works without it |
| 2 | Data Engineer Agent (Section 3.3) | Strongest single judging-criteria hit |
| 3 | Putaway Planner Agent (Section 3.5) | Closes the flagged unowned-agent gap; no dependency on the demand-classification cycle |
| 4 | Market Trend Analyst (Section 3.6) | Required for Warehouse Optimization to have input |
| 5 | Warehouse Optimization Agent (Section 3.7) | Payoff of the full chain. Its core shipped here; its deferred lineage-completion sub-feature (FR-3.7.9) shipped separately, after items 6 and 7. |
| 6 | Code Generation (Section 3.4) | **Done — Log-7.** Was a prerequisite for item 7's process-entity pattern. |
| 7 | Decision Provenance (Section 3.8) | **Done — Log-8.** Completes item 5's deferred lineage edge (FR-3.7.9). PRD §5.3's chain is now fully walkable end to end. |
| 8 | Entity Management (Section 3.12) | **Done — Log-9.** Was a prerequisite for item 9. |
| 9 | Purchase Order & 2-Way Matching (Section 3.13) | **Done — Log-10.** Deterministic, grounds §3.5's receiving in what was actually ordered. |
| 10 | Inventory Decrement (Section 3.9, FR-3.9.14) | **Done — Log-11.** Closed a real gap — `quantity_on_hand` was never decremented anywhere before this. |
| 11 | GRN Upload: PO-Linked Matching + Agent-Driven Mapping (Section 3.5, FR-3.5.10/.11) | **Done — Log-13.** Closed a real gap where the bulk-upload path never ran §3.13's match at all; layered §3.3's mapping-agent counterpart on top. |
| 12 | Heatmap View (Section 3.10) | Cheap once tags exist; strongest visual differentiator |
| 13 | Order Fulfillment AI (Section 3.9) | CRUD exists; AI optimization is additive |
| 14 | Dashboard (Section 3.11) | **Done — Log-51.** Landing page: inventory health, order funnel, agent activity snapshot, inventory value. |
| 15 | Per-SKU DataHub Audit Trail (Section 3.14) | **Done.** Shipped as an in-app, SKU-specific journey diagram across all four agents — superseded the original Phase 1 (deep link) / Phase 2 (in-app, deferred) split; went straight to the in-app version. |

---

## 7. Current Implementation Status

| Feature | Backend CRUD | Frontend UI | AI/Agent Logic |
|---------|-------------|-------------|----------------|
| Warehouse Floor Layout | Done | Done (grid editor) | N/A |
| Products & Inventory | Done | Done | N/A |
| GRN / Goods Allocation | Done | Done | Implemented (Putaway Planner mirrors onto GrnItem — Log-4; PO-linked 2-way matching + agent-driven mapping on bulk upload — Log-13) |
| Order Fulfillment | Done | Done | Not started |
| Data Engineer Agent | Done (import job table) | Not started (surfaced indirectly via the Goods Allocation upload wizards, no dedicated agent-monitoring UI) | Implemented, inventory path (Log-3) + GRN path (Log-13) |
| Code Generation Extension | N/A (extends DataImportJob) | N/A | Implemented, inventory path (Log-7) |
| Putaway Planner Agent | N/A (extends PutawayTask/GrnItem) | Not started (surfaced indirectly via the Putaway tab, no dedicated agent-monitoring UI) | Implemented, both trigger sources (Log-4) |
| Market Trend Analyst | Done (product fields) | Done | Implemented (Log-5) |
| Warehouse Optimization | Done (shuffle task table) | Done | Implemented (Log-6) |
| Decision Provenance Extension | N/A | N/A | Implemented, terminal process node verified live (Log-8) |
| Entity Management (Supplier/Buyer) | Done | Not started (inline picker inside PO creation only; no dedicated management page) | N/A (not agentic) — Log-9 |
| Purchase Order & 2-Way Matching | Done | Done | Implemented, deterministic not agentic — Log-10 |
| Inventory Decrement (order fulfillment) | Done | N/A | N/A (not agentic) — Log-11 |
| GRN Upload: PO Matching + Mapping Agent | Done (`app_nwms_grn_import_job.po_guid`) | Done | Implemented, agent (mapping) + deterministic (matching) — Log-13 |
| Heatmap View | N/A | Not started | Not started |
| Dashboard | N/A | Done | N/A (Postgres-only aggregation of existing agent writes; no new DataHub reads/writes) |
| Per-SKU DataHub Audit Trail | N/A | Done — in-app, SKU-specific journey diagram across all four agents (superseded the Phase 1 deep-link plan) | N/A (Postgres-only; statically labels which agent produced each event, no new DataHub reads/writes) — see §3.14 |
| DataHub Bootstrap | N/A | N/A | Implemented (Log-2) |
| Auth & Tenants | Done | Done (landing page + auth provider) | N/A |

---

## 8. Glossary

| Term | Definition |
|------|-----------|
| **SKU** | Stock Keeping Unit — unique product identifier within a tenant |
| **RASB** | Row-Aisle-Shelf-Bin — the hierarchical addressing scheme for storage locations |
| **GRN** | Goods Received Note — document recording incoming goods receipt |
| **PO** | Purchase Order — a buyer's commitment to a supplier for specific SKUs/quantities, issued before goods arrive |
| **2-Way Match** | Reconciling a GRN's line items against its linked PO's line items (SKU + quantity only — no price) |
| **3-Way Match** | 2-way match plus the supplier's invoice, adding price/billing verification — deferred, see §3.13 |
| **Receiving Exception** | A GRN line whose SKU was not on the linked PO at all |
| **Quantity Variance** | A GRN line whose SKU was on the linked PO, but the received quantity differed from ordered |
| **Putaway** | The process of placing received goods into designated storage locations |
| **Picking** | The process of collecting items from storage to fulfill an order |
| **Reslot** | Moving a product from one storage location to another based on demand analysis |
| **DataHub** | Open-source metadata platform used as the shared brain between agents |
| **Lineage** | The data flow from source to destination, tracked at dataset and column level |
| **Trust Gate** | An agent's pre-check on data quality/freshness before acting on it |
