# ASCII UX — Market Trend Analyst & Warehouse Optimization Outputs

**Route:** `/market-trends` (existing nav item, currently a `BlankPage` stub)
**Scope:** Agent 3 (Market Trend Analyst, PRD §3.6 / `agent_specifications.md` §5) and Agent 4
(Warehouse Optimization, PRD §3.7 / `agent_specifications.md` §6). Both backend cycles already
exist, are tested, and are DataHub-verified (`DATAHUB_BUILD_LOG.md` Log-5/Log-6/Log-8) — real
on-demand trigger endpoints already exist (`POST /agents/market-trend-analyst/run`,
`POST /agents/warehouse-optimization/run`, see §6). Nothing on the frontend calls either one yet.
**File:** `ant-wms/frontend/app/market-trends/page.tsx` (currently a placeholder — this doc specs
its real implementation)

**Why these two share one page, unlike the other two agents:** Data Engineer and Putaway Planner
each *accelerate an existing manual action* — a column-mapping dropdown, a location picker — so
their output lives inline inside the flow it pre-fills (`BUILD_LOG.md` Log-46/Log-47). Market Trend
Analyst and Warehouse Optimization don't pre-fill anything a human was already doing by hand; they
**generate reports** nobody could produce manually at this speed (a demand classification sweep, a
reslot recommendation sweep). A report needs a page, not a pre-filled field. And the two reports are
not independent — Warehouse Optimization's entire second half (its reslot scoring, its staleness
check) only exists *because* Market Trend Analyst wrote a tag it can read. Putting them on one page
with two tabs is what makes that dependency visible as a UI fact instead of something only the docs
know about.

---

## 0. Legend

```
✦  agent-generated (hover for rationale)     ▲  trending-up tag        (blue)
⚠  warning / declined / stale                ▼  declining-demand tag   (red)
🔍  search input                              ●  stable-demand tag      (green)
▾  dropdown                                   ◐  reslot-candidate tag  (amber)
⋯  row overflow menu                          ✓  reslot-resolved (transient)
○  no signal yet / not analyzed               ⓘ  hover for detail
↗  opens DataHub in a new tab (real catalog, not a re-rendering of it)
```

Tag colors match the ones already chosen at DataHub bootstrap time (`DATAHUB_BUILD_LOG.md` Log-2)
— the same blue/red/green/amber a judge sees if they open DataHub's own tag browser mid-demo lines
up exactly with what this page shows, on purpose.

---

## 1. Page Frame (within existing AppShell sidebar)

```
┌────────────┬────────────────────────────────────────────────────────────────────────┐
│  ANT WMS   │  Market Trends                                                          │
│ Operations ├────────────────────────────────────────────────────────────────────────┤
├────────────┤  ┌──────────────────┐ ┌──────────────────┐                             │
│ Dashboard  │  │ Demand Report   ●│ │ Reslot Tasks      │                             │
│ Floor      │  └──────────────────┘ └──────────────────┘                             │
│ Goods      │ ───────────────────────────────────────────────────────────────────── │
│ Fulfillment│                                                                          │
│ Trends   ● │        (§2 audit trail bar, then tab content — see §3 & §4)             │
│            │                                                                          │
│ [Collapse] │                                                                          │
│ [Logout]   │                                                                          │
└────────────┴────────────────────────────────────────────────────────────────────────┘
```

The rest of this doc zooms into the content pane only (right side, below the tab bar).

---

## 2. Audit trail access (shared across both tabs)

Superseded design: an earlier pass of this doc put a static "pipeline strip" banner here — four
agent names and three arrows, asserting a connection. Replaced per PRD §3.14 Phase 1 with something
that *proves* the connection instead of describing it: a one-line SKU picker plus a
**`View Audit Trail`** button that deep-links straight into DataHub's own entity page for that SKU —
real tags, real rationale documents from every agent that touched it, real lineage graph, rendered
by DataHub itself, not a re-creation of it inside Ant WMS.

