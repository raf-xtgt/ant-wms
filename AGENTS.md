# AGENTS.md — Ant WMS Project Context for Coding Agents

## Project Identity

**Ant WMS** is a multi-tenant, AI-powered Warehouse Management System for the *Build with DataHub: The Agent Hackathon*. It targets micro-warehouses, 3PL startups, and boutique e-commerce brands. The system combines traditional WMS operations with four AI agents (Data Engineer, Putaway Planner, Market Trend Analyst, Warehouse Optimization) that communicate through DataHub as a shared metadata brain.

## Architecture Overview

```
Frontend (Next.js 15 / React 19 / AuthProvider)
        │ REST API
Backend (FastAPI / Python 3.11+)
        │                    │              │
PostgreSQL (Supabase)    Supabase Storage   DataHub (GMS API)
 operational data         file uploads       metadata catalog
```

## The Two-Store Rule (Never Violate)

| Store | Holds |
|-------|-------|
| **PostgreSQL** | Operational rows — inventory quantities, orders, bin locations, shuffle tasks, putaway tasks |
| **DataHub** | Metadata *about* that data — schema, lineage, tags, glossary, agent findings |

Agent-to-agent handoffs go through DataHub, never directly through Postgres. Every agent must both read from and write to DataHub.

## Tech Stack

### Backend
- **Framework:** FastAPI with async lifespan
- **ORM:** SQLAlchemy 2.0+ with `Mapped[]` types and asyncpg driver
- **Validation:** Pydantic v2, pydantic-settings for config
- **Auth:** JWT via python-jose, OAuth2 password bearer, passlib/bcrypt
- **File parsing:** openpyxl (xlsx), csv (stdlib)
- **File storage:** Supabase Storage via httpx (StorageService)
- **Migrations:** Alembic (async-aware)
- **Testing:** pytest, pytest-asyncio, httpx, aiosqlite (in-memory)
- **Python version:** 3.11+

### Frontend
- **Framework:** Next.js 15 (App Router)
- **UI:** React 19, Radix UI primitives, shadcn/ui patterns
- **Styling:** Tailwind CSS 4, class-variance-authority, clsx, tailwind-merge, tw-animate-css
- **Auth:** AuthProvider context with localStorage JWT + route guards
- **Icons:** Lucide React
- **Fonts:** Geist Sans / Geist Mono
- **Package manager:** npm (lock file present), pnpm also configured

### Database
- **Provider:** Supabase (hosted PostgreSQL)
- **Connection modes:** Direct (port 5432, DDL/migrations) + Transaction Pooler (port 6543, API traffic)
- **Driver quirk:** `statement_cache_size=0` required (PgBouncer transaction mode)
- **Multi-tenancy:** Shared-schema, `tenant_guid` FK on every business table
- **RLS:** Enabled; bypassed by `SUPABASE_SERVICE_ROLE_KEY` for agent operations

### Metadata Platform
- **DataHub** via GMS REST/GraphQL API
- **Config:** `DATAHUB_GMS_URL` + `DATAHUB_PAT` in backend `.env`

## Project Layout

