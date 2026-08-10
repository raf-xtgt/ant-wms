# ASCII UX — Order Fulfillment Page

**Route:** `/fulfillment`
**Scope:** Non-agentic phase — PRD section 3.8 (Order Fulfillment & Picking), end to end: order creation → picking route generation → picking list → discrepancy report → packing list → shipped. Route generation is a real, permanent **deterministic** implementation (not a stub) — see §5. `ai_confidence`/`ai_allocation_rationale`-style fields don't exist on this domain at all (see PRD §3.8 note), so there's nothing else to hide in this phase beyond the not-yet-available "Agentic" route generation option.
**File:** `ant-wms/frontend/app/fulfillment/page.tsx` (currently a placeholder — this doc specs its real implementation)

---

## 0. Legend

```
●  active/selected state          ▾  dropdown                    ⋯  row overflow menu
○  inactive/empty state           ✕  close                       ⭱  upload
🔍  search input                  ▴▾ sortable column              ⚠  warning / attention
⚙  deterministic (available)       🤖 agentic (not available yet — see §5)
```

---

## 1. Page Frame (within existing AppShell sidebar)

```
┌────────────┬────────────────────────────────────────────────────────────────────────┐
│  ANT WMS   │  Order Fulfillment                                                      │
│ Operations ├────────────────────────────────────────────────────────────────────────┤
├────────────┤  🔍 Search order #...  [ Status ▾ ]  [ Channel ▾ ]        [ + New Order ]│
│ Dashboard  │ ───────────────────────────────────────────────────────────────────── │
│ Floor      │                                                                          │
│ Goods      │        (order list renders here — see §2)                              │
│ Fulfillment●│                                                                          │
│ Trends     │                                                                          │
│            │                                                                          │
│ [Collapse] │                                                                          │
│ [Logout]   │                                                                          │
└────────────┴────────────────────────────────────────────────────────────────────────┘
```

The rest of this doc zooms into the content pane only (right side).

---

## 2. Orders List

### 2.1 Empty state (no orders yet)

```
┌────────────────────────────────────────────────────────────────────────────────────┐
│  🔍 Search order #...        [ Status ▾ ]        [ Channel ▾ ]      [ + New Order ] │
├────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                      │
│                       ┌──────────────────────────────────────┐                     │
│                       │              📦                       │                     │
│                       │        No orders yet                   │                     │
│                       │  Create your first outbound order to    │                     │
│                       │  start the picking → packing → shipping  │                     │
│                       │  flow.                                    │                     │
│                       │                                          │                     │
│                       │           [ + New Order ]                │                     │
│                       └──────────────────────────────────────┘                     │
│                                                                                      │
└────────────────────────────────────────────────────────────────────────────────────┘
```

### 2.2 Populated list state

```
┌────────────────────────────────────────────────────────────────────────────────────┐
│ 🔍 Search order #.. [All●][Pending][Picking][Packed][Shipped][Cancelled] [Channel▾] │
├────────────────────────────────────────────────────────────────────────────────────┤
│  ORDER #   WAREHOUSE  CHANNEL     ITEMS  STATUS        ROUTE            CREATED   ⋯ │
├────────────────────────────────────────────────────────────────────────────────────┤
│  10021     Main DC    Shopify       4    ● Picking      ⚙ Deterministic 2026-07-27⋯ │
│  10020     Main DC    Wholesale     2    ○ Pending       — not generated 2026-07-27⋯│
│  10018     Main DC    Shopify       6    ✓ Packed       ⚙ Deterministic 2026-07-26⋯ │
│  10015     Main DC    Shopify       3    ✓ Shipped      ⚙ Deterministic 2026-07-24⋯ │
├────────────────────────────────────────────────────────────────────────────────────┤
│  Showing 1–4 of 4                                        [ ‹ Prev ]  [ Next › ]    │
└────────────────────────────────────────────────────────────────────────────────────┘
```

