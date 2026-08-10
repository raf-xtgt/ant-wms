# ASCII UX — Goods Allocation Page

**Route:** `/goods-allocation`
**Scope:** Non-agentic phase — PRD sections 3.2 (Products & Inventory), 3.3 (Inventory Upload, manual mapping only — no AI confidence/rationale yet), 3.5 (GRN header/line-item CRUD + upload, DRAFT/FINAL document lifecycle, manual putaway — no AI suggestions yet), 3.12 (Entity Management, Supplier side only — minimal inline quick-create, no dedicated admin page), 3.13 (Purchase Order & 2-Way Matching — deterministic, not agentic, so it belongs in this non-agentic phase even though it postdates the original three tabs).
**File:** `ant-wms/frontend/app/goods-allocation/page.tsx`

This page has four tabs, in workflow order: **Inventory → Purchase Order → GRN → Putaway**. Inventory comes first because the other tabs depend on products already existing (`PurchaseOrderItem.product_guid`, `GrnItem.product_guid`, and `PutawayTask.product_guid` are required FKs). Purchase Order sits before GRN because a PO is the *expectation* — created and finalized before goods physically arrive — that a GRN optionally reconciles against; it never depends on a GRN existing first, but a GRN can depend on it. All AI fields (`ai_confidence`, `ai_allocation_rationale`, demand classification editing) stay hidden/read-only in this phase — they get populated later by Agent 1 / Agent 3 (see PRD §3.5's "unowned agent gap" note for the putaway-suggestion gap specifically). The PO ↔ GRN match itself is **not** an AI field despite landing in this same phase — FR-3.13's 2-way match is deterministic arithmetic (`agent_specifications.md` §9), so its `match_status` badge is shown live, not hidden pending an agent.

---

## 0. Legend

```
●  active/selected state          ▾  dropdown                    ⋯  row overflow menu
○  inactive/empty state           ✕  close                       ⭱  upload
🔍  search input                  ▴▾ sortable column               ⚠  warning / attention
▤  draft (editable)                🔒 final (locked, read-only)   ◐  partially received (PO)
```

---

## 1. Page Frame (within existing AppShell sidebar)

```
┌────────────┬────────────────────────────────────────────────────────────────────────┐
│  ANT WMS   │  Goods Allocation                                                       │
│ Operations ├────────────────────────────────────────────────────────────────────────┤
├────────────┤  ┌─────────────┐ ┌──────────────────┐ ┌───────────┐ ┌───────────┐       │
│ Dashboard  │  │ Inventory  ●│ │ Purchase Order    │ │ GRN       │ │ Putaway   │       │
│ Floor      │  └─────────────┘ └──────────────────┘ └───────────┘ └───────────┘       │
│ Goods    ● │ ───────────────────────────────────────────────────────────────────── │
│ Fulfillment│                                                                          │
│ Trends     │        (tab content renders here — see sections 2, 3, 4 & 5)            │
│            │                                                                          │
│ [Collapse] │                                                                          │
│ [Logout]   │                                                                          │
└────────────┴────────────────────────────────────────────────────────────────────────┘
```

The rest of this doc zooms into the content pane only (right side, below the tab bar).

---

## 2. Tab: Inventory

### 2.1 Empty state (no products yet)

```
┌────────────────────────────────────────────────────────────────────────────────────┐
│  🔍 Search SKU or name...        [ Category ▾ ]        [ ⭱ Upload Inventory ] [ + Add Item ] │
├────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                      │
│                       ┌──────────────────────────────────────┐                     │
│                       │              📦                       │                     │
│                       │        No products yet                 │                     │
│                       │  Upload an inventory file, or add       │                     │
│                       │  your first product manually.           │                     │
│                       │                                          │                     │
│                       │  [ ⭱ Upload Inventory ]  [ + Add Item ] │                     │
│                       └──────────────────────────────────────┘                     │
│                                                                                      │
└────────────────────────────────────────────────────────────────────────────────────┘
```

### 2.2 Populated list state

```
┌────────────────────────────────────────────────────────────────────────────────────┐
│  🔍 Search SKU or name...        [ Category ▾ ]        [ ⭱ Upload Inventory ] [ + Add Item ] │
├────────────────────────────────────────────────────────────────────────────────────┤
│  SKU ▴▾      NAME              CATEGORY    ON-HAND  REORDER PT  UNIT COST  STATUS  ⋯ │
├────────────────────────────────────────────────────────────────────────────────────┤
│  SKU-1001    Blue Cotton Tee   Apparel        240        50       $4.20   ●Active  ⋯ │
│  SKU-1002    Steel Water Btl   Housewares  ⚠ 12        20       $6.75   ●Active  ⋯ │
│  SKU-1003    Yoga Mat Pro      Fitness      ⚠  0        15       $9.10   ●Active  ⋯ │
│  SKU-1004    Bamboo Cutlery    Kitchen        88        30       $2.15   ●Active  ⋯ │
│                                                                                      │
│  ⚠ 2 items at or below reorder point — see Putaway tab if unallocated stock exists  │
├────────────────────────────────────────────────────────────────────────────────────┤
│  Showing 1–4 of 4                                        [ ‹ Prev ]  [ Next › ]    │
└────────────────────────────────────────────────────────────────────────────────────┘
```

- Clicking a row, or the `⋯` menu → **Edit / Delete**
- `ON-HAND` is the sum of `app_nwms_inventory.quantity_on_hand` across all locations for that product
- `STATUS` badge reflects `app_nwms_product` lifecycle (`active` / `inactive`), not demand classification (hidden in this phase)

### 2.3 Upload Inventory — Step Wizard (manual mapping, no AI)

**Step 1 — Upload File**

```
┌──────────────────────────────────────────────────┐
│  Upload Inventory                             ✕  │
├──────────────────────────────────────────────────┤
│  Step 1 of 4 — Upload File                        │
│                                                     │
│   ┌─────────────────────────────────────────┐    │
│   │                                            │    │
│   │     Drag & drop your .csv / .xlsx file    │    │
│   │              or click to browse            │    │
│   │                                            │    │
│   └─────────────────────────────────────────┘    │
│                                                     │
│                              [ Cancel ] [ Next › ] │
└──────────────────────────────────────────────────┘
```

**Step 2 — Map Columns** (manual — user picks the mapping, no confidence score)

```
┌──────────────────────────────────────────────────┐
│  Upload Inventory                             ✕  │
├──────────────────────────────────────────────────┤
│  Step 2 of 4 — Map Columns                        │
│                                                     │
│   FILE COLUMN            →   MAPS TO               │
│   ───────────────────────────────────────────     │
│   "Item Code"             →  [ SKU *          ▾]  │
│   "Description"           →  [ Name *         ▾]  │
│   "Cat"                   →  [ Category       ▾]  │
│   "Cost"                  →  [ Unit Cost      ▾]  │
│   "Reorder Lvl"           →  [ Reorder Point  ▾]  │
│   "Qty"                   →  [ Quantity On Hand▾] │
│   "Notes"                 →  [ (Ignore)       ▾]  │
│                                                     │
│   * required field                                 │
│                                                     │
│                   [ ‹ Back ]  [ Cancel ] [ Next › ]│
└──────────────────────────────────────────────────┘
```

**Step 3 — Validation Results**

```
┌──────────────────────────────────────────────────┐
│  Upload Inventory                             ✕  │
├──────────────────────────────────────────────────┤
│  Step 3 of 4 — Review Issues                      │
│                                                     │
│  ✓ 142 rows ready to import                        │
│  ⚠  3 rows have issues:                            │
│                                                     │
│   ROW   ISSUE                                      │
│   ─────────────────────────────────────────       │
│   12     Missing SKU                               │
│   47     Duplicate SKU "SKU-1002"                  │
│   91     Unit Cost is not numeric ("N/A")          │
│                                                     │
│   [ Download error rows ]                          │
│                                                     │
│   Rows with issues will be skipped on import.       │
│                                                     │
│                   [ ‹ Back ]  [ Cancel ] [ Next › ]│
└──────────────────────────────────────────────────┘
```

**Step 4 — Confirm Import**

```
┌──────────────────────────────────────────────────┐
│  Upload Inventory                             ✕  │
├──────────────────────────────────────────────────┤
│  Step 4 of 4 — Confirm                             │
│                                                     │
│   142 products will be created or updated.          │
│   3 rows will be skipped (see previous step).       │
│                                                     │
│   Existing SKUs already in the system will have     │
│   their fields updated; new SKUs will be created.   │
│                                                     │
│                 [ ‹ Back ]  [ Cancel ] [ Import ]  │
└──────────────────────────────────────────────────┘
```

**Post-import banner** (shown on the Inventory tab after closing the wizard)

```
┌────────────────────────────────────────────────────────────────────────────────────┐
│  ✓  Import complete — 142 products imported, 3 rows skipped.  [ View error report ] │
└────────────────────────────────────────────────────────────────────────────────────┘
```

> Note: imported quantities land in `app_nwms_inventory` **without** a `layout_node_location_guid` — they are on-hand but unlocated. This is exactly the condition that creates rows in the **Putaway** tab (see §5).

### 2.4 Add / Edit Product Drawer

```
┌────────────────────────────────────┐
│  Edit Product                     ✕  │
├────────────────────────────────────┤
│  SKU *                                │
│  [ SKU-1002                        ]  │
│                                        │
│  Name *                               │
│  [ Steel Water Bottle              ]  │
│                                        │
│  Category                             │
│  [ Housewares                    ▾]  │
│                                        │
│  Description                          │
│  [                                 ]  │
│  [                                 ]  │
│                                        │
│  Unit Cost                Reorder Pt  │
│  [ 6.75          ]      [ 20       ]  │
│                                        │
│  ── On-Hand (read-only) ──            │
│  12 units total                       │
│    · 12 unassigned — see Putaway tab  │
│                                        │
│  [ Delete ]         [ Cancel ] [ Save]│
└────────────────────────────────────┘
```

- "+ Add Item" opens the same drawer, titled **Add Product**, with empty fields and no on-hand section.
- The read-only on-hand section is the bridge to the Putaway tab: it tells the user immediately, in context, whether this product has unassigned stock.

### 2.5 Delete Confirmation

```
┌──────────────────────────────────────────────┐
│  Delete "Steel Water Bottle"?           ✕  │
├──────────────────────────────────────────────┤
│  This product has 12 units on hand.          │
│  Deleting it will also remove its inventory  │
│  records. This cannot be undone.             │
│                                               │
│                     [ Cancel ]  [ Delete ]   │
└──────────────────────────────────────────────┘
```

---

## 3. Tab: Purchase Order

**Purpose:** create/track outbound Purchase Orders issued to a supplier — what's expected to arrive before it actually does. A PO starts as an editable **Draft** and becomes an immutable **Final** document, the same lifecycle shape as a GRN. Unlike a GRN, finalizing a PO creates **no** downstream Postgres records by itself (FR-3.13.2) — a PO only produces an *expectation* to match against later, when a GRN optionally links to it and gets finalized (see §4). Backed by `app_nwms_purchase_order` + `app_nwms_purchase_order_item`, with the deterministic matching logic living in `PurchaseOrderMatchingService` (not an agent — see `agent_specifications.md` §9).

### 3.1 Empty state (no POs yet)

```
┌────────────────────────────────────────────────────────────────────────────────────┐
│  🔍 Search PO number...    [ Status ▾ ]  [ Doc Status ▾ ]  [ Supplier ▾ ]  [+ New PO]│
├────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                      │
│                       ┌──────────────────────────────────────┐                     │
│                       │              🧾                       │                     │
│                       │      No purchase orders yet             │                     │
│                       │  Create a PO to track what's expected    │                     │
│                       │  from a supplier before goods arrive.     │                     │
│                       │                                          │                     │
│                       │              [ + New PO ]                │                     │
│                       └──────────────────────────────────────┘                     │
│                                                                                      │
└────────────────────────────────────────────────────────────────────────────────────┘
```

There is no "Upload PO" affordance — POs are not part of the bulk-upload wizard family; `po_number` is server-generated on creation (`PO-10000` upward), never parsed from a file.

### 3.2 Populated list state

```
┌────────────────────────────────────────────────────────────────────────────────────┐
│  🔍 Search PO number...    [ Status ▾ ]  [ Doc Status ▾ ]  [ Supplier ▾ ]  [+ New PO]│
├────────────────────────────────────────────────────────────────────────────────────┤
│  PO NUMBER   SUPPLIER        WAREHOUSE   DOC STATUS   STATUS               ITEMS  ⋯ │
├────────────────────────────────────────────────────────────────────────────────────┤
│  PO-10005    Acme Textiles   Main DC     ▤ Draft      —                      3    ⋯ │
│  PO-10004    Acme Textiles   Main DC     🔒 Final     ● Open                 4    ⋯ │
│  PO-10003    Northwind Co.   Main DC     🔒 Final     ◐ Partially Received   5    ⋯ │
│  PO-10002    Northwind Co.   Main DC     🔒 Final     ✓ Closed               3    ⋯ │
├────────────────────────────────────────────────────────────────────────────────────┤
│  Showing 1–4 of 4                                        [ ‹ Prev ]  [ Next › ]    │
└────────────────────────────────────────────────────────────────────────────────────┘
```

- Clicking a row (or `⋯ → View`) opens the **PO Detail** side panel (§3.3).
- `⋯ → Edit` and `⋯ → Delete` are disabled once `doc_status = Final` — tooltip: "Finalized POs can't be edited." (`PurchaseOrderFinalizedError` server-side.)
- `STATUS` (`open` / `partially_received` / `closed`) is derived, not user-settable — it's recomputed by the matching step every time a linked GRN is finalized (FR-3.13.8), so it shows `—` while `doc_status = Draft` (nothing can have matched against it yet) and only starts meaning something once Final.

### 3.3 PO Detail — side panel with nested line items

**Draft state (editable):**

```
┌────────────────────────────────────────────────────────────────────────────┐
│  PO-10005                                                                ✕ │
│  ▤ Draft · Acme Textiles · Main DC · Created 2026-08-01 by jane@acme.co    │
├────────────────────────────────────────────────────────────────────────────┤
│  PO Number (auto-generated)       Supplier *                               │
│   PO-10005                         [ Acme Textiles           ▾]            │
│                                     [ + New Supplier ]                     │
│  Warehouse *                                                               │
│   [ Main DC                    ▾]                                          │
│                                                                              │
│  ⓘ Finalizing locks this PO. It creates no inventory by itself — goods     │
│    are matched against it later when a GRN links to it and is finalized.   │
│                                                                              │
│  ── Line Items (3) ──────────────────────────────── [ + Add Item ]         │
│  SKU / NAME               QTY ORDERED   QTY RECEIVED               ⋯       │
│  ──────────────────────────────────────────────────────────────────────   │
│  SKU-1005                        100              —                  ⋯    │
│  Canvas Tote Bag                                                            │
│  ──────────────────────────────────────────────────────────────────────   │
│  SKU-1006                         50              —                  ⋯    │
│  Ceramic Mug                                                                │
│  ──────────────────────────────────────────────────────────────────────   │
│  SKU-1001                        200              —                  ⋯    │
│  Blue Cotton Tee                                                            │
│                                                                              │
│  Showing 1–3 of 3                                  [ ‹ Prev ]  [ Next › ]  │
├────────────────────────────────────────────────────────────────────────────┤
│  [ Delete PO ]                  [ Cancel ]  [ Save ]  [ Finalize PO → ]    │
└────────────────────────────────────────────────────────────────────────────┘
```

- Line item pagination is fixed at 25 rows/page, mirroring GRN.
- `⋯` per line item → **Edit / Delete** (only while PO is Draft) — editing a line only ever changes `quantity_ordered`; the product a line points at is fixed at creation (`PurchaseOrderItemUpdate` deliberately omits `product_guid`, same reasoning as a GRN item's locked product picker in §4.4 — changing it would silently retarget any GRN line already matched against it).
- `[ Finalize PO → ]` is disabled with 0 line items.

**Finalize confirmation:**

```
┌──────────────────────────────────────────────┐
│  Finalize "PO-10005"?                     ✕  │
├──────────────────────────────────────────────┤
│  This will lock the PO — line items can no    │
│  longer be edited or deleted afterward.       │
│                                                 │
│  No inventory or putaway tasks are created by  │
│  this action. Goods will be matched against    │
│  this PO once a linked GRN is finalized.       │
│                                                 │
│                  [ Cancel ]  [ Finalize ]     │
└──────────────────────────────────────────────┘
```

**Final state (locked, showing receiving progress):**

```
┌────────────────────────────────────────────────────────────────────────────┐
│  PO-10003                                                                ✕ │
│  🔒 Final · Northwind Co. · Main DC · ◐ Partially Received                 │
├────────────────────────────────────────────────────────────────────────────┤
│  PO Number               Supplier                Warehouse                 │
│   PO-10003                 Northwind Co.           Main DC   (read-only)   │
│                                                                              │
│  ⓘ This PO is finalized. Line items can no longer be edited. Progress       │
│    below reflects everything received against it via linked GRNs so far.   │
│                                                                              │
│  ── Line Items (5) ── read-only ───────────────────────────────────────    │
│  SKU / NAME               QTY ORDERED   QTY RECEIVED   PROGRESS       ⋯    │
│  ──────────────────────────────────────────────────────────────────────   │
│  SKU-2010                        100             40    ▓▓▓▓░░░░░░ 40%  ⋯   │
│  Insulated Bottle                                                           │
│  ──────────────────────────────────────────────────────────────────────   │
│  SKU-2011                         30             30    ▓▓▓▓▓▓▓▓▓▓ 100% ⋯   │
│  Cork Coaster Set                                                           │
│  ... (no row-level ⋯ menu — view only; ⋯ opens "View matched GRNs")        │
│                                                                              │
│  Showing 1–5 of 5                                  [ ‹ Prev ]  [ Next › ]  │
├────────────────────────────────────────────────────────────────────────────┤
│                                                              [ Close ]      │
└────────────────────────────────────────────────────────────────────────────┘
```

- `QTY RECEIVED` / `PROGRESS` reflect `app_nwms_purchase_order_item.quantity_received`, which only ever accumulates — it's written by the matching step (§9), never editable here.
- **Per-line variance/exception badges live on the GRN side, not here** (§4.3's Final-state line item table) — a PO item only ever shows `matched` progress accumulating; it's the *GRN* line that carries `match_status` (`matched` / `quantity_variance` / `receiving_exception`), since that's the side of the transaction the anomaly actually occurred on.
- `⋯ → View matched GRNs` lists every GRN that has contributed to this line's `quantity_received`, each a link into that GRN's own detail panel (§4.3).

### 3.4 Add / Edit PO Item

```
┌──────────────────────────────────────────────┐
│  Add PO Item                              ✕  │
├──────────────────────────────────────────────┤
│  Product *                                     │
│  [ 🔍 Search SKU or name...              ▾]   │
│                                                 │
│  ⓘ A PO line must reference a product already   │
│    in your catalog — unlike a GRN line, there   │
│    is no "create new product" shortcut here,    │
│    since a PO describes what you're ordering    │
│    from a known catalog, not receiving unknowns.│
│                                                 │
│  Quantity Ordered *                            │
│  [ 100                                    ]    │
│                                                 │
│                        [ Cancel ] [ Add Item ] │
└──────────────────────────────────────────────┘
```

- Reused for **Edit** on an existing line item, prefilled, with the product picker locked (same locked-product convention as §4.4's GRN item edit form).

### 3.5 New PO (header only)

```
┌────────────────────────────────────┐
│  New Purchase Order               ✕  │
├────────────────────────────────────┤
│  Supplier *                           │
│  [ 🔍 Search suppliers...        ▾]  │
│  [ + New Supplier ]                   │
│                                        │
│  Warehouse *                          │
│  [ Main DC                      ▾]   │
│                                        │
│  ⓘ PO number is generated             │
│    automatically (e.g. PO-10006).     │
│    You'll add line items next.        │
│                                        │
│                   [ Cancel ] [ Create]│
└────────────────────────────────────┘
```

- `[ + New Supplier ]` opens a minimal inline form (`Name *`, `Address`, `Phone`, `Email`) that creates an `app_nwms_entity_hdr` row with `entity_type = "SUPPLIER"` and immediately selects it — there's no dedicated Suppliers admin page yet (PRD §3.12's frontend is "Not started"), so this inline quick-create is the only way to add one today, the same relationship §4.4's "Create new product" shortcut has to the (also not-yet-built) full product-catalog admin flow.
- Creating opens the PO Detail panel immediately afterward (`doc_status = Draft`, 0 items, server-assigned `po_number`) so the user can start adding items via §3.4.

### 3.6 Delete PO Confirmation

```
┌──────────────────────────────────────────────┐
│  Delete "PO-10005"?                       ✕  │
├──────────────────────────────────────────────┤
│  This draft PO has 3 line items. Deleting it  │
│  removes them too. This cannot be undone.     │
│                                                 │
│                     [ Cancel ]  [ Delete ]    │
└──────────────────────────────────────────────┘
```

Only reachable while `doc_status = Draft` — hidden/disabled once Final, same reasoning as GRN: a finalized PO may already be linked from a GRN's `po_guid`, and deleting it out from under that reference would orphan the match history.

---

## 4. Tab: GRN

**Purpose:** create/receive Goods Received Notes and their line items. A GRN starts as an editable **Draft** and becomes an immutable **Final** document — only Final GRNs generate `app_nwms_inventory` and `app_nwms_putaway_task` rows. A GRN may optionally link to a Purchase Order (§3) via `po_guid`, set once at creation and never changed afterward; when linked, finalizing runs a deterministic 2-way match against that PO's line items (FR-3.13) instead of falling through to §4.6's catalog-wide unknown-SKU flow. Backed by `app_nwms_grn` + `app_nwms_grn_item`.

### 4.1 Empty state (no GRNs yet)

```
┌────────────────────────────────────────────────────────────────────────────────────┐
│  🔍 Search GRN number...   [ Doc Status ▾ ]  [ Warehouse ▾ ]  [⭱ Upload GRN][+ New GRN]│
├────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                      │
│                       ┌──────────────────────────────────────┐                     │
│                       │              📋                       │                     │
│                       │         No GRNs yet                    │                     │
│                       │  Upload a GRN file, or create one       │                     │
│                       │  manually to start adding line items.   │                     │
│                       │                                          │                     │
│                       │  [ ⭱ Upload GRN ]      [ + New GRN ]    │                     │
│                       └──────────────────────────────────────┘                     │
│                                                                                      │
└────────────────────────────────────────────────────────────────────────────────────┘
```

### 4.2 Populated list state

```
┌────────────────────────────────────────────────────────────────────────────────────┐
│  🔍 Search GRN number...   [ Doc Status ▾ ]  [ Warehouse ▾ ]  [⭱ Upload GRN][+ New GRN]│
├────────────────────────────────────────────────────────────────────────────────────┤
│  GRN NUMBER    WAREHOUSE   LINKED PO    DOC STATUS   STATUS               ITEMS   ⋯ │
├────────────────────────────────────────────────────────────────────────────────────┤
│  GRN-2044      Main DC     —            ▤ Draft      —                      3    ⋯ │
│  GRN-2043      Main DC     PO-10004     ▤ Draft      —                      2    ⋯ │
│  GRN-2041      Main DC     —            🔒 Final     ● Allocated             8    ⋯ │
│  GRN-2039      Main DC     PO-10002     🔒 Final     ✓ Completed             5    ⋯ │
├────────────────────────────────────────────────────────────────────────────────────┤
│  Showing 1–4 of 4                                        [ ‹ Prev ]  [ Next › ]    │
└────────────────────────────────────────────────────────────────────────────────────┘
```

- `LINKED PO` shows `—` for an off-PO / ad-hoc receipt — still fully supported, `po_guid` is nullable (FR-3.5.9). A value here is a clickable link into that PO's detail panel (§3.3).
- Clicking a row (or `⋯ → View`) opens the **GRN Detail** side panel (§4.3).
- `⋯ → Edit` and `⋯ → Delete` are disabled once `doc_status = Final` — tooltip: "Finalized GRNs can't be edited."
- `STATUS` column shows `—` while Draft (nothing has happened to the goods yet); it only starts progressing (`Uploaded → Allocated → Partially Stored → Completed`) once Final.

### 4.3 GRN Detail — side panel with nested, paginated line items

**Draft state (editable):**

```
┌────────────────────────────────────────────────────────────────────────────┐
│  GRN-2043                                                                ✕ │
│  ▤ Draft · Main DC · Created 2026-08-01 by jane@acme.co                    │
├────────────────────────────────────────────────────────────────────────────┤
│  GRN Number (auto-generated)      Warehouse *                              │
│   GRN-2043                         [ Main DC                 ▾]            │
│                                                                              │
│  Linked Purchase Order (optional)                                          │
│  [ 🔍 Search PO number...                                    ▾]            │
│  ⓘ Only Final POs are offered here — matching against a still-editable     │
│    Draft PO would be reconciling against a moving target. Once set, this   │
│    link cannot be changed after the GRN is finalized.                      │
│                                                                              │
│  ⓘ This GRN is a draft. Inventory and putaway tasks are only created       │
│    once it's finalized.                                                    │
│                                                                              │
│  ── Line Items (2) ──────────────────────────────── [ + Add Item ]         │
│  SKU / NAME               BATCH      EXPIRY        QTY   LOCATION       ⋯  │
│  ──────────────────────────────────────────────────────────────────────   │
│  SKU-1005                 B-2207     2027-01-15     40   —               ⋯ │
│  Canvas Tote Bag                                                            │
│  ──────────────────────────────────────────────────────────────────────   │
│  SKU-1006                 B-2207     2027-01-15     25   B-03-02-01      ⋯ │
│  Ceramic Mug                                                                │
│                                                                              │
│  Showing 1–2 of 2                                  [ ‹ Prev ]  [ Next › ]  │
├────────────────────────────────────────────────────────────────────────────┤
│  [ Delete GRN ]                 [ Cancel ]  [ Save ]  [ Finalize GRN → ]   │
└────────────────────────────────────────────────────────────────────────────┘
```

- Line item pagination is fixed at 25 rows/page (`GET /grn-items?grn_guid=...&skip=&limit=25`).
- `⋯` per line item → **Edit / Delete** (only while GRN is Draft).
- `[ Finalize GRN → ]` is disabled with 0 line items. Clicking it opens a confirmation (see below) before committing.

**Finalize confirmation — off-PO receipt (unchanged from before):**

```
┌──────────────────────────────────────────────┐
│  Finalize "GRN-2044"?                     ✕  │
├──────────────────────────────────────────────┤
│  This will lock the GRN — it can no longer    │
│  be edited or deleted afterward.              │
│                                                 │
│  3 line items will create unlocated inventory  │
│  and 3 putaway tasks (visible on the Putaway   │
│  tab right after).                             │
│                                                 │
│                  [ Cancel ]  [ Finalize ]     │
└──────────────────────────────────────────────┘
```

**Finalize confirmation — PO-linked receipt:**

```
┌──────────────────────────────────────────────┐
│  Finalize "GRN-2043"?                     ✕  │
├──────────────────────────────────────────────┤
│  This will lock the GRN — it can no longer    │
│  be edited or deleted afterward.              │
│                                                 │
│  2 line items will be matched against PO-10004 │
│  before any inventory or putaway task is       │
│  created:                                      │
│   · Lines on the PO, within ordered quantity   │
│     → matched, downstream rows created         │
│   · Lines on the PO, over-received             │
│     → flagged quantity_variance, rows still    │
│       created                                  │
│   · Lines not on the PO at all                 │
│     → flagged receiving_exception, NO rows      │
│       created until you resolve them            │
│                                                 │
│                  [ Cancel ]  [ Finalize ]     │
└──────────────────────────────────────────────┘
```

**Final state (locked) — off-PO receipt:**

```
┌────────────────────────────────────────────────────────────────────────────┐
│  GRN-2041                                                                ✕ │
│  🔒 Final · Main DC · Created 2026-07-22 by jane@acme.co                   │
├────────────────────────────────────────────────────────────────────────────┤
│  GRN Number               Warehouse                                        │
│   GRN-2041                 Main DC                        (read-only)      │
│                                                                              │
│  ⓘ This GRN is finalized and can no longer be edited. Track placement of   │
│    these items on the Putaway tab.                                         │
│                                                                              │
│  ── Line Items (8) ── read-only ───────────────────────────────────────    │
│  SKU / NAME               BATCH      EXPIRY        QTY   LOCATION       ⋯  │
│  ──────────────────────────────────────────────────────────────────────   │
│  ... (no row-level ⋯ menu — view only)                                     │
│                                                                              │
│  Showing 1–8 of 8                                  [ ‹ Prev ]  [ Next › ]  │
├────────────────────────────────────────────────────────────────────────────┤
│                                                              [ Close ]      │
└────────────────────────────────────────────────────────────────────────────┘
```

**Final state (locked) — PO-linked receipt, with a MATCH column:**

```
┌────────────────────────────────────────────────────────────────────────────┐
│  GRN-2039                                                                ✕ │
│  🔒 Final · Main DC · Linked to PO-10002 · Created 2026-07-19               │
├────────────────────────────────────────────────────────────────────────────┤
│  GRN Number               Warehouse              Linked PO                 │
│   GRN-2039                 Main DC                 PO-10002  (read-only)   │
│                                                                              │
│  ── Line Items (5) ── read-only ───────────────────────────────────────    │
│  SKU / NAME               QTY   MATCH                          LOCATION ⋯  │
│  ──────────────────────────────────────────────────────────────────────   │
│  SKU-2010                  40   ✓ Matched                      A-01-04-02 ⋯│
│  Insulated Bottle                                                           │
│  ──────────────────────────────────────────────────────────────────────   │
│  SKU-2011                  50   ⚠ Quantity Variance (+20)      A-01-04-05 ⋯│
│  Cork Coaster Set          over PO-10002's outstanding qty by 20 units      │
│  ──────────────────────────────────────────────────────────────────────   │
│  SKU-2099                  10   ✕ Receiving Exception          —  Not      │
│  Unknown to PO-10002                                              placed   │
│  ⚠ Not on PO-10002 — no inventory/putaway task created. Resolve below.     │
│                                                                              │
│  Showing 1–5 of 5                                  [ ‹ Prev ]  [ Next › ]  │
├────────────────────────────────────────────────────────────────────────────┤
│                                                              [ Close ]      │
└────────────────────────────────────────────────────────────────────────────┘
```

- `MATCH` reflects `app_nwms_grn_item.match_status` (`matched` / `quantity_variance` / `receiving_exception`) — only populated when the GRN is PO-linked; absent (column hidden) on an off-PO GRN.
- A `receiving_exception` row's `LOCATION` stays permanently "Not placed" — no `Inventory`/`PutawayTask` row was ever created for it (FR-3.13.6) — until a human resolution clears the exception. Resolution is out of scope for this pass's UI (the tag/flag is human-visible; a dedicated resolve action isn't specified here, mirroring how FR-3.13's own tag-clearing note leaves that action open).
- `quantity_variance` and `receiving_exception` also surface as `po-quantity-variance` / `po-receiving-exception` tags on the product's DataHub SKU entity — visible later on the (not-yet-built) Heatmap view, not duplicated here.

### 4.4 Add / Edit GRN Item — with unknown-SKU hybrid handling

```
┌──────────────────────────────────────────────┐
│  Add GRN Item                             ✕  │
├──────────────────────────────────────────────┤
│  Product *                                     │
│  [ 🔍 Search SKU or name...              ▾]   │
│                                                 │
│   No match for "SKU-2099"                      │
│   [ + Create new product "SKU-2099" ]          │
│                                                 │
│  ── New product (minimal) ──                   │
│  SKU *              Name *                     │
│  [ SKU-2099      ]  [ Insulated Tumbler    ]   │
│  ⓘ Full details (category, cost, reorder       │
│    point) can be filled in later on the         │
│    Inventory tab.                                │
│                                                 │
│  Batch Number         Expiration Date          │
│  [                ]  [ 2027-01-15         ]    │
│                                                 │
│  Quantity Received *                           │
│  [ 10                                     ]    │
│                                                 │
│  Target Location (optional)                    │
│  [ 🔍 Search by location code...          ▾]   │
│  ⓘ If set, this item skips "Unallocated" and    │
│    starts the Putaway tab as "Pending           │
│    Placement" once the GRN is finalized.          │
│                                                 │
│                        [ Cancel ] [ Add Item ] │
└──────────────────────────────────────────────┘
```

- If the typed product text matches an existing SKU/name, a normal dropdown list appears instead of the "No match" affordance — same search-select behavior as any other product picker in the app.
- "Create new product" only asks for SKU + Name (the minimum to satisfy the FK) — this is the manual-entry equivalent of the upload wizard's per-row "Create new product" action (§4.7, Step 3).
- This same form (fields unchanged) is reused for **Edit** on an existing line item, prefilled, with the product picker locked (product can't be changed after creation — delete and re-add instead).
- This create/skip choice is only offered on a GRN with **no** linked PO. When the GRN is PO-linked, this same picker still lets you pick an existing product, but the "Create new product" shortcut is intentionally not offered — the deterministic match (§4.3) is what judges whether a SKU belongs on this receipt, not a human guess made line-by-line while typing.

### 4.5 New GRN (header only)

```
┌────────────────────────────────────┐
│  New GRN                          ✕  │
├────────────────────────────────────┤
│  Warehouse *                          │
│  [ Main DC                      ▾]   │
│                                        │
│  Linked Purchase Order (optional)     │
│  [ 🔍 Search PO number...        ▾]  │
│  ⓘ Leave blank for an off-PO / ad hoc  │
│    receipt. Only Final POs are listed. │
│                                        │
│  ⓘ GRN number is generated            │
│    automatically (e.g. GRN-2045).     │
│    You'll add line items next.        │
│                                        │
│                   [ Cancel ] [ Create]│
└────────────────────────────────────┘
```

Creating opens the GRN Detail panel immediately afterward (`doc_status = Draft`, 0 items, server-assigned `grn_number`) so the user can start adding items via §4.4.

### 4.6 Delete GRN Confirmation

```
┌──────────────────────────────────────────────┐
│  Delete "GRN-2044"?                       ✕  │
├──────────────────────────────────────────────┤
│  This draft GRN has 3 line items. Deleting    │
│  it removes them too. This cannot be undone.  │
│                                                 │
│                     [ Cancel ]  [ Delete ]    │
└──────────────────────────────────────────────┘
```

Only reachable while `doc_status = Draft` — the Delete action is hidden/disabled entirely once Final (deleting a Final GRN would orphan the inventory/putaway rows it already created, and — if PO-linked — the `quantity_received` it already accumulated onto the PO's line items).

### 4.7 Upload GRN — Step Wizard (mirrors Inventory Upload; auto-finalizes on import)

**Step 1 — Upload File + GRN Header**

```
┌──────────────────────────────────────────────────┐
│  Upload GRN                                    ✕  │
├──────────────────────────────────────────────────┤
│  Step 1 of 4 — Upload File                        │
│                                                     │
│  Warehouse *                                       │
│  [ Main DC                             ▾]         │
│  ⓘ GRN number is generated automatically.          │
│                                                     │
│  PO Number (optional)                              │
│  [ PO-10004                            ]           │
│  ⓘ Must match an existing Final PO for this        │
│    tenant, or the upload is refused outright        │
│    rather than silently importing unmatched.        │
│                                                     │
│   ┌─────────────────────────────────────────┐    │
│   │     Drag & drop your .csv / .xlsx file    │    │
│   │              or click to browse            │    │
│   └─────────────────────────────────────────┘    │
│                                                     │
│                              [ Cancel ] [ Next › ] │
└──────────────────────────────────────────────────┘
```

**Step 2 — Map Columns**

```
┌──────────────────────────────────────────────────┐
│  Upload GRN                                    ✕  │
├──────────────────────────────────────────────────┤
│  Step 2 of 4 — Map Columns                        │
│                                                     │
│   FILE COLUMN            →   MAPS TO               │
│   ───────────────────────────────────────────     │
│   "Item Code"             →  [ SKU *          ▾]  │
│   "Item Name"              →  [ Product Name  ▾]  │
│   "Lot"                   →  [ Batch Number   ▾]  │
│   "Exp Date"                →  [ Expiration Date▾] │
│   "Qty Received"            →  [ Qty Received *▾] │
│   "Bin"                   →  [ Location Code  ▾]  │
│                                                     │
│   * required field. "Product Name" is only used     │
│   if the SKU doesn't exist yet (see next step).      │
│                                                     │
│                   [ ‹ Back ]  [ Cancel ] [ Next › ]│
└──────────────────────────────────────────────────┘
```

**Step 3 — Validation, with per-row unknown-SKU actions (no linked PO):**

```
┌──────────────────────────────────────────────────┐
│  Upload GRN                                    ✕  │
├──────────────────────────────────────────────────┤
│  Step 3 of 4 — Review Issues                      │
│                                                     │
│  ✓ 15 rows ready to import                         │
│  ⚠  2 rows reference an unknown SKU:               │
│                                                     │
│   ROW   SKU          ACTION                        │
│   ─────────────────────────────────────────       │
│   6      SKU-2099     [ Create new product  ▾]     │
│   11     SKU-2101     [ Skip this row       ▾]     │
│                                                     │
│  ⚠  1 row has other issues:                        │
│   ROW   ISSUE                                      │
│   ─────────────────────────────────────────       │
│   14     Missing Qty Received                      │
│                                                     │
│   [ Download error rows ]                          │
│                                                     │
│                   [ ‹ Back ]  [ Cancel ] [ Next › ]│
└──────────────────────────────────────────────────┘
```

- Each unknown-SKU row defaults to "Create new product" (using the mapped Product Name column if present, else the SKU itself as a placeholder name) — the user can switch it to "Skip this row" per row.

**Step 3 — same screen, but PO-linked (no per-row unknown-SKU choice offered):**

```
┌──────────────────────────────────────────────────┐
│  Upload GRN                                    ✕  │
├──────────────────────────────────────────────────┤
│  Step 3 of 4 — Review Issues · Linked to PO-10004  │
│                                                     │
│  ✓ 15 rows ready to import                         │
│  ⓘ  2 rows reference a SKU not yet in your catalog: │
│                                                     │
│   ROW   SKU                                        │
│   ─────────────────────────────────────────       │
│   6      SKU-2099     will be skipped               │
│   11     SKU-2101     will be skipped               │
│                                                     │
│  ⓘ This upload is linked to PO-10004. Whether a     │
│    known SKU belongs on this receipt is decided     │
│    deterministically by matching against that PO     │
│    after import (§3) — not by a create/skip choice   │
│    made here. A completely unrecognized SKU still    │
│    can't be imported without a product to attach to, │
│    so those two rows are skipped either way.          │
│                                                     │
│  ⚠  1 row has other issues:                        │
│   ROW   ISSUE                                      │
│   ─────────────────────────────────────────       │
│   14     Missing Qty Received                      │
│                                                     │
│   [ Download error rows ]                          │
│                                                     │
│                   [ ‹ Back ]  [ Cancel ] [ Next › ]│
└──────────────────────────────────────────────────┘
```

**Step 4 — Confirm Import**

```
┌──────────────────────────────────────────────────┐
│  Upload GRN                                    ✕  │
├──────────────────────────────────────────────────┤
│  Step 4 of 4 — Confirm                             │
│                                                     │
│   15 GRN line items will be created.                │
│   1 new product will be created (SKU-2099).          │
│   1 row will be skipped (see previous step).         │
│                                                     │
│   ⚠ This GRN is set FINAL immediately on import —    │
│     it cannot be edited afterward, and inventory +    │
│     putaway tasks are created right away.              │
│                                                     │
│                 [ ‹ Back ]  [ Cancel ] [ Import ]  │
└──────────────────────────────────────────────────┘
```

When PO-linked, this step's copy adds one more line: "Line items will then be matched against PO-10004 — see §3.3 for how matched / quantity-variance / receiving-exception rows are each handled."

**Post-import banner** (shown on the GRN tab after closing the wizard)

```
┌────────────────────────────────────────────────────────────────────────────────────┐
│  ✓  GRN-2046 imported and finalized — 15 items, 1 new product.  [ View GRN ]        │
└────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 5. Tab: Putaway

**Purpose:** answer "where is item X right now" for every unit that came in through an inventory upload or a **finalized** GRN, and drive manual placement for anything not yet shelved. Backed by `app_nwms_putaway_task`. Draft GRN line items never appear here — see §6. A `receiving_exception` GRN line (§4.3) never appears here either, by design — it never got an `Inventory`/`PutawayTask` row created for it in the first place.

### 5.1 Summary + Filters

```
┌────────────────────────────────────────────────────────────────────────────────────┐
│  ┌───────────────┐ ┌───────────────┐ ┌───────────────────┐ ┌───────────────┐       │
│  │ Total Tasks    │ │ Unallocated   │ │ Pending Placement │ │ Placed         │       │
│  │      18        │ │  ⚠   6        │ │       5            │ │     7          │       │
│  └───────────────┘ └───────────────┘ └───────────────────┘ └───────────────┘       │
├────────────────────────────────────────────────────────────────────────────────────┤
│  🔍 Search SKU or name...   [ All ● ] [ Unallocated ] [ Pending Placement ] [ Placed ]│
│                                                        [ Warehouse ▾ ]  [ Source ▾ ]  │
└────────────────────────────────────────────────────────────────────────────────────┘
```

- Stat tiles are clickable — they set the corresponding filter chip.
- `Source ▾` filters by `app_nwms_putaway_task.source` (`Inventory Upload` / `GRN`).

### 5.2 Populated list state (mixed statuses — this IS the "where is it" report)

```
┌────────────────────────────────────────────────────────────────────────────────────┐
│  SKU / NAME            QTY   SOURCE              STATUS              LOCATION    ⋯ │
├────────────────────────────────────────────────────────────────────────────────────┤
│  SKU-1002               12   Inventory Upload     ⚠ Unallocated      —  Unassigned⋯│
│  Steel Water Bottle           #INV-2026-014                                        │
│  ──────────────────────────────────────────────────────────────────────────────── │
│  SKU-1005               40   GRN #GRN-2044        ⚠ Unallocated      —  Unassigned⋯│
│  Canvas Tote Bag                                                                    │
│  ──────────────────────────────────────────────────────────────────────────────── │
│  SKU-1006               25   GRN #GRN-2044        ● Pending Placement            ⋯│
│  Ceramic Mug                                        → Assigned to B-03-02-01        │
│  ──────────────────────────────────────────────────────────────────────────────── │
│  SKU-1001              240   Inventory Upload     ✓ Placed          A-01-01-04    ⋯│
│  Blue Cotton Tee              #INV-2026-014                                        │
│  ──────────────────────────────────────────────────────────────────────────────── │
│  SKU-1004               88   Inventory Upload     ✓ Placed          A-02-03-01    ⋯│
│  Bamboo Cutlery                #INV-2026-014                                        │
├────────────────────────────────────────────────────────────────────────────────────┤
│  Showing 1–5 of 18                                        [ ‹ Prev ]  [ Next › ]   │
└────────────────────────────────────────────────────────────────────────────────────┘
```

Row-level actions (via `⋯`, contextual to status):

| Status | Available actions |
|---|---|
| **Unallocated** | `Assign Location` |
| **Pending Placement** | `Confirm Placement`, `Reassign Location` |
| **Placed** | `View Details` (read-only in this phase) |

### 5.3 Empty state

```
┌────────────────────────────────────────────────────────────────────────────────────┐
│                                                                                      │
│                       ┌──────────────────────────────────────┐                     │
│                       │              🗺                        │                     │
│                       │      Nothing to put away                │                     │
│                       │  Items appear here once you upload       │                     │
│                       │  inventory or finalize a GRN with          │                     │
│                       │  quantity that has no location yet.        │                     │
│                       └──────────────────────────────────────┘                     │
│                                                                                      │
└────────────────────────────────────────────────────────────────────────────────────┘
```

### 5.4 Row Detail Drawer — "Where is it at" answer, fully expanded

```
┌──────────────────────────────────────────────┐
│  Putaway Task — SKU-1001                  ✕  │
├──────────────────────────────────────────────┤
│  Product        Blue Cotton Tee (SKU-1001)   │
│  Quantity       240                          │
│  Batch          — none                       │
│  Source         Inventory Upload             │
│                 #INV-2026-014 (2026-07-20)   │
│  Status         ✓ Placed                     │
│                                               │
│  ── Current Location ──                      │
│  Warehouse       Main DC                     │
│  Floor           1                           │
│  Rack            A (Row A, Aisle 01)         │
│  Shelf / Bin     Shelf 01 · Bin 04           │
│  Location Code   A-01-01-04                  │
│  QR Token        •••• (tap to reveal)        │
│                                               │
│  Placed by       jane@acme.co · 2026-07-21   │
│                                               │
│                                    [ Close ] │
└──────────────────────────────────────────────┘
```

For an **Unallocated** row, the same drawer instead shows:

```
┌──────────────────────────────────────────────┐
│  Putaway Task — SKU-1002                  ✕  │
├──────────────────────────────────────────────┤
│  Product        Steel Water Bottle (SKU-1002) │
│  Quantity       12                            │
│  Batch          — none                        │
│  Source         Inventory Upload              │
│                 #INV-2026-014 (2026-07-20)    │
│  Status         ⚠ Unallocated                 │
│                                                │
│  ── Current Location ──                       │
│  Not yet assigned. This stock is on-hand but   │
│  has no storage location.                       │
│                                                │
│              [ Close ]     [ Assign Location ]│
└──────────────────────────────────────────────┘
```

### 5.5 Assign Location (manual — no AI suggestion in this phase)

```
┌──────────────────────────────────────────────┐
│  Assign Location — SKU-1002               ✕  │
├──────────────────────────────────────────────┤
│  Quantity to place: 12                         │
│                                                 │
│  Warehouse      [ Main DC              ▾]     │
│  Floor          [ Floor 1              ▾]     │
│  Location       [ B-03-02-01           ▾]     │
│                  (search by location code       │
│                   or scan QR)                    │
│                                                 │
│  ⓘ Selecting a location sets status to          │
│    "Pending Placement" until physically         │
│    confirmed on the floor.                       │
│                                                 │
│                        [ Cancel ] [ Assign ]   │
└──────────────────────────────────────────────┘
```

### 5.6 Confirm Placement (associate confirms the physical move happened)

```
┌──────────────────────────────────────────────┐
│  Confirm Placement — SKU-1006             ✕  │
├──────────────────────────────────────────────┤
│  Assigned location:  B-03-02-01                │
│  Quantity:           25                        │
│                                                 │
│  Confirm that this quantity has been physically │
│  placed at this location.                       │
│                                                 │
│                [ Cancel ]  [ Confirm Placed ]  │
└──────────────────────────────────────────────┘
```

On confirm: `app_nwms_putaway_task.status → 'stored'`, `confirmed_location_guid` set, and a matching `app_nwms_inventory` row is created/updated with `layout_node_location_guid` populated — closing the loop back to the Inventory tab's on-hand figures.

---

## 6. State Flow Summary

**Stage A — PO lifecycle (optional, independent of any GRN):**

```
PO, manual creation ──▶  doc_status: DRAFT  ──[+ Add Item / Edit / Delete]──▶  (loops)
                                  │
                                  │  [ Finalize PO ]  (manual, PO tab — one-way)
                                  ▼
                          doc_status: FINAL  (locked — no further edits/deletes)
                                  │
                                  ▼
                    status: open  ── no downstream Postgres rows created ──
                          (an expectation only, until a GRN matches against it)
```

**Stage B — GRN document lifecycle (gates whether Stage C happens at all):**

```
GRN, manual creation ──▶  doc_status: DRAFT  ──[+ Add Item / Edit / Delete /
                                  │              optionally link a Final PO]──▶  (loops)
                                  │
                                  │  [ Finalize GRN ]  (manual, GRN tab — one-way)
                                  ▼
                          doc_status: FINAL  (locked — no further edits/deletes)
                                  │
                    ┌─────────────┴──────────────┐
                    │ po_guid is set              │ po_guid is null
                    ▼                              ▼
        2-way match runs first (§3/§9):     no match — every line proceeds
          matched / quantity_variance             directly, same as before
          → proceeds, accumulates onto
            the PO item's quantity_received
          receiving_exception
          → this line does NOT proceed
                    │                              │
                    └─────────────┬────────────────┘
                                  ▼
GRN, file upload  ─────────────▶ doc_status: FINAL immediately on import
  (PO Number field optional, same match/skip rule applies)          │
                                                                      ▼
                              bulk-creates app_nwms_inventory (unlocated)
                              + app_nwms_putaway_task rows, one pair per
                              surviving line item (excludes receiving_exception lines)
```

- A PO's own `status` (`open` / `partially_received` / `closed`, §3.2) is recomputed as a side effect of Stage B's match step, every time a linked GRN finalizes — it is never set directly from the PO tab.

**Stage C — Putaway (unchanged from before; starts once Stage B produces tasks, or immediately for Inventory Upload which has no draft concept):**

```
Inventory Upload  ──┐
                     ├──▶  app_nwms_putaway_task (status: pending / "Unallocated")
GRN → Finalized  ────┘                │
                                       │  [ Assign Location ]  (manual, Putaway tab)
                                       ▼
                           status: allocated / "Pending Placement"
                                       │
                                       │  [ Confirm Placement ] (manual, Putaway tab)
                                       ▼
                           status: stored / "Placed"
                                       │
                                       ▼
                     app_nwms_inventory.layout_node_location_guid populated
                                       │
                                       ▼
                      Reflected back on Inventory tab's ON-HAND / location detail
```

---

## 7. Field-to-Data Mapping (for implementation reference)

| UI Element | Backend Source |
|---|---|
| Inventory list `ON-HAND` | `SUM(app_nwms_inventory.quantity_on_hand)` grouped by `product_guid` |
| Inventory list `STATUS` | `app_nwms_product.status` |
| Upload wizard Step 2 mapping | User-driven, submitted as `mapping_json` on `app_nwms_data_import_job` |
| Upload wizard Step 3 issues | `validation_findings` on `app_nwms_data_import_job` |
| PO list `PO NUMBER` | `app_nwms_purchase_order.po_number` (server-generated, `PO-10000` upward) |
| PO list `STATUS` | `app_nwms_purchase_order.status` (`open` / `partially_received` / `closed`) — recomputed by the match step, never user-set |
| PO list `DOC STATUS` | `app_nwms_purchase_order.doc_status` (`DRAFT` / `FINAL`) |
| PO Detail line item `QTY RECEIVED` / `PROGRESS` | `app_nwms_purchase_order_item.quantity_received` accumulated across every matched/variance GRN line |
| "New PO" `+ New Supplier` | Creates a minimal `app_nwms_entity_hdr` row (`entity_type = "SUPPLIER"`, `name` required) |
| "Finalize PO" | Sets `app_nwms_purchase_order.doc_status = FINAL`. Creates no downstream rows (FR-3.13.2). |
| GRN list `LINKED PO` | `app_nwms_grn.po_guid` → `app_nwms_purchase_order.po_number`, or `—` if null |
| GRN list `DOC STATUS` | `app_nwms_grn.doc_status` (`DRAFT` / `FINAL`) |
| GRN list `STATUS` | `app_nwms_grn.status` — shown as `—` while `doc_status = DRAFT`; progresses `uploaded → allocated → partially_stored → completed` once `FINAL` |
| GRN Detail nested line items | `app_nwms_grn_item` where `grn_guid = :guid`, paginated `skip`/`limit=25` |
| GRN Detail (PO-linked) `MATCH` column | `app_nwms_grn_item.match_status` (`matched` / `quantity_variance` / `receiving_exception`) — only populated when `app_nwms_grn.po_guid` is set |
| "Create new product" (unknown SKU, manual or upload, off-PO only) | Creates a minimal `app_nwms_product` row (`sku` + `name` only) before creating the `app_nwms_grn_item` that references it |
| "Finalize GRN" | Runs the PO match first if `po_guid` is set (accumulating onto `app_nwms_purchase_order_item.quantity_received` and writing `match_status`/`matched_po_item_guid` per line), then sets `app_nwms_grn.doc_status = FINAL` and bulk-creates one `app_nwms_inventory` (unlocated) + one `app_nwms_putaway_task` per line item that isn't a `receiving_exception` |
| GRN Upload wizard PO Number field | Resolved server-side to `app_nwms_grn_import_job.po_guid`; the upload is refused with an error if the number doesn't match an existing PO for the tenant, rather than silently importing unmatched |
| GRN Upload wizard Step 4 | Creates the GRN with `doc_status = FINAL` directly, running the same finalize side-effects (including the PO match, if linked) synchronously at import commit |
| Putaway list `SOURCE` | `app_nwms_putaway_task.source` + `source_guid` (resolves to import job # or GRN #) |
| Putaway list `STATUS` | `app_nwms_putaway_task.status` (`pending`→Unallocated, `allocated`→Pending Placement, `stored`→Placed) |
| Putaway list `LOCATION` | `confirmed_location_guid` → `app_nwms_wh_layout_node_location.location_code` (falls back to `suggested_location_guid` when Pending Placement, else "Unassigned") |
| Detail drawer location breadcrumb | Join `app_nwms_wh_layout_node_location` → `app_nwms_wh_layout_node` → `app_nwms_wh_floor` → `app_nwms_warehouse` |
| "Assign Location" picker | Lists `app_nwms_wh_layout_node_location` where `status = 'active'`, scoped to selected warehouse/floor |

**Deliberately hidden in this non-agentic phase:** `demand_classification`, `demand_rationale` (Product), `ai_confidence`, `ai_allocation_rationale` (Putaway Task, GRN Item). These surface once Agents 1–3 (and the still-unscoped putaway-suggestion agent, see PRD §3.5 note) are wired in. The PO ↔ GRN `match_status` badge is the one exception in this phase that's shown live rather than hidden — it's deterministic arithmetic (`agent_specifications.md` §9), not an agent output, so there's nothing to wait on.

**Still out of scope, even with Purchase Order now in:** 3-way matching (PO + GRN + supplier invoice, adding price/billing verification) — an Accounts Payable concern, deferred per PRD §3.13's own note; a dedicated Suppliers/Buyers admin page beyond the inline quick-create in §3.5 (PRD §3.12's frontend column is "Not started"); and a UI action to resolve a `receiving_exception` line (§4.3) — the flag is visible, but clearing it is not yet wired to any button in this pass.