```
datahub-agent/
├── schema.sql                          # Canonical PostgreSQL DDL (source of truth)
├── AGENTS.md                           # This file
├── documentation/                      # Architecture specs, setup guides
│   ├── agent_specifications.md         # Full agent behavior specs
│   ├── wms-features.md                 # WMS feature list
│   ├── database-design.md             # Schema design rationale
│   ├── supabase_setup.md              # Supabase credential setup
│   ├── dev.md                         # Quick-start commands
│   ├── PRD.md                         # Product requirements
│   └── BUILD_LOG.md                   # Build progress log
├── .kiro/steering/                    # Kiro steering docs
├── ant-wms/
│   ├── frontend/                      # Next.js 15 app
│   │   ├── app/                       # App Router pages
│   │   │   ├── layout.tsx             # Root layout (AuthProvider, AppShell, TooltipProvider)
│   │   │   ├── page.tsx               # Landing page (unauthenticated, "Get Started")
│   │   │   ├── dashboard/page.tsx     # Landing page — inventory health, order funnel, agent activity, inventory value (implemented)
│   │   │   ├── floor-layout/page.tsx  # Warehouse explorer + grid editor (implemented)
│   │   │   ├── goods-allocation/page.tsx # Inventory + Purchase Order + GRN + Putaway tabs (implemented)
│   │   │   ├── fulfillment/page.tsx   # Order list + picking + packing + shipping (implemented)
│   │   │   ├── market-trends/page.tsx # Demand Report + Reslot Tasks tabs (implemented)
│   │   │   └── audit-trail/page.tsx   # Per-SKU end-to-end journey diagram (implemented)
│   │   ├── components/
│   │   │   ├── ui/                    # shadcn/ui primitives (dialog, sheet, textarea, loading-state, etc.)
│   │   │   ├── providers/             # auth-provider.tsx (token + route guards), lookup-provider.tsx (preloaded warehouse/floor/location cache)
│   │   │   ├── goods-allocation/      # Inventory + Purchase Order + GRN + Putaway sub-components
│   │   │   │   ├── GoodsAllocationTabs.tsx
│   │   │   │   ├── inventory/         # ProductTable, UploadWizard, ProductForm
│   │   │   │   ├── purchase-order/    # PurchaseOrderTab, NewPurchaseOrderDrawer, PurchaseOrderDetailSheet
│   │   │   │   ├── grn/              # GrnTable, GrnUploadWizard, GrnDetailSheet, Finalize
│   │   │   │   └── putaway/           # PutawayTable, PutawayBulkActionBar, AssignLocation, ConfirmPlacement
│   │   │   ├── fulfillment/           # OrdersList, OrdersTable, OrderDetailSheet (merged picking + packing + shipping), FinalizeShippedDialog
│   │   │   ├── market-trends/         # DemandReportTab, ReslotTasksTab
│   │   │   ├── dashboard/             # DashboardView
│   │   │   ├── audit-trail/           # AuditTrailView, JourneyDiagram
│   │   │   ├── app-shell.tsx          # Sidebar layout with NAV_ITEMS + logout
│   │   │   ├── blank-page.tsx         # Reusable placeholder component
│   │   │   ├── WarehouseLayoutEditor.tsx  # Interactive floor editor
│   │   │   ├── WarehouseList.tsx      # Warehouse/floor explorer sidebar
│   │   │   └── WarehouseForm.tsx      # Create/edit warehouse form
│   │   └── lib/
│   │       ├── utils.ts               # cn() + apiFetch() + apiFetchForm()
│   │       └── api/
│   │           ├── constants.ts       # API_BASE_URL, API_MDA_PREFIX
│   │           ├── model/             # TypeScript interfaces per table
│   │           └── service/           # API call methods per table
│   └── backend/
│       ├── app/
│       │   ├── config.py              # pydantic-settings (reads .env)
│       │   ├── database.py            # Async SQLAlchemy engine + session
│       │   ├── dependencies.py        # DbDep, ActiveUserDep, TenantDep, RoleDep
│       │   ├── main.py                # App factory, router registration
│       │   ├── agents/                # AI agent implementations
│       │   │   ├── datahub_client.py  # Shared DataHub identity, URNs, client
│       │   │   ├── data_engineer/     # Agent 1 (propose_mapping)
│       │   │   ├── putaway_planner/   # Agent 2 (suggest_location)
│       │   │   ├── market_trend_analyst/ # Agent 3 (run_cycle)
│       │   │   └── warehouse_optimization/ # Agent 4 (run_cycle)
│       │   ├── scripts/               # bootstrap_datahub.py, verify_*_agent.py
│       │   ├── models/                # SQLAlchemy ORM models
│       │   ├── schemas/               # Pydantic request/response schemas
│       │   ├── services/              # Business logic + storage_service.py + file_row_streaming.py + datahub_*_publisher.py + market_trend_analyst_service.py
│       │   └── routers/               # API endpoint handlers (includes app_nwms_agents_router.py)
│       ├── migrations/                # Alembic migration scripts (10 revisions)
│       ├── tests/                     # pytest test suite (includes fake_datahub.py)
│       ├── requirements.txt
│       └── .env                       # Environment variables (not committed)
```

## Backend Conventions

### Layered Architecture (strict)

```
routers/ → services/ → models/
   ↑            ↑          ↑
schemas/    database.py   Base
```

- **Routers:** HTTP concerns only. Instantiate services, map domain exceptions to HTTPException.
- **Services:** Business logic. Receive `AsyncSession` via constructor. Own transactions (commit/rollback). Return ORM instances. Raise domain exceptions (e.g., `DuplicateWarehouseError`), never HTTPException.
- **Models:** SQLAlchemy ORM entities. Use `Mapped[]` type annotations (2.0 style).
- **Schemas:** Pydantic v2. Hierarchy: `Base → Create/Update → Response`. Response schemas always have `model_config = {"from_attributes": True}`.