- Clicking a row opens **Order Detail** (§4).
- `ROUTE` column reflects the order's most recent `app_nwms_picking_route.generation_method`, or "not generated" if none exists yet.
- `order_number` (`10021`, ...) is server-generated the same way `grn_number` is — tenant-scoped auto-increment starting at 10000, no prefix (matches `app_nwms_wh_layout_node_location.running_number`'s bare-number style exactly, unlike `grn_number` which got a `"GRN-"` prefix).

---

## 3. Create Order

```
┌──────────────────────────────────────────────────┐
│  New Order                                     ✕  │
├──────────────────────────────────────────────────┤
│  Warehouse *              Channel                  │
│  [ Main DC            ▾] [ Shopify           ▾]   │
│  ⓘ Order number is generated automatically.        │
│                                                     │
│  ── Line Items ──────────────────── [ + Add Row ]  │
│  PRODUCT                          QTY REQUESTED  ⋯ │
│  ───────────────────────────────────────────      │
│  [ 🔍 SKU-1001 Blue Cotton Tee  ▾] [ 10        ] ⋯ │
│  [ 🔍 SKU-1004 Bamboo Cutlery   ▾] [ 5         ] ⋯ │
│                                                     │
│                              [ Cancel ] [ Create ] │
└──────────────────────────────────────────────────┘
```

- `⋯` per row → Remove row. At least one line item required.
- No inventory-availability check at creation time in this phase — an order can be created even if a product has insufficient on-hand stock; that surfaces later as a short-pick during picking (§6) rather than blocking order entry.
- `Warehouse` scopes which locations the deterministic route generator (§5) considers later — it's required at creation, not optional.
- Creates `app_nwms_order` (`order_number` auto-generated, `status="pending"`) + one `app_nwms_order_item` per row.

---

## 4. Order Detail

```
┌────────────────────────────────────────────────────────────────────────────┐
│  10021                                                                   ✕ │
│  ● Picking · Main DC · Shopify · Created 2026-07-27                        │
├────────────────────────────────────────────────────────────────────────────┤
│  ── Line Items ──────────────────────────────────────────────────────      │
│  PRODUCT                    QTY REQUESTED   QTY PICKED                     │
│  ──────────────────────────────────────────────────────────────────────   │
│  SKU-1001 Blue Cotton Tee          10            10                        │
│  SKU-1004 Bamboo Cutlery            5             5                        │
│  SKU-1002 Steel Water Bottle        8             6  ⚠                     │
│  SKU-1006 Ceramic Mug               12            0                        │
│                                                                              │
│  ── Picking Route ── ⚙ Deterministic, generated 2026-07-27                 │
│  2 of 4 steps complete                        [ View Picking List → ]      │
├────────────────────────────────────────────────────────────────────────────┤
│                                                              [ Close ]     │
└────────────────────────────────────────────────────────────────────────────┘
```

Bottom-of-panel action area is contextual to `Order.status`:

| Status | Action shown |
|---|---|
| **Pending** (no route yet) | `[ Generate Picking Route → ]` (§5) |
| **Picking** (route exists, steps incomplete) | `[ View Picking List → ]` (§6) |
| **Picking** (all steps complete) | `[ View Discrepancy Report → ]` (§7) |
| **Packed** | `[ View Packing List ]` · `[ Mark Shipped → ]` (§9) |
| **Shipped** | read-only — no further actions |
| **Cancelled** | read-only — no further actions |

`Cancelled` is reachable via the same generic `PATCH /orders/{guid}` used for `channel`/other field edits — that endpoint is deliberately left exactly as-is (no new transition guards added anywhere), so in practice **any** status value in the pattern remains settable through it, not just `Cancelled`. The dedicated endpoints in §5/§8/§9 are additional, better paths for those specific transitions; they don't replace or lock down the generic PATCH.

---

## 5. Generate Picking Route — deterministic / agentic toggle

```
┌──────────────────────────────────────────────┐
│  Generate Picking Route — 10021           ✕  │
├──────────────────────────────────────────────┤
│  4 line items · 35 units total                 │
│                                                 │
│  Generation Method                             │
│  (●) ⚙ Deterministic                            │
│       Sorts picks by shelf location (row →      │
│       aisle → shelf → bin) to minimize walking    │
│       distance.                                    │
│  (○) 🤖 Agentic (AI)        🔒 Not available yet │
│       Requires a Warehouse Optimization agent —    │
│       see PRD §3.8.                                 │
│                                                 │
│                  [ Cancel ]  [ Generate Route ]│
└──────────────────────────────────────────────┘
```

- The "Agentic" radio option is visibly present but disabled — this is the toggle point PRD §3.8's note calls for: the UI, the request payload, and the `generation_method` column all already support a second value, so wiring in an agent later is additive, not a redesign.
- **Deterministic algorithm (v1 scope):** one `PickingStep` per `OrderItem` (no split-location picking in this phase — each item is picked from a single resolved location, e.g. the location currently holding the most on-hand quantity for that product). Steps are ordered by `step_sequence`, sorted by the resolved location's `row_code → aisle_code → shelf_number → bin_number`, so walking the sequence in order roughly walks the warehouse in one direction rather than back-and-forth.
- On generate: calls a dedicated `POST /orders/{guid}/generate-picking-route` endpoint — all resolution/sorting/creation logic lives in the service layer, not the frontend. It creates one `app_nwms_picking_route` (`status="generated"`, `generation_method="deterministic"`) + N `app_nwms_picking_step` rows, sets `Order.status="picking"`, one transaction. If any order item's product has no located inventory to resolve a location from, the endpoint fails with a clear list of the unresolvable SKUs rather than generating a partial or invalid route.

---

## 6. Picking List — what the floor associate works from

```
┌────────────────────────────────────────────────────────────────────────────────────┐
│  Picking List — 10021                                              ⚙ Deterministic   │
├────────────────────────────────────────────────────────────────────────────────────┤
│  SEQ   PRODUCT                  LOCATION        QTY TO PICK   PICKED    STATUS   ⋯  │
├────────────────────────────────────────────────────────────────────────────────────┤
│  1     SKU-1001 Blue Cotton Tee A-01-01-04            10      [ 10  ]  ✓ Picked  ⋯  │
│  2     SKU-1004 Bamboo Cutlery  A-02-03-01             5      [  5  ]  ✓ Picked  ⋯  │
│  3     SKU-1002 Steel Water Btl B-03-02-01             8      [  6  ]  ⚠ Short   ⋯  │
│  4     SKU-1006 Ceramic Mug     B-03-02-04            12      [    ]  ○ Pending  ⋯  │
├────────────────────────────────────────────────────────────────────────────────────┤
│  2 of 4 steps complete                          [ View Discrepancy Report ]         │
└────────────────────────────────────────────────────────────────────────────────────┘
```

- `⋯` per row → **Mark Picked** — opens a small inline quantity entry (defaults to `quantity_to_pick`, editable down for a short pick). Confirming calls a dedicated `POST /picking-steps/{guid}/mark-picked` endpoint (not a generic PATCH) that sets `quantity_actually_picked` + `status="completed"`, updates the matching `OrderItem.quantity_picked`, and checks whether every step on the route is now `completed` — if so, it also flips the parent `PickingRoute.status="completed"` in the same call. The "⚠ Short" badge shown here isn't a stored status value — it's derived purely by comparing `quantity_actually_picked < quantity_to_pick` at display time.
- `[ View Discrepancy Report ]` enables once every step has been marked complete (whether short or full) — see §7.
- Rows are read-only in `SEQ` and `LOCATION` — the associate can't reorder or reassign a step in this phase, only record what was actually picked.

---

## 7. Discrepancy Report

```
┌──────────────────────────────────────────────┐
│  Discrepancy Report — 10021                ✕  │
├──────────────────────────────────────────────┤
│  PRODUCT                   REQUESTED  PICKED  Δ│
│  ────────────────────────────────────────────  │
│  SKU-1001 Blue Cotton Tee       10       10   —│
│  SKU-1004 Bamboo Cutlery         5        5   —│
│  SKU-1002 Steel Water Bottle     8        6  ⚠-2│
│  SKU-1006 Ceramic Mug            12      12   —│
│                                                 │
│  ⚠ 1 item short — review before packing.        │
│                                                 │
│                        [ Close ] [ Proceed → ]│
└──────────────────────────────────────────────┘
```

- Backed by a dedicated read endpoint, `GET /orders/{guid}/discrepancy-report`, computed directly from `PickingStep.quantity_to_pick` vs `quantity_actually_picked` per product — no separate stored "report" record, generated on demand.
- `[ Proceed → ]` is available regardless of shortages (short-picked orders can still ship partial in this phase — no backorder/split-shipment handling exists). Proceeding enables packing list generation (§8).

---

## 8. Packing List

```
┌──────────────────────────────────────────────┐
│  Packing List — 10021                      ✕  │
├──────────────────────────────────────────────┤
│  Channel: Shopify                              │
│                                                 │
│  PRODUCT                     QTY PACKED         │
│  ─────────────────────────────────────────    │
│  SKU-1001 Blue Cotton Tee         10           │
│  SKU-1004 Bamboo Cutlery           5           │
│  SKU-1002 Steel Water Bottle       6           │
│  SKU-1006 Ceramic Mug             12           │
│                                                 │
│  [ Print / Export ]                            │
│                                                 │
│                          [ Close ] [ Confirm ]│
└──────────────────────────────────────────────┘
```

- `QTY PACKED` = each item's `quantity_picked` (not `quantity_requested`) — you can only pack what was actually picked.
- No dedicated customer/ship-to field exists on `app_nwms_order` (only `order_number`, `channel`, `status`, `order_date`) — "Channel" is the only identifying context available for this document in the current schema. If a real ship-to address is needed later, that's a schema gap, not a UI one.
- `[ Confirm ]` calls `POST /orders/{guid}/confirm-packing`, guarded to require the order's `PickingRoute.status == "completed"` first — sets `Order.status="packed"`.

---

## 9. Mark Shipped

```
┌──────────────────────────────────────────────┐
│  Mark Order Shipped — 10021                ✕  │
├──────────────────────────────────────────────┤
│  Confirm this order has been packed and        │
│  handed off for delivery.                       │
│                                                 │
│  ⚠ FR-3.8.11 calls for generating a "delivery   │
│    order" — there's no dedicated data model      │
│    for one yet (no carrier/tracking fields         │
│    anywhere in the schema). This action only       │
│    transitions order status to Shipped for now.     │
│                                                 │
│                  [ Cancel ]  [ Mark Shipped ]  │
└──────────────────────────────────────────────┘
```

- Calls `POST /orders/{guid}/mark-shipped`, guarded to require `Order.status == "packed"` first — sets `Order.status="shipped"`, the terminal state. No further actions available from Order Detail afterward.

---

## 10. State Flow Summary

```
[ + New Order ]  (warehouse required; order_number auto-generated, bare number from 10000)
        │
        ▼
Order.status: pending  (app_nwms_order + app_nwms_order_item rows created)
        │
        │  POST /orders/{guid}/generate-picking-route  — ⚙ Deterministic or 🤖 Agentic (locked)
        ▼
app_nwms_picking_route (status: generated, generation_method: deterministic)
app_nwms_picking_step  × N  (status: pending, ordered by warehouse location)
        │
Order.status: picking
        │
        │  POST /picking-steps/{guid}/mark-picked  per step, on the floor  (Picking List, §6)
        ▼
app_nwms_picking_step.status → completed  ("short" is derived for display, not stored)
app_nwms_order_item.quantity_picked updated per step
        │
        │  (last step completed — route auto-flips to completed in the same call)
        ▼
app_nwms_picking_route.status: completed
        │
        │  GET /orders/{guid}/discrepancy-report → [ Proceed ]  (§7, computed on demand)
        ▼
        │  POST /orders/{guid}/confirm-packing  (§8 — guarded: route must be completed)
        ▼
Order.status: packed
        │
        │  POST /orders/{guid}/mark-shipped  (§9 — guarded: order must be packed)
        ▼
Order.status: shipped  (terminal)

(Order.status can also move to "cancelled" from any state at any point, via the
 generic PATCH /orders/{guid} — no dedicated endpoint, no transition guard.)
```

---

## 11. Field-to-Data Mapping (for implementation reference)

| UI Element | Backend Source |
|---|---|
| Orders list `STATUS` | `app_nwms_order.status` (`pending`/`picking`/`packed`/`shipped`/`cancelled`) |
| Orders list `WAREHOUSE` | `app_nwms_order.warehouse_guid` → `app_nwms_warehouse.name` (required at creation — scopes location resolution for route generation) |
| Orders list `ORDER #` | `app_nwms_order.order_number` — server-generated, tenant-scoped auto-increment starting at 10000, bare number (no prefix, unlike `grn_number`) |
| Orders list `ROUTE` | Most recent `app_nwms_picking_route.generation_method` for that order, or "not generated" |
| Create Order line items | `app_nwms_order_item` rows (`product_guid`, `quantity_requested`) |
| "Generate Picking Route" | `POST /orders/{guid}/generate-picking-route` — all resolution/sorting/creation logic lives in `OrderService`, not the client. Resolves each item's location from `app_nwms_inventory` (highest `quantity_on_hand` among located rows for that product, scoped to the order's warehouse), sorts by location, creates `app_nwms_picking_route` (`generation_method`) + `app_nwms_picking_step` rows, sets `Order.status="picking"` |
| Picking Route steps | `app_nwms_picking_step`, one per `OrderItem` in this phase, `step_sequence` assigned by the location sort above |
| Picking List `LOCATION` | `app_nwms_picking_step.location_guid` → `app_nwms_wh_layout_node_location.location_code` |
| "Mark Picked" | `POST /picking-steps/{guid}/mark-picked` — sets `picking_step.quantity_actually_picked` + `status="completed"`, updates `order_item.quantity_picked`, and flips `picking_route.status="completed"` if this was the last incomplete step |
| Picking List `STATUS` "⚠ Short" | Not a stored value — derived by comparing `quantity_actually_picked < quantity_to_pick` |
| Discrepancy Report | `GET /orders/{guid}/discrepancy-report` — computed on demand: `order_item.quantity_requested` vs `quantity_picked` per product, not a stored table |
| Packing List `QTY PACKED` | `order_item.quantity_picked` |
| "Confirm" (Packing List) | `POST /orders/{guid}/confirm-packing` — guarded: requires the order's `picking_route.status == "completed"`. Sets `order.status="packed"` |
| "Mark Shipped" | `POST /orders/{guid}/mark-shipped` — guarded: requires `order.status == "packed"`. Sets `order.status="shipped"`. No dedicated delivery/carrier data model exists yet (gap against FR-3.8.11) |
| "Cancelled" | Generic `PATCH /orders/{guid}` with `status="cancelled"` — this endpoint is intentionally left unguarded and can set *any* status value in the pattern, not just `cancelled`; the dedicated endpoints above are additional guarded paths, not a replacement for it |

**Deliberately absent in this non-agentic phase:** an enabled "Agentic" route-generation option (UI present, functionally locked pending agent ownership — see PRD §3.8 note). Unlike Inventory/GRN/Putaway, there are no `ai_confidence`/`ai_allocation_rationale` fields anywhere in this domain to hide — the schema itself doesn't reserve space for agent output here yet.

**Deliberately out of scope:** split-location picking (one `PickingStep` per `OrderItem`, single resolved location only), backorder/partial-shipment handling for short-picked items, and any delivery/carrier/tracking data model.