Unlike the Data Engineer Agent's raw-upload lineage link (§3.3's console-only
`openLastDataHubEntity()` — an engineering/judging artifact, not something a warehouse manager asks
for), a **per-SKU** audit trail is manager-relevant on its own terms: "why was this SKU flagged or
moved" is a real question a manager has, not just a judge. That's why this one is a visible,
in-app button, not a hidden console helper.

**Default state** — focused on the SKU with the highest trailing sales velocity, so the button is
never dead on a fresh install or an unscripted demo:

```
┌────────────────────────────────────────────────────────────────────────────────────┐
│  Audit Trail:  SKU-1002 — Steel Water Btl  (top seller)      🔍 change SKU          │
│                                                    [ View Audit Trail in DataHub ↗ ] │
└────────────────────────────────────────────────────────────────────────────────────┘
```

**Searching a different SKU** (`🔍 change SKU` opens an inline search, no modal — this is one input
and one button, not a page in its own right):

```
┌────────────────────────────────────────────────────────────────────────────────────┐
│  Audit Trail:  🔍 [ bamboo                                 ▾]                       │
│                Bamboo Cutlery (SKU-1004)              [ View Audit Trail in DataHub ↗ ]│
└────────────────────────────────────────────────────────────────────────────────────┘
```

- `[ View Audit Trail in DataHub ↗ ]` opens `getSkuEntityUrl(sku)` (§6) in a new tab — the SKU's
  real `sku_dataset_urn(tenant, sku)` entity page. Same SKU works from either tab: the entity page
  already carries both agents' output side by side (Market Trend Analyst's classification tag +
  rationale document, Warehouse Optimization's `reslot-candidate` tag + rationale + Decision
  Provenance lineage), so there's no need for a tab-specific version of this button.
- This bar stays put across a tab switch (same shared position the old strip held) — changing tabs
  doesn't lose the SKU you were just looking at.
- What this bar is deliberately **not**: a rendering of tags/documents/lineage inside Ant WMS. That
  was the original scope (see the "Design history" note in PRD §3.14) — deferred to a Phase 2 that
  may never be needed once the real thing is one click away.

---

## 3. Tab: Demand Report (Market Trend Analyst)

### 3.1 Never-run state

```
┌────────────────────────────────────────────────────────────────────────────────────┐
│  Demand Report                                        Last analyzed: never          │
│                                                          [ ✦ Run Analysis ]          │
├────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                       │
│                       ┌──────────────────────────────────────┐                     │
│                       │              📈                       │                     │
│                       │   No demand classifications yet       │                     │
│                       │  Run the Market Trend Analyst to       │                     │
│                       │  classify every SKU's demand trend.    │                     │
│                       │                                          │                     │
│                       │           [ ✦ Run Analysis ]            │                     │
│                       └──────────────────────────────────────┘                     │
│                                                                                       │
└────────────────────────────────────────────────────────────────────────────────────┘
```

### 3.2 Running