### File Naming

All domain files follow the pattern:
- `app_nwms_<table>_model.py`
- `app_nwms_<table>_schema.py`
- `app_nwms_<table>_service.py`
- `app_nwms_<table>_router.py`

### URL Structure

All domain endpoints (Domains 2-6) mount under `url_prefix = "/api/nwms"` (defined in `main.py`). Each router declares its own resource prefix (e.g., `prefix="/warehouses"`). Result: `GET /api/nwms/warehouses`.

Legacy auth routes (`/auth/*`, `/tenants/*`) do NOT use the `/api/nwms` prefix.

### Standard CRUD Pattern (5 endpoints per resource)

| Method | Path | Status | Description |
|--------|------|--------|-------------|
| POST | `/<resources>` | 201 | Create |
| GET | `/<resources>` | 200 | List (paginated: `skip`, `limit`) |
| GET | `/<resources>/{guid}` | 200 | Get by GUID |
| PATCH | `/<resources>/{guid}` | 200 | Partial update |
| DELETE | `/<resources>/{guid}` | 204 | Delete |

### Authentication

- JWT with OAuth2 password bearer (`/auth/token`)
- Login requires `X-Tenant-Guid` header (tenant context embedded in JWT)
- Dependency chain: `get_current_user → get_current_active_user → get_tenant_context`
- Aliases: `DbDep`, `ActiveUserDep`, `TenantDep`, `RoleDep`
- Frictionless setup: `POST /auth/setup-test-tenant` (no auth required, creates everything)

### Adding a New Backend Resource

1. Model in `app/models/app_nwms_<table>_model.py`
2. Schemas in `app/schemas/app_nwms_<table>_schema.py` (Base, Create, Update, Response)
3. Service in `app/services/app_nwms_<table>_service.py`
4. Router in `app/routers/app_nwms_<table>_router.py` with `prefix="/<resource-plural>"`
5. Import model in `app/models/__init__.py`
6. Register router in `app/main.py`
7. Generate Alembic migration
8. Apply migration

### Non-CRUD Action Endpoints

Some resources extend CRUD with action endpoints:
- `POST /grns/{guid}/finalize` — moves DRAFT→FINAL, generates inventory + putaway tasks
- `POST /putaway-tasks/{guid}/confirm-placement` — transitions task to 'stored', updates linked inventory location
- `POST /orders/{guid}/generate-picking-route` — creates a RASB-sorted walk of the warehouse floor, moves order to 'picking'
- `GET /orders/{guid}/discrepancy-report` — requested vs picked per line
- `POST /orders/{guid}/confirm-packing` — moves to 'packed' (requires completed route)
- `POST /orders/{guid}/mark-shipped` — moves to 'shipped' (requires packed)
- `POST /data-import-jobs/upload` — multipart file upload, returns column preview
- `POST /data-import-jobs/{guid}/validate` — validates mapping, returns findings
- `POST /data-import-jobs/{guid}/commit` — writes products + inventory + putaway tasks
- `POST /grn-import-jobs/upload` — multipart GRN file upload, returns column preview
- `POST /grn-import-jobs/{guid}/validate` — validates mapping, reports unknown SKUs separately
- `POST /grn-import-jobs/{guid}/commit` — creates finalized GRN + items + putaway tasks (handles unknown SKU create/skip)
- `POST /agents/market-trend-analyst/run` — runs one Market Trend Analyst cycle: trust-checks source freshness, queries velocity, classifies SKUs via LLM, persists tags + rationale to DataHub + Postgres
- `POST /agents/warehouse-optimization/run` — runs one Warehouse Optimization cycle: reads demand tags + lineage/staleness, writes reslot-candidate tags + shuffle tasks + a terminal decision DataJob
- `GET /dashboard/summary` — aggregates inventory health, order funnel, agent activity snapshot, and inventory value for the landing page (Postgres-only, no new table)
- `GET /audit-trail/{sku}` — per-SKU end-to-end event history across all four agents, for the in-app journey diagram (Postgres-only, statically labels which agent was responsible for each event)

### StorageService (`app/services/storage_service.py`)

Non-table service for Supabase Storage file operations (upload/download/delete). Uses service role key, paths namespaced by tenant: `{tenant_guid}/{job_guid}/{filename}`.

### file_row_streaming.py (`app/services/file_row_streaming.py`)

Shared low-level csv/xlsx row streaming used by both DataImportJobService and GrnImportJobService. Provides: `open_rows()`, `iter_rows()`, `is_blank()`, `has_supported_suffix()`, `content_type_for()`. Raises `UnsupportedFileTypeError`, `EmptyFileError`.

## Frontend Conventions

### App Router Patterns
- Pages are Server Components by default; add `"use client"` only when needed
- Keep page files thin — delegate to components
- Placeholder pages use `<BlankPage title="..." description="..." />`
- Navigation defined in `NAV_ITEMS` array in `components/app-shell.tsx`
- Sidebar hidden on landing page (`/`), includes logout button

### Auth (Implemented)
- `AuthProvider` in `components/providers/auth-provider.tsx`
- Token stored in localStorage (`ant_wms_token`), validated on mount via `authService.getMe()`
- Route guards: unauthenticated → `/`, authenticated on `/` → `/dashboard`
- `useAuth()` hook: `{ token, user, isAuthenticated, isLoading, login, logout }`

### API Layer

```
lib/api/
├── constants.ts        # API_BASE_URL, API_MDA_PREFIX (/api/nwms)
├── model/              # TypeScript interfaces: *Create, *Update, *Response
└── service/            # Service objects with list/get/create/update/delete + custom methods
```

- `apiFetch()` — JSON API calls, auto-reads token from localStorage
- `apiFetchForm()` — Multipart file uploads (no Content-Type header, browser sets boundary)
- Both auto-include `ngrok-skip-browser-warning: true` header
- Throw `Error` with server `detail` on non-2xx; return `null` for 204

### Adding a New Frontend Service
1. Create model: `lib/api/model/app_nwms_<table>_model.ts`
2. Export from `lib/api/model/index.ts`
3. Create service: `lib/api/service/app_nwms_<table>_service.ts`
4. Export from `lib/api/service/index.ts`

### Styling
- Use `cn()` for conditional/merged Tailwind classes
- CSS variables from shadcn/ui: `bg-background`, `text-foreground`, `bg-sidebar`, etc.
- Icons: Lucide React, standard size `className="size-4"`

## Database Conventions

### Table Naming
All tables: `app_nwms_<entity>` (lowercase snake_case, singular nouns).

### Column Conventions
- Primary key: `guid UUID PRIMARY KEY DEFAULT gen_random_uuid()`
- Foreign keys: `<parent>_guid UUID REFERENCES app_nwms_<parent>(guid) ON DELETE CASCADE`
- Timestamps: `created_date`, `updated_date` with `TIMESTAMP DEFAULT CURRENT_TIMESTAMP`
- Status fields: `VARCHAR(50)` with string values like `'active'`, `'pending'`, `'uploaded'`
- Numeric columns: `BIGINT` for all integer types (promoted from INT)
- Money: `NUMERIC(12, 2)`

### Multi-Tenancy
- Every business table has `tenant_guid UUID NOT NULL REFERENCES app_nwms_tenant(guid)`
- Unique constraints are tenant-scoped: `UNIQUE(tenant_guid, sku)`, not just `UNIQUE(sku)`
- All queries must filter by `tenant_guid`

### Schema Change Policy (CRITICAL)
**Never modify existing `CREATE TABLE` statements in `schema.sql`.** Tables are deployed to Supabase. All changes:
1. Use `ALTER TABLE ... ADD COLUMN IF NOT EXISTS`
2. Use `CREATE INDEX IF NOT EXISTS` / `CREATE UNIQUE INDEX IF NOT EXISTS`
3. Go in Section 7 ("Schema Migrations") at the bottom of `schema.sql`
4. Must be idempotent (safe to re-run)

## Database Schema Summary (6 Domains)

### Domain 1: Identity & Tenants
- `app_nwms_user` — Users (guid, email, phone, hashed_password, status)
- `app_nwms_tenant` — Tenants (guid, code, name, domain_name)
- `app_nwms_user_tenant_link` — Membership with roles (owner/manager/picker/viewer)

### Domain 2: Warehouse Floor & Layout
- `app_nwms_warehouse` — Warehouses per tenant
- `app_nwms_wh_floor` — Floors with grid dimensions (grid_width, grid_height)
- `app_nwms_wh_layout_node` — Placed entities (category: storage/zone; type: rack/shelf/pallet/receiving/shipping; coordinates: x,y,w,h; RASB: row_code, aisle_code, shelves_count, bins_per_shelf; running_number)
- `app_nwms_wh_layout_node_location` — Generated storage locations (location_code: Row-Aisle-Shelf-Bin, qr_code_token, running_number, node_running_number)