`[ Run Analysis ]` calls `POST /agents/market-trend-analyst/run`. While in flight, reuse
`AgentActivityIndicator` exactly as-is (`components/agents/AgentActivityIndicator.tsx`, no changes
— same rule as Log-46/Log-47: consume, don't modify):

```
┌────────────────────────────────────────────────────────────────────────────────────┐
│  Demand Report                                        Last analyzed: 2 days ago      │
│                                                          [ Run Analysis... ]         │
├────────────────────────────────────────────────────────────────────────────────────┤
│  ✦  Market Trend Analyst                                                            │
│     Checking data freshness, then scoring sales velocity…                           │
├────────────────────────────────────────────────────────────────────────────────────┤
│              (existing table stays visible underneath, unchanged, while this runs)  │
└────────────────────────────────────────────────────────────────────────────────────┘
```

This is a longer, two-stage action (trust gate, then two LLM calls per Log-5) — worth a slightly
longer `useMinDuration` floor than the upload wizards' ~1.2s, since a sub-second flash here would
undersell a call that's doing real work.

### 3.3 Trust gate declined — the money-shot state

This is the literal, falsifiable version of "this agent checks its sources before acting," straight
from `MarketTrendCycleResponse.trust_gate` (`status: "declined"`, `trust_gate.failing_assertions`,
`trust_gate.datasets_checked`). Reachable live any time — Log-2's bootstrap freshness assertion on
`app_nwms_order` is deliberately left failing for exactly this demo.

```
┌────────────────────────────────────────────────────────────────────────────────────┐
│  Demand Report                                        Last analyzed: 2 days ago      │
│                                                          [ ✦ Run Analysis ]          │
├────────────────────────────────────────────────────────────────────────────────────┤
│  ⚠  Analysis declined this cycle                                                    │
│                                                                                       │
│  Market Trend Analyst checked app_nwms_order in DataHub before analyzing — a         │
│  freshness assertion is currently FAILING:                                           │
│                                                                                       │
│      "Orders have not been refreshed within the expected window"                     │
│                                                                                       │
│  A stale answer beats a missing one — classifications below are unchanged from the   │
│  last trusted run. 0 of 42 eligible SKUs reclassified this cycle.                    │
└────────────────────────────────────────────────────────────────────────────────────┘
```

The declined banner sits where the "cycle complete" panel (§3.4) would otherwise render — never
both at once, and this state never touches the table underneath, which is exactly the point:
whatever is in Postgres/DataHub from the last trusted run stays visible and unedited.

### 3.4 Cycle-complete summary (trusted run)

A dismissible panel, not a modal — the human is meant to keep working with the table right below it
open at the same time.

```
┌────────────────────────────────────────────────────────────────────────────────────┐
│  ✦ Market Trend Analyst — cycle complete                                       ✕   │
├────────────────────────────────────────────────────────────────────────────────────┤
│  42 SKUs eligible → 8 reclassified, 34 unchanged                                     │
│                                                                                       │
│  SKU-1002   ● stable-demand   →  ▲ trending-up      "Sales velocity up 64% over..." │
│  SKU-1044   ● stable-demand   →  ▼ declining-demand  "Trailing 30-day picks down..." │
│  ⋯ 6 more (see table below, sorted to the top)                                       │
│                                                                                       │
│  Written to DataHub: 8 tags replaced · 8 rationale docs · 8 lineage edges             │
└────────────────────────────────────────────────────────────────────────────────────┘
```

Source: `MarketTrendCycleResponse.changes[]` (`sku`, `previous_classification`,
`new_classification`, `rationale`, `datahub_tag`, `datahub_doc`). The "Written to DataHub" line is
a plain count, not a link — same "manager doesn't need a lineage button, but the fact that a write
happened is worth stating in one line" reasoning already applied to the upload wizards.

### 3.5 Populated table (persistent view — backed by `GET /products`, not the ephemeral run response)

```
┌────────────────────────────────────────────────────────────────────────────────────┐
│  Filter: [ All classifications ▾ ]        🔍 Search SKU or name...                  │
├────────────────────────────────────────────────────────────────────────────────────┤
│  SKU ▴▾      NAME              CLASSIFICATION          LAST ANALYZED      RATIONALE │
├────────────────────────────────────────────────────────────────────────────────────┤
│  SKU-1002    Steel Water Btl   ▲ trending-up      ✦    2 hours ago            ⓘ    │
│  SKU-1003    Yoga Mat Pro      ● stable-demand         2 hours ago            ⓘ    │
│  SKU-1004    Bamboo Cutlery    ▼ declining-demand ✦    2 hours ago            ⓘ    │
│  SKU-1050    Blue Cotton Tee   ○ not yet analyzed      —                       —    │
│                                                                                       │
│  Showing 1–4 of 42                                        [ ‹ Prev ]  [ Next › ]   │
└────────────────────────────────────────────────────────────────────────────────────┘
```

- `✦` marks a row reclassified in the most recent cycle (transient — clears once a later cycle
  reclassifies it again, or on next page load once it's no longer "recent").
- `ⓘ` reuses `AiRationaleHint` exactly as shipped — hover to read `demand_rationale`
  (`app_nwms_product.demand_rationale`), same tooltip primitive, same one-line convention as the
  upload wizards.
- A row with `○ not yet analyzed` (a brand-new product `last_analysis_date IS NULL`) gets no
  `NeedsReviewBadge` — that component means "the agent answered, but isn't sure," which is a
  different state from "the agent hasn't looked at this yet." Don't reuse it here for something it
  doesn't mean.
- The `[ All classifications ▾ ]` dropdown calls `GET /products?classification=...` directly — the
  filter exists now (`BUILD_LOG.md` Log-48, see §6), no client-side filtering needed.

---

## 4. Tab: Reslot Tasks (Warehouse Optimization)

### 4.1 Never-run state

```
┌────────────────────────────────────────────────────────────────────────────────────┐
│  Reslot Tasks                                                                        │
│                                                       [ ✦ Run Optimization ]         │
├────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                       │
│                       ┌──────────────────────────────────────┐                     │
│                       │              🔀                       │                     │
│                       │      No reslot tasks yet                │                     │
│                       │  Run Warehouse Optimization to find      │                     │
│                       │  demand-tagged stock in the wrong zone.  │                     │
│                       │                                          │                     │
│                       │        [ ✦ Run Optimization ]           │                     │
│                       └──────────────────────────────────────┘                     │
│                                                                                       │
└────────────────────────────────────────────────────────────────────────────────────┘
```

If Demand Report has never run (no product carries a demand tag yet), swap the body copy to say so
explicitly — "Nothing to optimize yet: no SKU has been demand-classified. Run Demand Report first."
— rather than a generic empty state indistinguishable from "ran it, found nothing."

### 4.2 Running

Same pattern as §3.2, `agentName="Warehouse Optimization Agent"`:

```
┌────────────────────────────────────────────────────────────────────────────────────┐
│  ✦  Warehouse Optimization Agent                                                    │
│     Checking tag freshness, then scoring mis-slotted stock…                         │
└────────────────────────────────────────────────────────────────────────────────────┘
```

### 4.3 Cycle-complete summary — the other money-shot state

This is where the staleness check (`agent_specifications.md` §6 step 2, PRD FR-3.7.2) becomes
something a judge can literally read instead of having to take on faith. Source:
`WarehouseOptimizationCycleResponse` (`eligible_count`, `stale_skipped_count`,
`already_tagged_count`, `well_placed_count`, `tasks_created`, `tasks[]`).

```
┌────────────────────────────────────────────────────────────────────────────────────┐
│  ✦ Warehouse Optimization — cycle complete                                     ✕   │
├────────────────────────────────────────────────────────────────────────────────────┤
│  15 demand-tagged SKUs eligible                                                      │
│    → 3 new shuffle tasks created                                                     │
│    → 2 skipped — already have an open reslot-candidate task                          │
│    → 1 skipped — source data went stale AFTER classification            ⚠  ⓘ        │
│    → 9 well-slotted already, no action needed                                        │
│                                                                                       │
│  SKU-1002   Rack B-02 → Rack A-01     high    ✦ view rationale                       │
│  SKU-1077   Rack C-05 → Rack A-03     medium  ✦ view rationale                       │
│  SKU-1091   Rack B-08 → Rack A-06     medium  ✦ view rationale                       │
└────────────────────────────────────────────────────────────────────────────────────┘
```

The `⚠  ⓘ` on the staleness line is the one spot on this page worth a real tooltip, not just a
count: hovering it says *which* SKU was skipped and why, in the same one-line-rationale style as
everywhere else — e.g. "SKU-1090 skipped: `app_nwms_order` failed a freshness assertion after this
SKU's `trending-up` tag was written." Backed directly by `WarehouseOptimizationCycleResponse
.stale_skipped[]` (`BUILD_LOG.md` Log-48, see §6) — real per-SKU reason and both timestamps, no
further backend work needed.

### 4.4 Populated table (persistent view — backed by `GET /shuffle-tasks`)

```
┌────────────────────────────────────────────────────────────────────────────────────┐
│  Filter: [ Status ▾ ]   [ Priority ▾ ]                                              │
├────────────────────────────────────────────────────────────────────────────────────┤
│  SKU          FROM → TO                    QTY   PRIORITY   STATUS             ⋯   │
├────────────────────────────────────────────────────────────────────────────────────┤
│  SKU-1002 ✦   B-02-01-03 → A-01-02-01       40   ●High      ◐ reslot-candidate  ⋯   │
│  SKU-1077 ✦   C-05-01-01 → A-03-01-02       12   ●Medium    ◐ reslot-candidate  ⋯   │
│  SKU-1200     A-04-02-01 → A-02-01-01        8   ○Low       ✓ completed         ⋯   │
│                                                                                       │
│  Showing 1–3 of 3                                                                   │
└────────────────────────────────────────────────────────────────────────────────────┘
```

- `✦` on the SKU (same convention as §3.5) marks a task created in the most recent cycle.
- Hovering the SKU or the row reveals the task's `reason` — this is *already* the agent's full
  narrated rationale (`ShuffleTask.reason`, set once by `generate_rationale()` in
  `run_cycle.py:227`, per-path-cost + demand bias + consolidation folded into prose, same
  "narration only, scoring is deterministic" split as Putaway Planner) — no DataHub read needed at
  render time, `GET /shuffle-tasks` already returns it. Reuse `AiRationaleHint` as-is.
- `⋯` → **Mark Complete**, calling the existing `POST /shuffle-tasks/{guid}/complete`. On success,
  the row's status badge briefly shows `✓ reslot-resolved` (grey, matching the bootstrap tag color)
  before the next page load reflects the tag having cleared — same transient-state framing the spec
  gives this tag (`agent_specifications.md` §6 step 7).
- Backed by `GET /shuffle-tasks/board`, not the plain list endpoint — it already joins in
  `product_sku`/`product_name`/`from_location_code`/`to_location_code` plus status-facet counts
  (`BUILD_LOG.md` Log-48, see §6), the same fix `PutawayTaskBoardItem` established for Putaway
  (Log-38).

---

## 5. The shared-brain moment, concretely

This is the one screen worth pointing a judge at directly, and the reason both agents live on one
page instead of two. It's the same SKU, same data, shown from both tabs — not a diagram claiming a
connection exists, but the connection itself, readable in under thirty seconds with no narration.

```
Tab: Demand Report                          Tab: Reslot Tasks
┌─────────────────────────────┐             ┌─────────────────────────────┐
│ SKU-1002  ▲ trending-up  ✦  │             │ SKU-1002 ✦  B-02 → A-01     │
│ ⓘ "Sales velocity up 64%    │   DataHub    │ ⓘ "SKU-1002 is tagged        │
│    over trailing 30 days,   │  ──tag──▶    │    trending-up with rising   │
│    consistent with a rising │             │    velocity; its current      │
│    search-trend signal for  │             │    location scores worse       │
│    this category."          │             │    than Rack A-01 under        │
│                              │             │    fresh scoring — moving it  │
│                              │             │    closer to shipping."       │
└─────────────────────────────┘             └─────────────────────────────┘
      written by                                    read by
 Market Trend Analyst                        Warehouse Optimization Agent
```

Nothing here is a special widget — it's just the two tabs' existing rows for the same SKU, side by
side. The rationale text on the right independently mentions the tag the left tab wrote, because
the agent that produced it actually read that tag from DataHub to decide — the tooltip isn't staged,
it's what `generate_rationale()` actually narrates once fed a `trending-up` bias. If this doc ships
as a real page, that's worth a one-line callout in the empty state or an onboarding tip the first
time a user opens Reslot Tasks with existing demand tags present: *"Tip: switch to Demand Report to
see why this SKU was flagged."*

§2's `View Audit Trail` button is this same argument taken one step further: instead of asking a
judge to trust that both tabs' rows above are reading from the same underlying DataHub entity, point
SKU-1002's audit trail bar at DataHub directly and let them see the `trending-up` tag, both agents'
rationale documents, and the lineage edge between them on the real catalog page — this screen is the
rehearsal, the button is the proof.

---

## 6. Data, endpoints, and gaps this design surfaces

**Endpoints already implemented, unused by any frontend today:**
- `POST /agents/market-trend-analyst/run` → `MarketTrendCycleResponse` (§3.2–3.4)
- `POST /agents/warehouse-optimization/run` → `WarehouseOptimizationCycleResponse` (§4.2–4.3),
  including `stale_skipped` per-SKU detail (§4.3) — see Resolved below
- `GET /products` (existing) — backs §3.5, already returns `demand_classification` /
  `demand_rationale` / `last_analysis_date`, and now a `classification` query filter — see Resolved
- `GET /shuffle-tasks/board` (existing) — backs §4.4 with joined display fields — see Resolved
- `POST /shuffle-tasks/{guid}/complete` (existing) — backs §4.4's row action

**Resolved since this doc's first draft (`BUILD_LOG.md` Log-48) — no longer open gaps:**
1. ~~`GET /products` has no `demand_classification` filter~~ — added as `classification`, composes
   with `category`/`search`. §3.5's dropdown can call it directly.
2. ~~`GET /shuffle-tasks` returns bare GUIDs~~ — `ShuffleTaskBoardItem` + `GET /shuffle-tasks/board`
   now exist, mirroring `PutawayTaskBoardItem`/`getBoard()` (`BUILD_LOG.md` Log-38) exactly, plus a
   real improvement over that precedent: its status counts are true facets, unaffected by the
   `status` filter narrowing the page. §4.4 should call the board endpoint, not the plain list.
3. ~~`stale_skipped_count` has no per-SKU detail~~ — `WarehouseOptimizationCycleResponse.stale_skipped`
   now carries `{sku, reason, lineage_timestamp_ms, assertion_failure_after_ms}` per skipped SKU,
   verified live against real GMS timestamps, not just mocked. §4.3's tooltip can render this
   directly.

**New gaps this revision (§2's audit-trail button, PRD §3.14 Phase 1) introduces, not solved here:**
4. `GET /products/top-selling` (or an equivalent query param) doesn't exist yet — §2's default
   focus SKU needs it, using the same `SUM(quantity_picked)` / `status = "shipped"` velocity query
   Market Trend Analyst's own trust-gated analysis already runs (PRD FR-3.6.3) — this is a read of
   the same signal, not a new one.
5. `lib/datahub.ts` has `getDataHubEntityUrl(urn)` (Log-46/Log-47) but no SKU-specific helper —
   needs a `getSkuEntityUrl(sku)` built on the same `sku_dataset_urn(tenant, sku)` naming the
   backend already uses (`app/agents/datahub_client.py`), computed client-side, no new backend
   endpoint required for the URL itself (only for gap 4's default SKU).

**Components:** no new components beyond the four from Log-46/Log-47 are strictly required inside
the two tabs — `AgentActivityIndicator`, `AiFilledField` (unused on this page; nothing here is a
form field being pre-filled — noted for completeness, not every agent surface needs every
primitive), `NeedsReviewBadge` (unused here too, for the same reason §3.5 gives — neither agent
emits a per-item confidence score to second-guess), and `AiRationaleHint` (used throughout). Two
**new** UI shapes this page introduces: the dismissible "cycle complete" summary panel (§3.4/§4.3),
and §2's audit-trail bar (SKU picker + external-link button) — neither existed in any form before
this page, since the upload wizards and the assign-location modal pre-fill a form instead of
producing a standalone report or linking out to DataHub directly.