### Domain 3: Products & Inventory
- `app_nwms_product` — SKUs with demand_classification (stable-demand/trending-up/declining-demand), demand_rationale, last_analysis_date
- `app_nwms_inventory_batch` — Batch tracking (batch_number, expiration_date, manufactured_date)
- `app_nwms_inventory` — On-hand stock by location + optional batch (quantity_on_hand >= 0, layout_node_location_guid nullable for unlocated stock)

### Domain 4: Goods Allocation (Inbound)
- `app_nwms_entity_hdr` — Trading partners (suppliers/buyers), typed by `entity_type`
- `app_nwms_purchase_order` — POs (po_number auto-generated, supplier_entity_guid, warehouse_guid, doc_status: DRAFT/FINAL)
- `app_nwms_purchase_order_item` — PO line items (quantity_ordered, quantity_received)
- `app_nwms_grn` — Goods Received Notes (grn_number auto-generated, warehouse_guid, po_guid nullable for off-PO receipts, doc_status: DRAFT/FINAL, status: uploaded/processing/completed/cancelled)
- `app_nwms_grn_item` — Line items with AI fields (target_location_guid, ai_confidence, ai_allocation_rationale)
- `app_nwms_grn_import_job` — GRN bulk upload wizard (upload/validate/commit, produces finalized GRN)
- `app_nwms_putaway_task` — Placement tasks (source: inventory_upload/grn_item, source_guid, inventory_guid, suggested_location_guid, confirmed_location_guid, ai_confidence, status: pending/allocated/stored/completed)

### Domain 5: Order Fulfillment (Outbound)
- `app_nwms_order` — Orders (order_number auto-generated, warehouse_guid, channel, status: pending/picking/packed/shipped/cancelled)
- `app_nwms_order_item` — Line items (quantity_requested, quantity_picked)
- `app_nwms_picking_route` — Generated routes (generation_method: deterministic/agentic, optimized_path_json JSONB)
- `app_nwms_picking_step` — Step-by-step picks (step_sequence, quantity_to_pick, quantity_actually_picked)

### Domain 6: Agent Activity
- `app_nwms_data_import_job` — Data Engineer uploads (storage_path, warehouse_guid, raw_dataset_urn, mapping_json, validation_findings, generated_script_path, process_urn)
- `app_nwms_grn_import_job` — GRN bulk uploads (warehouse_guid, grn_guid, storage_path, mapping_json, validation_findings)
- `app_nwms_shuffle_task` — Relocation tasks (from_location_guid, to_location_guid, quantity, reason, priority, assigned_user_guid)

## AI Agent Architecture

### Agent Chain
```
Data Engineer Agent (IMPLEMENTED) → writes canonical inventory + lineage + quality notes to DataHub
        ↓ (DataHub read)
Putaway Planner (IMPLEMENTED) → reads demand tags + schema, suggests bin placements
        ↓ (DataHub read)
Market Trend Analyst (IMPLEMENTED) → reads schema + freshness, writes demand tags to DataHub
        ↓ (DataHub read)
Warehouse Optimization Agent (IMPLEMENTED) → reads demand tags + lineage, writes reslot tags + tasks
        ↓ (DataHub read)
Floor-plan Heatmap (PLANNED) → reads tags, renders spatially
```

### Implemented Agents

| Agent | Entry Point | Trigger | Key Files |
|-------|-------------|---------|-----------|
| Data Engineer | `propose_mapping()` | `POST /data-import-jobs/{guid}/propose-mapping` | `app/agents/data_engineer/`, `app/services/datahub_import_publisher.py` |
| Putaway Planner | `suggest_location()` | `POST /putaway-tasks/{guid}/suggest-location` | `app/agents/putaway_planner/`, `app/services/datahub_putaway_publisher.py` |
| Market Trend Analyst | `run_cycle()` | `POST /agents/market-trend-analyst/run` | `app/agents/market_trend_analyst/`, `app/services/datahub_trend_publisher.py`, `app/services/market_trend_analyst_service.py` |
| Warehouse Optimization | `run_cycle()` | `POST /agents/warehouse-optimization/run` | `app/agents/warehouse_optimization/`, `app/services/datahub_optimization_publisher.py`, `app/services/warehouse_optimization_service.py` |

### Market Trend Analyst — Architecture Summary

The Market Trend Analyst is the most complex agent, using two LLM calls in one cycle:

1. **Discovery** — searches DataHub for order/sales datasets (not hardcoded)
2. **Trust gate** — checks freshness assertions; if any FAILING → declines the cycle, writes a decline document to DataHub
3. **Velocity query** — SQL: `SUM(quantity_picked)` on shipped orders, split into current (0–30d) and prior (31–60d) windows
4. **LLM #1 (search agent)** — ADK Agent with `google_search` tool; fetches category market-trend blurbs
5. **LLM #2 (classify agent)** — ADK Agent with `output_schema`; classifies each SKU as trending-up/declining-demand/stable-demand
6. **Persist** — writes demand tags + rationale docs to DataHub, updates `app_nwms_product` columns in Postgres

### DataHub Tag Taxonomy (Contract Between Agents)
| Tag | Writer | Reader | Meaning |
|-----|--------|--------|---------|
| `trending-up` | Market Trend Analyst | Putaway Planner, Warehouse Optimization | Demand rising |
| `declining-demand` | Market Trend Analyst | Putaway Planner, Warehouse Optimization | Demand falling |
| `stable-demand` | Market Trend Analyst | Putaway Planner, Warehouse Optimization | No significant change |
| `reslot-candidate` | Warehouse Optimization | Warehouse Optimization (self-read, dedup check before creating a duplicate task) | Shuffle task generated |
| `reslot-resolved` | Warehouse Optimization | — (write-only today; the ops UI shows completion via Postgres `shuffle_task.status`, not a DataHub read) | Task completed |
| `po-quantity-variance` | Procurement matching (deterministic, not an AI agent) | — (write-only today; the ops UI shows variance via Postgres, not a DataHub read) | Received qty differs from PO |
| `po-receiving-exception` | Procurement matching (deterministic, not an AI agent) | — (write-only today; the ops UI shows the exception via Postgres, not a DataHub read) | SKU not on linked PO |

### DataHub Bootstrap (must exist before agents run)
- Dataset entities: `wms.inventory`, `wms.orders`, `wms.floor_layout`, `wms.shuffle_tasks`
- Glossary terms: SKU, Reorder Point, Bin Location, Unit Cost, Pick Path Cost, Demand Classification, Inventory Aging
- Domains: Inventory, Demand Forecasting, Warehouse Ops, Procurement
- Ownership type: `AI Agent` (distinct from human owners)

## Running the Application

### Backend
```bash
cd ant-wms/backend
source .venv/bin/activate
uvicorn app.main:app --reload --port 8000
```

### Frontend
```bash
cd ant-wms/frontend
npm run dev
```

### Ports
| Service | Port |
|---------|------|
| FastAPI | 8000 |
| Next.js | 3000 |
| DataHub GMS | 8080 |

## Commit Format
```
<type>: <description>
Types: feat, fix, refactor, docs, test, chore, perf, ci
```

## Key Constraints
- Never read another agent's output directly from Postgres — always through DataHub
- Never modify existing CREATE TABLE blocks in schema.sql — use ALTER TABLE in Section 7
- All tenant-scoped queries must filter by tenant_guid
- Backend services own transactions, routers own HTTP concerns
- Frontend uses apiFetch() / apiFetchForm() for all API calls — never raw fetch()
- apiFetch auto-reads JWT from localStorage — no need to pass token explicitly
- Supabase pooler requires statement_cache_size=0 for asyncpg
- Inventory rows with layout_node_location_guid = NULL are "unlocated" (awaiting putaway)
- Putaway task confirm-placement updates both the task AND the linked inventory row atomically
- Agent LLMs never hold write tools — all DataHub writes are deterministic Python in publisher services
- Market Trend Analyst agent declines the cycle if the freshness assertion on its source dataset is FAILING (trust gate)
- That freshness assertion is **per tenant** (`urn:li:assertion:ant-wms-order-freshness-{tenant_guid}`), created lazily on first check and evaluated live: `check_trust_gate()` reads the tenant's newest `order_date` from Postgres, compares it to a 6h window, reports the verdict to DataHub, then reads it back. There is no scheduler and nothing is bootstrapped — a stale tenant fails because it really is stale. Assertions attach to the shared `app_nwms_order` dataset, so both readers (the trust gate and Warehouse Optimization's staleness check) filter out `ant-wms-order-freshness-*` URNs that aren't their own; without that filter one tenant's orders would decide another's.
