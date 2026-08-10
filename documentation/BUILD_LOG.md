## Log-1
```
Initial commit
Repository initialized with .gitignore, MIT LICENSE, and a placeholder README. This is the bare-bones project scaffold with no application code yet.
```

## Log-2
```
feat: add new dashboard, floor layout, fulfillment, goods allocation, market trends, and layout pages
Scaffolded the Next.js 15 frontend with App Router pages for all five core routes (dashboard, floor-layout, fulfillment, goods-allocation, market-trends). Added the WarehouseLayoutEditor component, app-shell with sidebar navigation, shadcn/ui primitives, Tailwind CSS config, and all supporting tooling (tsconfig, postcss, package.json).
```

## Log-3
```
warehouse ui scaffold
Duplicated the frontend source into a `frontend/` subdirectory to establish the mono-repo folder convention. Added package-lock.json and next-env.d.ts for the relocated project.
```

## Log-4
```
fixed repo structure
Removed the root-level app/, components/, and lib/ directories that were accidentally left behind after moving everything into `frontend/`. This cleans up the duplicate files created in the previous commit.
```

## Log-5
```
feat: enhance WarehouseLayoutEditor with new icons, types, and UI components
Major overhaul of the WarehouseLayoutEditor — expanded entity types, added accordion and scroll-area UI primitives, and reworked the component to ~1300 lines with a richer asset palette and improved layout interactions.
```

## Log-6
```
warehouse layout editor
Moved remaining root-level files (app/, components/, lib/, config files) into the `frontend/` directory to finalize the mono-repo structure. Added next-env.d.ts and package-lock.json in the process.
```

## Log-7
```
warehouse layout editor fixes
Empty diff — likely a commit to mark a checkpoint or resolve a merge with no file-level changes.
```

## Log-8
```
minor updates
Added entries to .gitignore for additional files/directories that should not be tracked.
```

## Log-9
```
fast api server side setup
Introduced the entire FastAPI backend skeleton: config (pydantic-settings), async SQLAlchemy database layer, JWT authentication dependencies, user and tenant ORM models, auth and tenant routers, services, Pydantic schemas, Alembic migration infrastructure with the initial identity schema, requirements.txt, and a basic pytest test suite.
```

## Log-10
```
standardize to nwms user, tenant and links within the fast api business logic
Refactored identity models to use the `app_nwms_` table prefix convention. Added the user_tenant_link model for many-to-many user-tenant membership with roles, updated auth router to support multi-tenant login with X-Tenant-Guid header, and replaced the initial Alembic migration with a proper 0001_initial_identity_schema version.
```

## Log-11
```
minor changes
Small tweaks to main.py and health router — likely adjusting route prefixes or fixing import paths after the naming standardization.
```

## Log-12
```
implemented all the required crud api
Massive commit adding full CRUD (router, service, schema, model) for all Domain 2–6 tables: warehouses, floors, layout nodes, layout node locations, products, inventory batches, inventory, GRNs, GRN items, orders, order items, picking routes, picking steps, data import jobs, and shuffle tasks. Also added the 0002 Alembic migration for all domain tables.
```

## Log-13
```
added api services and models to the client side
Built the frontend API layer: created TypeScript interfaces (Create, Update, Response) and service modules with standard CRUD methods for every backend resource. Added the shared apiFetch utility, API constants file, and barrel exports for models and services.
```

## Log-14
```
added landing page and low friction authentication
Implemented the frictionless onboarding flow: backend setup-test-tenant endpoint that creates a tenant + user + token in one call, frontend AuthProvider context with token persistence, a landing page with one-click demo login, and route guard logic in the app shell. Added test coverage for the onboarding endpoint.
```

## Log-15
```
fixed the cors issue
Updated backend CORS configuration in config.py to properly allow cross-origin requests from the frontend (likely changed allowed_origins to wildcard or added the frontend URL).
```

## Log-16
```
add wh addition, floor addition and floor layout setup
End-to-end warehouse management feature: added WarehouseForm and WarehouseList components for creating/selecting warehouses and floors, extended the layout node router/service with a bulk-sync endpoint for saving canvas state, added integration tests for layout sync, and wired the WarehouseLayoutEditor to load/save from the API.
```

## Log-17
```
minor change
Updated the API base URL constant in the frontend (likely switching the ngrok tunnel URL).
```

## Log-18
```
warehouse layout UI changes
Refactored the floor-layout page and WarehouseLayoutEditor for better UX — improved the page structure with warehouse/floor selection flow and enhanced the editor's rendering and interaction logic (~200 lines changed).
```

## Log-19
```
warehouse layout asset library UI changes
Minor cosmetic adjustments to the asset library section of the WarehouseLayoutEditor (label or icon tweaks across 5 lines).
```

## Log-20
```
warehouse layout ui fixes
Small bug fixes in the WarehouseLayoutEditor — likely fixing positioning, sizing, or display issues (3 lines changed).
```

## Log-21
```
minor change
Updated the API base URL constant in the frontend (ngrok tunnel URL rotation).
```

## Log-22
```
layout node and location creation
Enhanced layout node persistence: added a `name` field to the layout node model/schema, improved the service to auto-generate storage locations (RASB codes) when a node is created, and updated the frontend editor to display node names and pass them during save.
```

## Log-23
```
minor changes
Updated .gitignore, added a project README with basic setup instructions, and rotated the frontend API base URL constant.
```

## Log-24
```
added running number to layout node location
Added a `running_number` field to the layout node location model, schema, and frontend model to support sequential numbering of generated storage locations within a node. Updated the service to populate it during location generation.
```

## Log-25
```
warehouse node and location changes
Extended layout node location with additional fields (likely QR token or enhanced codes), improved the location generation logic in the service to produce better RASB-based location codes, and updated the frontend model to match the new fields.
```

## Log-26
```
Rotated the frontend API base URL constant (ngrok tunnel URL update).
```

## Log-27
```
Storage layer — app/services/storage_service.py: async upload/download/delete over Supabase Storage's REST API via httpx.AsyncClient, authenticated with the service role key. Includes build_object_path() ({tenant_guid}/{job_guid}/{filename}) and a safe_filename() sanitizer, since the uploaded name reaches an object path. Failures raise StorageError, mapped to 502 at the router. supabase_storage_bucket added to config.py.

Schema — schema.sql §7.3 adds storage_path VARCHAR(500) via ALTER TABLE ... ADD COLUMN IF NOT EXISTS; the existing CREATE TABLE is untouched. Migration 0004_import_storage_path chains to 0003_putaway_task. Model + DataImportJobCreate/Update/Response updated.

Three endpoints, with logic in DataImportJobService (routers stay HTTP-only per the layering rule) and the existing CRUD left intact. Both readers are lazy generators — CSV through csv.reader over a TextIOWrapper, XLSX through openpyxl(read_only=True) — so only bounded state is held: counters, the SKU set needed for duplicate detection, and at most 500 pending rows.

Verification: 8 new tests pass, covering both file formats and all six validation checks, using an in-memory fake for Supabase Storage. Full suite: 10 passed, 1 failed — test_layout_sync is a pre-existing failure unrelated to this work (it expects B-04-01-01 but location codes now carry running-number suffixes from the §7.2 change). I confirmed it by stashing my changes and re-running it at HEAD: still fails.
```

## Log-28
```
Schema — schema.sql §7.4 and migration 0005_putaway_inventory_link (chained to 0004_import_storage_path) add nullable inventory_guid. In the migration I used op.add_column plus an explicit op.create_foreign_key, since op.add_column alone wouldn't carry the ON DELETE SET NULL reference; downgrade() drops the constraint then the column. Model and PutawayTaskCreate/PutawayTaskResponse updated, and PutawayTaskService.create() now persists the field — otherwise the API would have accepted inventory_guid and silently dropped it.

POST /putaway-tasks/{task_guid}/confirm-placement — optional ConfirmPlacementRequest body (the one new schema; response reuses PutawayTaskResponse). PutawayTaskStateError → 409, matching the ImportJobStateError pattern. Both writes land in a single commit().

The generic PATCH, the "Assign Location" flow, GRN receipt, and task auto-generation are all untouched.

Tests — 9 new, covering both branches (linked row moved vs. new row created), the override, both assignee cases, and the three 409/404 guards. Two are worth calling out: the linked-row test asserts exactly one inventory row survives, which is what makes "moved, not duplicated" a real assertion rather than a spot check; and repeat-confirm is covered because the status guard is the only thing preventing stock from being located twice.

One decision beyond the spec: ihe row can't be fetched underthis tenant, I raise PutawayTaskStateError (409) rather than falling through to the create branch. Silently creating a rowon top of a genuine datainconsistency. In practice ON DELETE SET NULL means a deleted inventory row nulls the link
and takes the fallback path nat real corruption or across-tenant reference.
```

## Log-29
```
1. Schema — schema.sql §7.5 adds warehouse_guid to app_nwms_data_import_job (additive, IF NOT EXISTS)
2. Migration — 0006_add_data_import_job_warehouse.py, chained to 0005_putaway_inventory_link
3. Model — DataImportJob.warehouse_guid FK added
4. Schemas — warehouse_guid added to DataImportJobCreate/Update/Response; putaway_tasks_created added to CommitResponse
5. Router — POST /data-import-jobs/upload now requires warehouse_guid as a Form(...) field alongside the file
6. Service — upload_and_preview() accepts and stores warehouse_guid; commit_import() guards against a missing warehouse (ImportJobStateError, already mapped to 409 in the router) and threads warehouse_guid/job.guid into _flush_batch(); _flush_batch() now tracks the newly created Inventory rows, flushes to get their guids, and creates one PutawayTask per row (source="inventory_upload", inventory_guid linked, status="pending")

One thing worth flagging: the frontend upload wizard doesn't exist yet, so once you build it, the Step 1 form will need a warehouse selector alongside the file picker to satisfy the now-required warehouse_guid field.

Ready for the next prompt (location filters, source labels, or the GRN receipt mirror) whenever you want to keep going.
```

## Log-30
```
Both files implemented and verified:

- app_nwms_wh_layout_node_location_service.py — imports WhLayoutNode, and list_locations() now accepts warehouse_guid, floor_guid, search, status. The warehouse/floor filters join through WhLayoutNode (applied to both the data and count queries) only when needed, search does an ilike on location_code, and status filters the existing column.
- app_nwms_wh_layout_node_location_router.py — added the four query params, using status_filter: str | None = Query(default=None, alias="status") to avoid shadowing the status module already imported from FastAPI in this file (the same convention already used in app_nwms_data_import_job_router.py and app_nwms_putaway_task_router.py).
.
```

## Log-31
```
Clean import, no circularity issues, and source_label is correctly present on the response model. Implementation complete:

- app_nwms_putaway_task_schema.py — added source_label: str | None = None to PutawayTaskResponse.
- app_nwms_putaway_task_service.py — added _fetch_source_labels() (batch-resolves both inventory_upload → DataImportJob.filename and grn_item → joined Grn.grn_number, keyed by task guid, None for anything that doesn't resolve) and _apply_source_labels(), wired into both list_tasks() and get_by_guid(), mirroring the ProductService aggregate pattern exactly.
```

## Log-32
```
- Schema — schema.sql §7.6 adds warehouse_guid to app_nwms_grn (additive)
- Migration — 0007_add_grn_warehouse.py, chained to 0006_import_warehouse
- Grn model/schema — warehouse_guid added to the model, GrnCreate (required), and GrnResponse; GrnService.create() persists it
- GrnItemService.create() — now: fetches the parent Grn and raises MissingWarehouseError if it has no warehouse; resolves-or-creates an InventoryBatch by (tenant_guid, batch_number) only (not product_guid — I corrected this against the actual idx_batch_number_tenant unique constraint in schema.sql, which is tenant+batch_number only, not the three-column tuple the prompt described); creates the GrnItem, an unlocated Inventory row, and a PutawayTask (source="grn_item", inventory_guid linked); if target_location_guid was provided at receipt, the task skips straight to status="allocated" with that as suggested_location_guid instead of sitting unallocated. Single commit across all four writes.
- Router — MissingWarehouseError → HTTP 409, same pattern as ImportJobStateError.
```

## Log-33
```
1. apiFetchForm added to lib/utils.ts — same auth/ngrok-header logic as apiFetch, but passes FormData directly with no Content-Type override.
2. ProductResponse — added quantity_on_hand, quantity_unassigned.
3. productService.list() — added search param.
4. Data import job model — added storage_path/warehouse_guid to DataImportJobResponse, plus the full wizard type set (CANONICAL_FIELDS, ColumnPreviewResponse, MappingRequest, ValidationIssue, ValidationFindingsResponse, CommitResponse).
5. dataImportJobService — added upload() (via apiFetchForm), validateMapping(), commit().
6. New app_nwms_putaway_task_model.ts — full type set including ConfirmPlacementRequest.
7. New app_nwms_putaway_task_service.ts — standard CRUD + confirmPlacement(), registered in both barrel index.ts files.
8. whLayoutNodeLocationService.list() — added warehouse_guid, floor_guid, search, status params (no model change needed — these are query filters only, not response shape changes).
9. Page shell — app/goods-allocation/page.tsx is now a thin server component; GoodsAllocationTabs.tsx owns tab-switch state and renders the header + two-button switcher; InventoryTab.tsx/PutawayTab.tsx are stubbed placeholders under components/goods-allocation/inventory/ and components/goods-allocation/putaway/.
```

## Log-34
```
New UI primitives (components/ui/): dialog.tsx, sheet.tsx, textarea.tsx — following the project's existing shadcn pattern (built on the already-installed radix-ui package, confirmed Dialog is available there before writing them).

Inventory tab (components/goods-allocation/inventory/):
- InventoryTab.tsx — owns all state/fetching, debounced search (300ms), derives the category dropdown from the last unfiltered fetch so it doesn't collapse when a filter is active
- ProductToolbar.tsx, ProductTable.tsx — presentational, no fetching
- ProductFormDrawer.tsx, DeleteProductDialog.tsx — create/edit/delete
- InventoryUploadWizard.tsx + upload-steps/{UploadStep,MapColumnsStep,ValidationStep,ConfirmStep}.tsx — the 4-step wizard
```

## Log-35
```
- PutawayTab.tsx — owns all state/fetching. Re-fetches only on warehouseFilter/sourceFilter change (with the documented limit-100/no-count caveat as a code comment); statusFilter and searchTerm filter the in-memory array via visibleTasks. Resolves productMap/locationMap via parallel Promise.all lookups over distinct GUIDs, with .catch(() => null) per lookup so one missing/deleted record doesn't break the whole batch.
- PutawaySummaryTiles.tsx — four clickable stat tiles computed from the full tasks array (not visibleTasks), so they reflect warehouse/source filtering but stay stable across the status chip.
- PutawayFilters.tsx — status chips + warehouse/source dropdowns + search, purely presentational.
- PutawayTable.tsx — status-contextual row actions exactly per §3.2 (pending → Assign; allocated → Reassign + Confirm; stored/completed → View Details), location resolved from whichever GUID applies to that status.
- PutawayTaskDetailDrawer.tsx — omits the "Placed by" line entirely rather than showing a raw assigned_user_guid, per the stated constraint.
- AssignLocationModal.tsx — full cascading Warehouse → Floor → Location picker, debounced location search, calls the existing generic PATCH (no new endpoint).
- ConfirmPlacementModal.tsx — defaults to the suggested location, with a collapsed-by-default override control (search + select, scoped to the task's warehouse) that only sends a location_guid override if the user actually changed it from the default.
```

## Log-36
```
Pre-fill exact-matching columns in the mapping step
```

## Log-37
```
Summary — horizontal scroll fix in upload wizard dialog

components/goods-allocation/inventory/upload-steps/MapColumnsStep.tsx (the actual bug source)
- Root <div>: flex flex-col gap-4 → flex min-w-0 flex-col gap-4 — lets the grid item shrink below its content's natural width.
- Rows container: added overflow-x-hidden next to overflow-y-auto — resets the automatic minimum size so inner text stops propagating its intrinsic width upward.
- Each row: flex items-c[1fr_12rem] items-centergap-3 — the definite 1fr track makes truncate's ellipsis reliable; the Selectgets a fixed 12rem track
- SelectTrigger: w-48 shrink-0 → w-full (shrink-0 is a flex property that no longer applies; the trac
                                                                            components/ui/dialog.tsx
- Appended overflow-x-hidden to DialogContent's className, so no other dialoor wizard step can hit tis diverges from upstream shadcn and will be lost if that file is re-pulled.                          
Result, measured in the running app with the real GOTS-description CSV row: dialog went from scrollWorizontal scrollbar,Selects pushed out of view) to 510 / 510 (no scrollbar, sample line truncating with an ellipsis). Verif clean.
```

## Log-38
```
Summary — joined putaway board endpoint

Backend

- app_nwms_putaway_task_schema.py — added PutawayTaskBoardItem (extends PutawayTaskResponse with product_sku, product_name, suggested_location_code, confirmed_location_code), PutawayStatusCounts, PutawayTaskBoardResponse.
- app_nwms_putaway_task_service.py — added get_board(...). Two queries: the joined page (inner join Product, two aliased(WhLayoutNodeLocation) outer joins, created_date desc, skip/limit) and a single-row counts query via func.count().filter(...). Filters shared through a local apply_filters closure so page and counts can't drift. Items built field-by-field after _fetch_source_labels/_apply_source_labels.
- app_nwms_putaway_task_ed above GET
/{task_guid}.
- tests/test_putaway_boa fields, outer joinskeeping unallocated taskunts spanning the fullresult set not the page,KU and name,warehouse/source filtersg, route shadowing. Fullsuite: 29 passed.Frontend- Model / service — addeayStatusCounts,PutawayTaskBoardResponse- PutawayTab.tsx — calls/locationMap state, theproductService/whLayoutNhe Promise.all block, andthe summary memo. SearchoryTab's debounceRefpattern; visibleTasks noring.- PutawayTable / PutawaycementModal — read joinedfields directly; map proerfaces.Two judgment calls worths InventoryTab literally,so warehouse/source chan timer as search; andthe empty-state check iss, so a search miss shows"No putaway tasks match  "Nothing to put away"onboarding message.Verification — tsc --noEs, 29 backend tests pass.Also probed get_board ag(read-only) to confirmFILTER works there, sincser check with stubbedresponses: one /board retiles from server counts,
server-side search re-refiltering locally.
```

## Log-39
```
Summary — verbose location display label

Backend

- app_nwms_wh_layout_node_location_schema.py — added node_type: str and display_label: str to WhLayoutNodeLocationResponse.
- app_nwms_wh_layout_node_location_service.py — list_locations now always joins WhLayoutNode and selects .type; count_query unchanged (still joins only when filtering). Both fields set as transient attributes on the ORM instance, picked up by from_attrib
- tests/test_location_display_label.py (new, 7 tests) — label format,
shuttle_rack → Shuttle Rrage, warehouse/floorfilters unaffected by the unconditional join, search still on raw
location_code, plus get/

Frontend
                                                                            - Added node_type and dicationResponse.
- AssignLocationModal.tsx — SelectItem renders {location.display_label}     instead of {location.loc
                                                                            The one addition beyond lds required broke POST"", GET /{location_guid}, and PATCH /{location_guid}, which return bare ORM instances and would haveore changing anything —model_validate raised node_type Field required, display_label Field required). I extracted _apply_displn all four paths; update rebuilds after refresh so an edited location_code isn't stale. The label string is exactly as youoptional-with-defaults if you'd prefer the smaller change.                                         
Verification — 36 backend tests pass, tsc --noEmit clean, and a browser cof the dropdown showed RRack 102 - Slot 1000 |A-01-01-01-102-1000 with the right type word per node.                   
Known pre-existing gap (tested, not changed): WhLayoutNodeLocationCreate accepts no running numbeions render … - Rack None - Slot None. Layout-sync-generated locations — the ones this dropdown lists — always have both.
```

## Log-40
```
Schema — schema.sql §7.7 and migrations/versions/0008_add_grn_doc_status.py add doc_status VARCHAR(50) NOT NULL DEFAULT 'DRAFT'.

GrnService — _next_grn_number() mirrors _next_running_number's func.max(func.cast(...)) shape, wrapping the column in func.substr(grn_number, 5) so "GRN-" is stripped before the BIGINT cast. create_downstream_records() adds without committing; finalize() commits it atomically with the DRAFT→FINAL flip. update()/delete() guard on FINAL, and update() additionally blocks a warehouse change once any line exists.
GrnItemService — all InvTask creation removed;create/update/delete nowper that raisesGrnNotDraftError. Router to 409.Three things to flagThe unique constraint al_tenant on (tenant_guid,grn_number) is created in 0002:194. Creating itagain in 0008 would failndex name, so revision0008 only adds the columNIQUE INDEX IF NOT EXISTSin §7 (idempotent, harmlefore that index landed.The route is /grns/{guid existing router declaresprefix="/grns", so the fns/{guid}/finalize. Ikept the existing prefixone — say the word if youactually want /grn.I added warehouse_guid tLockedError rule isunreachable otherwise, sarried status and a PATCHcould never change the wt, as specified.Two smaller judgment calor a missing GRN so therouter raises the 404 (mdle it), and I syncedlib/api/model/app_nwms_g.finalize() to the newcontract — the TS types he requiredwarehouse_guid) and nothet, so this istypes-only. No GRN UI wate is still yours to
write.

```

## Log-41
```
Summary of the GRN Import Job work (the most recent task):

Files

New

File: app/services/file_row_streaming.py
Purpose: Shared CSV/XLSX row streaming — the only thing the two import
pipelines have in common
────────────────────────────────────────
File: app/models/app_nwm
Purpose: GrnImportJob — own table, not a flag on DataImportJob
────────────────────────
File: app/schemas/app_nwms_grn_import_job_schema.py
Purpose: Canonical fieldwn_skus /
unknown_sku_resolutions
────────────────────────
File: app/services/app_nwms_grn_import_job_service.py
Purpose: GrnImportJobSermmit
────────────────────────────────────────
File: app/routers/app_nw
Purpose: /grn-import-jobs upload/validate/commit + list/get
────────────────────────
File: migrations/versions/0009_add_grn_import_job_table.py
Purpose: create_table (r
────────────────────────────────────────
File: tests/test_grn_imp
Purpose: 16 tests

Modified — app_nwms_data_import_job_service.py (imports the extracted helpers,
re-exports the two excepain.py, schema.sql.

Behavior

The pipeline mirrors Invtored file is the onlystaging artifact, and validate/commit each re-download and re-stream it — but commits to entirely diffne Grn atdoc_status="FINAL" (bulk upload skips Draft), creates a GrnItem per valid row,
delegates to GrnService.or the inventory andputaway rows, and sets job.status/job.grn_guid — all in a single db.commit().

The validation split is the substantive design point: an unresolvable sku goes
to unknown_skus because -skip; an unresolvablelocation_code is a plain fatal issue because there's no equivalent resolution.

Verification

62 tests pass (46 pre-existing + 16 new), single Alembic head at
0009_grn_import_job. Theavior-preserving byrunning the 46 existing tests after step 1 and before any GRN import code
existed.

Carried over from my las

Three things I decided re you want themdifferent:

- Step 4 turned out to be a no-op. conftest.py's @compiles(JSONB, "sqlite") is registered against the trs the new table's twoJSONB columns. No edit was needed.                                        - The CREATE TABLE went de its sibling, with a7.8 pointer in Section 7 — Section 7 is framed as ALTERs against deployed tables.
- Unknown SKUs with no resolution default to skip, and I added a status ==
"committed" guard so a rsecond GRN from the samefile.
```

## Log-42
```
API layer — app_nwms_grn_model.ts/service updated (doc_status, item_count, finalize(), list filters); app_nwms_grn_item_model.ts gained GrnItemListResponse; new app_nwms_grn_import_job_{model,service}.ts with GRN_CANONICAL_FIELDS, unknown_skus, unknown_sku_resolutions. Both barrels updated.

Components — components/goods-allocation/grn/: GrnTab, GrnToolbar, GrnTable,
GrnDetailSheet, GrnLineI NewGrnDrawer,DeleteGrnDialog, FinalizeGrnDialog, GrnUploadWizard +
upload-steps/{Upload,Mapep. Tab order isInventory → GRN → Putaway.

I split out two components the prompt didn't name — GrnToolbar and
GrnLineItemsTable — rathng howProductToolbar/ProductTable are already separated. FinalizeGrnDialog is
likewise its own file raheet.

The backend was not actu

The prompt said to assum backend. Four things the spec needs didn't exist, so I added them:

Gap: GET /grns had only status/skip/limit — no search, doc_status,
warehouse_guid
Fix: Added all three filters (combinable)
────────────────────────
Gap: No item count for the Items column
Fix: item_count on GrnReed query — same
transient-attribute pattern ProductService uses for quantity_on_hand        ────────────────────────
Gap: GET /grn-items returned bare FKs, but §3.3 shows SKU, product name and location code per row
Fix: New GrnItemListResponse with those three joined in; create/update/get  still return the plain G
────────────────────────────────────────                                    Gap: GrnItemUpdate allowt_location_guid, but §3.4                                                                            reuses the full form for
Fix: Added quantity_received, batch_number, expiration_date (still no       product_guid — the spec
                                                                            Four new backend tests co the first three was N+1 fetches and client-side filtering, which would have been worse.             
Two things to flag                                                          
The finalize route is /grns/{guid}/finalize, not /grn/... — same note as    prompt 1; the router's pnalize() calls the realpath.                                                                       
List pagination infers "has next page" from a full page of results. GET /grnreturns a bare array wity board's {items, total}. Rather than change that response shape, the toolbar shows Showing 1–N and   enables Next only when titem pagination insidethe sheet is exact, since item_count gives it a real total. Say the word if you'd rather GET /grns r
                                                                        One deliberate reading: [Save], but everyeditable field in the sheet (warehouse, line items) already persists on change, so a Save button. I kept [Close] and left [Delete GRN] / [Finalize GRN →] as the two real actions.
```

## Log-43
```
fix: order fulfillment schema/model corrections
Schema — schema.sql §7.9 adds app_nwms_order.warehouse_guid (nullable FK to
app_nwms_warehouse, restating idx_order_number_tenant idempotently); §7.10 adds
app_nwms_picking_route.generation_method VARCHAR(50) NOT NULL DEFAULT
'deterministic'. New Alembic revision 0010_order_fulfillment off
0009_grn_import_job.

Models — Order.warehouse_guid (FK, nullable=False at the app layer, nullable in
the DB — same split as Grn.warehouse_guid). PickingRoute.generation_method
(String(50), default "deterministic").

Schemas — OrderCreate drops order_number entirely (now server-generated) and
requires warehouse_guid. OrderUpdate's status pattern corrected from
^(pending|processing|picked|shipped|cancelled)$ to
^(pending|picking|packed|shipped|cancelled)$; left otherwise untouched — no
transition guard, exactly as permissive as before. OrderResponse gains
warehouse_guid. PickingRoute Create/Update/Response gain generation_method
(pattern ^(deterministic|agentic)$ on Create/Update).

Service — OrderService._next_order_number() mirrors _next_running_number
exactly: func.max(func.cast(Order.order_number, BigInteger)), tenant-scoped,
bare number from 10000, no prefix. create() calls it instead of reading a
client-supplied order_number.

Three things beyond the six specified items, since leaving them would have made
the change inert or inconsistent:

- PickingRouteService.create() now passes generation_method through. Without it
  the new Create field was accepted and silently dropped.
- Mirrored the two frontend model files (app_nwms_order_model.ts,
  app_nwms_picking_route_model.ts). No UI components consume them yet, only the
  service layer.
- Added tests/test_order_fulfillment.py — auto-numbering, tenant scoping,
  required warehouse_guid, the corrected status enum (old values now 422), and
  generation_method. 77 backend tests pass; frontend tsc clean.

Two deploy-time risks flagged, not changed:

- OrderResponse.warehouse_guid is non-optional but the DB column is nullable, so
  any pre-migration order row (warehouse_guid NULL) 500s on GET /orders.
  GrnResponse handles the same split with uuid.UUID | None. Backfill or relax
  the type if Supabase has existing orders.
- _next_order_number casts order_number to BIGINT without stripping. Postgres
  raises invalid input syntax for type bigint on a non-numeric string, so one
  pre-existing free-text order_number (which the old client-supplied OrderCreate
  allowed) breaks every subsequent create for that tenant. SQLite returns 0
  silently, so the tests don't catch it. running_number was safe from this
  because it was always server-generated; order_number was not.
```

## Log-44
```
feat: order fulfillment business logic
Five new endpoints, all orchestration in services — routers only translate
domain exceptions to HTTP.

POST /orders/{guid}/generate-picking-route → OrderService.generate_picking_route()
Guards on status == "pending" (OrderNotPendingError) and rejects
generation_method="agentic" (AgenticGenerationUnavailableError → 501, PRD §3.8's
toggle point with no agent behind it yet). Resolves every line's bin through a
new private _best_locations_for_products(): one query joining Inventory →
WhLayoutNodeLocation → WhLayoutNode filtered by the order's warehouse, ordered by
quantity_on_hand so the fullest bin wins per product — the same batching
GrnService._item_counts uses, rather than a query per line. Any unresolvable line
aborts before anything is added (UnresolvableLocationError carries the SKU list).
Survivors sort by row_code → aisle_code → shelf_number → bin_number; route +
steps + Order.status="picking" commit as one transaction.

POST /picking-steps/{guid}/mark-picked → PickingStepService.mark_picked()
Guards on status == "completed" (StepAlreadyCompletedError). Sets the quantity
and status, walks route_guid → PickingRoute.order_guid → matching OrderItem to
sync quantity_picked, then counts non-completed siblings to decide whether to
close the route. route_completed rides back as a transient attribute on the step
(the GrnService.item_count pattern) so the frontend knows whether to prompt the
Discrepancy Report without a second round trip. No stored "short" status
anywhere — the gap between quantity_to_pick and quantity_actually_picked is the
whole signal.

GET /orders/{guid}/discrepancy-report → OrderService.get_discrepancy_report()
Joins OrderItem → Product for sku/name, returns per-line delta plus a top-level
has_shortages. Computed on demand, no stored record.

POST /orders/{guid}/confirm-packing → guards the order's route is "completed"
(RouteNotCompletedError), sets status="packed".
POST /orders/{guid}/mark-shipped → guards status == "packed"
(OrderNotPackedError), sets status="shipped".

Six new domain exceptions mapped: agentic → 501, the other five → 409.

PATCH /orders/{guid} left exactly as-is. test_generic_patch_remains_unguarded
pins that down — it jumps pending → shipped → cancelled expecting 200s, so a
future guard fails loudly instead of silently.

Frontend: thin apiFetch bindings only (generatePickingRoute, discrepancyReport,
confirmPacking, markShipped, markPicked) plus their types. No logic.

tests/test_order_fulfillment_flow.py — 16 tests covering walk-order sorting,
fullest-bin selection, cross-warehouse isolation, all-or-nothing abort, the
agentic 501, short picks, route auto-completion, the full pending→shipped path,
every guard, tenant scoping, and the unguarded PATCH. 93 backend tests pass;
frontend tsc clean.

One unspecified case decided: an order with no line items folds into
UnresolvableLocationError with its own message rather than adding a seventh
exception or emitting a zero-step route.

Two gaps implemented as written but flagged:

- No quantity_on_hand > 0 filter. Spec defines unresolvable as "no located
  inventory at all", so a bin holding zero units is resolvable and will be routed
  to if it is the only located row for that product.
- Nothing decrements stock. mark_picked writes OrderItem.quantity_picked but
  never touches Inventory.quantity_on_hand, and neither does confirm_packing or
  mark_shipped — a shipped order leaves inventory untouched, so the same units
  can be routed to a second order indefinitely. Largest functional gap in the
  flow; needs a decision on whether depletion happens at pick or at ship.
```

## Log-45
```
feat: order fulfillment page
app/fulfillment/page.tsx goes from BlankPage to a header + <OrdersList />; the
work lives in 12 files under components/fulfillment/.

Backend first — three things the page needed that the API didn't expose, all
mirroring GrnService:
- list_orders gained search (order_number ilike) and channel filters, combinable
  with status via the same filters loop list_grns uses.
- OrderResponse gained item_count and route_generation_method as transient
  attributes, resolved by a new _apply_list_columns() in two batched queries (the
  GrnResponse.item_count pattern). Without them the Items and Route columns would
  have cost 1+2N requests per page.
- New GET /orders/channels for the Channel filter, declared above /{order_guid}
  so the UUID route doesn't swallow it.
Three new tests cover the filters, the channels endpoint, and both columns.

API layer — OrderResponse picked up item_count/route_generation_method and an
OrderStatus union; PickingRouteResponse.generation_method tightened to
"deterministic" | "agentic"; orderService.list takes search/channel, gained
channels(), and discrepancyReport() renamed to getDiscrepancyReport().

Components — status.ts (shared badge/label/date helpers), lookups.ts (the
distinct-GUID batched join: dedupe → Promise.all → index by GUID, a failed
lookup degrading one cell to "—" rather than blanking the table), OrdersList +
OrdersToolbar + OrdersTable, NewOrderDrawer, OrderDetailSheet, GenerateRouteModal,
PickingListSheet, DiscrepancyReportModal, PackingListModal, MarkShippedDialog.
OrderDetailSheet owns a single OpenPanel state driving all five child panels, so
only one opens at a time and every success routes back through one refreshAll().

Nav needed no change — the Fulfillment entry already pointed at /fulfillment.

Two deliberate divergences from the spec:

- The discrepancy report's [Proceed →]. The prompt says it "just closes the
  modal", but literally that dead-ends the flow: at status="picking" with every
  step done, §4's table offers only [View Discrepancy Report], and
  confirm-packing is the sole transition out of picking. Read the constraint as
  *not state-changing* rather than *not navigating* — Proceed fires no request,
  it opens the Packing List where [Confirm] is the real gate. Matches ascii-ux
  §7's "Proceeding enables packing list generation (§8)".
- Product picker. The ascii shows a searchable combobox per row; components/ui/
  has no command/combobox primitive, Select has no built-in filter, and
  hand-editing components/ui/ is off-limits. One debounced search above the
  line-items table feeds every row's select instead — same capability, one widget
  rather than four identical ones.

Two things to flag:

- NewOrderDrawer creates the order then posts line items one at a time; there is
  no bulk order-item endpoint. A failure partway leaves an order with fewer lines
  than typed — the error surfaces but the order already exists.
- Added a client-side guard rejecting the same product on two lines. Not
  cosmetic: mark_picked matches a step back to its order line *by product*, so
  duplicate lines would silently collide on quantity_picked. The backend does not
  enforce this — worth a constraint to make it airtight.

96 backend tests pass; tsc --noEmit clean; npm run build succeeds (/fulfillment
8.38 kB). npm run lint is unusable in this repo — next lint prompts interactively
for an ESLint config that was never committed.
```

## Log-46
```
feat: Data Engineer Agent UX — inventory and GRN upload wizards

Both propose-mapping endpoints (POST .../data-import-jobs/{guid}/propose-mapping
and .../grn-import-jobs/{guid}/propose-mapping) existed on the backend, tested
and DataHub-verified, since Log-3/Log-13 — neither wizard called either one.
MapColumnsStep in both flows only ever did a client-side exact-string-match
auto-fill. This closes that gap and gives the agent's output a visual language
of its own, reused identically across both flows so a later agent (Putaway
Planner, Market Trend Analyst) can adopt the same components rather than invent
new ones.

New shared components (components/agents/, agent-agnostic — none of them
hardcode "Data Engineer"):
- AgentActivityIndicator + useMinDuration — the "an agent is working" moment:
  icon + agent name + present-participle action text. useMinDuration holds a
  loading flag true for >=1200ms even on a fast response, so the indicator
  can't flash past too quickly to register.
- AiFilledField — violet left-border accent + corner sparkle on a field whose
  value came from the agent. True no-op (no wrapper, no classes) when inactive,
  so it composes into a grid row without disturbing layout.
- NeedsReviewBadge — the only confidence signal shown. Deliberately one badge,
  not a high/medium/low scale — its absence is what "trusted" looks like.
- AiRationaleHint — wraps a small trigger (usually a Sparkles icon) in the
  existing Tooltip primitive, showing the agent's one-line rationale on hover.
  TooltipProvider already wraps the app root in app/layout.tsx.

Wiring — inventory MapColumnsStep.tsx and GRN MapColumnsStep.tsx (near-identical
treatment, since both propose-mapping responses share the same shape):
- Calls proposeMapping() once on mount. Success seeds `mapping` from the
  proposal (existing manual choices still win, since this step remounts on a
  trip back to step 1) and keeps mappings/unmatched_columns/prior_mapping_note
  in local state for per-row lookups. Failure (agent or DataHub outage) is
  swallowed and falls back to the original naive auto-fill this file already
  had — the agent is an accelerator, not a gate, and the fallback path renders
  with zero AI styling so it still looks exactly like it did before this change.
- Tracks which headers a human has edited; a header stops being "AI-filled" the
  moment its Select changes, regardless of what the agent originally proposed.
- NeedsReviewBadge shows when a field's proposal confidence is below 0.7, or
  the header is in unmatched_columns, or it's a still-unmapped required field.
- A non-null prior_mapping_note renders as one compact violet-tinted line above
  the column list — the visible "recognized this shape from an earlier upload"
  moment, which is the closest thing this system has to a live demo of the
  cross-run DataHub search actually working.

GRN-specific wiring (unknown-SKU step):
- MapColumnsStep now lifts unknown_sku_proposals up via a new onSkuProposals
  prop; GrnUploadWizard holds it in state and seeds step 3's resolutions from
  the agent's per-SKU create/skip call (falling back to "create" only when the
  agent had no opinion) instead of hardcoding every row to "create".
- ValidationStep wraps each unknown-SKU row's Select in AiFilledField (active
  only while the current choice still matches the agent's proposal and the row
  is untouched) and adds an AiRationaleHint on the SKU cell when a rationale
  exists. The PO-linked branch (poNumber set) intentionally gets none of this —
  that path is genuinely non-agentic per spec (matching answers the question
  deterministically), and Section 9's framing was to make it look that way, not
  fake an AI opinion nobody asked for.

Real gap found and worked around, not just implemented per spec: the GRN
agent's prior_mapping_note is non-null even when it found nothing to reuse — on
a first-ever upload it writes prose like "No prior GRN import found for this
tenant" into the same field the inventory agent only populates on a genuine
match. Rendered as designed, that would greet a first-time uploader with a
sparkle banner announcing a negative result. Added
components/agents/agent-note.ts — a regex-based recognitionNote() filter that
treats an explicitly negative note as no note — with a comment flagging that
the real fix belongs in the GRN agent's own prompt, not the wizard. The
inventory agent doesn't have this problem; only the GRN wizard imports the
filter defensively (it should be harmless if the backend is ever fixed to omit
the field instead of explaining itself).

DataHub deep link (console-only, not in the UI): lib/datahub.ts exports
getDataHubEntityUrl(urn), pointed at NEXT_PUBLIC_DATAHUB_UI_URL (falling back
to localhost:9002, the local quickstart's UI port). Both ConfirmSteps stash
commitResult.datahub.raw_dataset_urn on window.__lastImportDataHubUrn after a
successful commit. lib/devtools.ts installs window.getDataHubEntityUrl and
window.openLastDataHubEntity() from a client-boundary component mounted once in
app/layout.tsx, stripped in production builds — no button anywhere in the
wizard, since a raw catalog entity page is a presenter's tool, not a warehouse
manager's.

Verification: tsc --noEmit clean (0 errors). npm run build succeeds, though
note that's a weak signal here — next.config.js sets
typescript.ignoreBuildErrors and eslint.ignoreDuringBuilds, so the build itself
doesn't type-check; tsc --noEmit is the real check, consistent with Log-45's
same caveat. npm run lint is still the pre-existing unusable interactive
prompt, also per Log-45. No new backend changes in this pass, so the 217/217
backend suite is unaffected. Not yet done: an actual browser walkthrough
against a live agent run (upload real files through both wizards, confirm the
loading/sparkle/badge/tooltip states render as designed, confirm a
same-shape-twice upload actually triggers the prior-mapping-note banner) — the
code path was verified by reading, not by driving the app.
```

## Log-47
```
feat: Putaway Planner Agent UX — assign-location modal, detail drawer, board

POST .../putaway-tasks/{guid}/suggest-location existed on the backend, tested
and DataHub-verified since Log-4, and was never called from the frontend.
Reuses the same four components/agents/ primitives from Log-46 as-is (no
changes to those four files) — one shared visual language across both agents
now, not two separate ones.

Unlike propose-mapping, this endpoint persists its answer
(suggested_location_guid/ai_confidence/ai_allocation_rationale onto the task
row, status stays "pending") and 409s on anything but a pending task — so it
has to be called at most once per task, never once per modal open. Neither
constraint was in my prompt; both were found by reading the real backend
(app_nwms_putaway_task_router.py, app_nwms_putaway_task_schema.py) rather than
assumed, and both are handled correctly:

- AssignLocationModal.tsx seeds its suggestion state straight from
  task.ai_confidence when it's already non-null (no network call, no loading
  indicator) — only fires suggestLocation() for a task that has never been
  scored and is still "pending"; a Reassign on an already-allocated task skips
  the call entirely rather than hitting the 409. A new onSuggested callback
  fires once the call persists, which PutawayTab.tsx wires straight to its
  existing refresh() — closes the loop cleanly, so a second open of the same
  task (or a different task after the board refetches) never re-suggests.
- Real unit mismatch caught and fixed: the Data Engineer Agent's confidence is
  0–1, the Putaway Planner's is stored 0–100 (Numeric(5,2), schema-constrained
  0–100). REVIEW_CONFIDENCE (previously duplicated in both MapColumnsSteps) was
  hoisted to components/agents/constants.ts as a single 0–1 threshold, with
  Putaway's confidence normalised at the call site (confidence / 100) rather
  than adding a second threshold — one comparison scale for every agent that
  uses NeedsReviewBadge, documented in the constant itself so the next agent
  doesn't have to rediscover the mismatch.
- The suggested location's code (needed to pre-fill the picker's search box,
  since WhLayoutNodeLocationResponse carries no floor_guid to preset the floor
  cascade directly) comes from the fresh SuggestLocationResponse on a first
  call, or from task.suggested_location_code on a reopen — which meant
  widening AssignLocationModal's prop type from PutawayTaskResponse to
  PutawayTaskBoardItem (the joined shape the board already fetches, which
  carries the code); the plain response never did. Left as a flagged open
  question in my prompt, resolved cleanly rather than punted.
- AiFilledField wraps the Location select, active only while a suggestion is
  live and the human hasn't touched Warehouse/Floor/Location since; any one of
  those three edits clears it. AiRationaleHint sits on the Location label,
  NeedsReviewBadge next to it when normalised confidence < 0.7.
- PutawayTaskDetailDrawer.tsx gained a read-only "Suggested by Putaway Planner
  Agent" line (hover for rationale) when task.ai_allocation_rationale exists —
  same reasoning one hover away outside the modal, not just inside it.
- PutawayTable.tsx gained a small violet Sparkles glyph next to the SKU for any
  row with a non-null ai_confidence — a glance-level "this one got an AI
  assist" signal at board level, no tooltip, deliberately quieter than the
  modal/drawer treatment so it doesn't compete with the status Badge.

Verification: tsc --noEmit clean (0 errors) — confirmed directly, not inferred
from npm run build (which still doesn't type-check in this repo per
next.config.js, same caveat as Log-45/Log-46). No backend changes in this
pass. Not yet done: a live browser walkthrough (never-suggested pending task →
loading indicator → pre-filled sparkle location → manual override clears it →
reopen fires no second request; a low-confidence case actually showing "Needs
review"; the backend agent call broken/unreachable → modal still fully
functional). Verified by reading the diff and the backend guards it now
respects, not by driving the running app. Changes are currently uncommitted on
the working tree.
```

## Log-48
```
feat: backend groundwork for Market Trend Analyst / Warehouse Optimization UX

Three gaps flagged in documentation/ascii-ux/ai-output-ux.md §6, closed ahead of
building that page's frontend. No frontend changes in this pass — this is
purely the data the not-yet-built Demand Report / Reslot Tasks tabs will need.

1. GET /products gained a `classification` filter (`stable-demand` |
   `trending-up` | `declining-demand`), same shape as the existing `category`
   filter — threaded through ProductService.list_products() into both the page
   query and the count query so pagination stays correct under the filter.
   Composes with `category`/`search` rather than replacing them. Rejects an
   unrecognized value as a 422 (regex-constrained) instead of silently
   returning nothing, same "typo is an error, not an empty page" principle as
   every other enum-constrained filter in this API.

2. GET /shuffle-tasks/board — the exact gap `PutawayTaskBoardItem`/`get_board()`
   already closed for Putaway (Log-38), mirrored for shuffle tasks:
   ShuffleTaskBoardItem (adds product_sku/product_name/from_location_code/
   to_location_code via inner joins — unlike Putaway's outer joins, a shuffle
   task's from/to locations are NOT NULL by construction, so there's no empty
   case to handle), ShuffleStatusCounts, ShuffleTaskBoardResponse. Declared
   above GET /{task_guid} in the router, same path-shadowing reason as
   Putaway's board route.
   One real improvement over the Putaway precedent, not just a copy: the status
   counts are computed as true facets, independent of the `status` filter —
   filtering the page to `completed` still reports accurate `open`/`cancelled`
   counts alongside it, via a `filtered_total` column (respects the filter, for
   pagination) sitting next to `total`/`open`/`completed`/`cancelled` (span
   every status, for the summary tiles a board UI would want). Putaway's board
   doesn't currently make this distinction; worth backporting there later if
   its own status filter and tile counts are ever found to interact the same
   way.

3. WarehouseOptimizationCycleResponse gained `stale_skipped: list[{sku, reason,
   lineage_timestamp_ms, assertion_failure_after_ms}]` alongside the existing
   `stale_skipped_count`. The data was already computed by
   `DataHubOptimizationPublisher.check_staleness()` every cycle and thrown away
   the moment the count was incremented — this is a pure plumbing fix, not new
   agent logic. `lineage_timestamp_ms`/`assertion_failure_after_ms` are both
   null on the "no lineage edge at all" skip path (nothing to compare) and both
   populated on the "real assertion failure after classification" path — both
   covered by new tests.

Verification: 236/236 backend tests pass (19 new: 8 in tests/test_products.py,
11 in tests/test_shuffle_task_board.py, 2 more in
tests/test_warehouse_optimization_agent.py), up from 217 before this pass.
Gap 3 additionally went through a live run against the real DataHub/Vertex AI
setup (app/scripts/verify_warehouse_optimization_agent.py, extended rather than
mocked) — confirmed `stale_skipped` names the deliberately-stale SKU with real,
non-null timestamps read back off GMS itself (not asserted against a fake), and
that the failure timestamp genuinely postdates the classification timestamp,
which is the actual claim the staleness check makes. Gaps 1 and 2 were not
independently re-verified live in this pass beyond their unit test coverage —
worth a live pass if either becomes demo-critical before Log-49's frontend
lands. Changes are currently uncommitted on the working tree, same as Log-47.
```

## Log-49
```
feat: Market Trend Analyst / Warehouse Optimization UX — the /market-trends page

Ships the two-tab page speced in documentation/ascii-ux/ai-output-ux.md, unblocked
by Log-48's backend groundwork. Commit e3af2d7. The DataHub-specific half of this
work (the audit-trail deep link) has its own entry — DATAHUB_BUILD_LOG.md Log-14 —
since it's a DataHub capability story in its own right, not just a UI addition.

New backend: GET /products/top-selling (ProductService.get_top_selling()) — total
SUM(quantity_picked) over shipped orders, unwindowed, giving the audit-trail bar a
real default SKU on a fresh tenant. Deliberately skips query_velocity()'s 30/60-day
split and the tz-naive-vs-aware trap that split exists to avoid — no date
comparison here, so nothing to trap. Declared above GET /{product_guid}, same
path-shadowing rule as every other single-segment route in this API.

New frontend, all previously unwired: agentsService (runMarketTrendAnalyst() /
runWarehouseOptimization(), the first frontend caller of either endpoint since
they shipped in Log-5/Log-6), productService gained classification filtering and
getTopSelling(), shuffleTaskService gained getBoard() and complete() (the latter
matters: task completion goes through POST /shuffle-tasks/{guid}/complete, not a
raw status PATCH, because that's the endpoint that also clears/sets the
reslot-candidate → reslot-resolved DataHub tags per agent_specifications.md §6
step 7 — a plain PATCH would have silently skipped that write).

Three new components: MarketTrendsTabs (tab shell, mirrors GoodsAllocationTabs.tsx
structurally), DemandReportTab, ReslotTasksTab — plus AuditTrailBar (Log-14). Each
tab follows ai-output-ux.md's states closely: run button → AgentActivityIndicator
while in flight (reused unmodified, per Log-46/Log-47's "consume, don't edit" rule)
→ either a trust-gate decline banner (Demand Report) or a dismissible cycle-summary
panel, then a persistent table backed by GET /products / GET /shuffle-tasks/board
rather than the ephemeral run response.

One real improvement over what was specced: the staleness tooltip
(documentation/ascii-ux/ai-output-ux.md §4.3) doesn't just join stale_skipped[]'s
raw reason strings — a new describeStaleSkip() helper renders the "no lineage edge
at all" case and the "real assertion failure after classification" case as two
differently-worded sentences, since they're genuinely different claims (no
provenance to trust, vs. provenance that existed and then went stale) and reading
them identically would have undersold Log-48's whole reason for existing.

One thing worth flagging, not a bug: MarketTrendsTabs fetches the "has any product
been analyzed" flag via a plain productService.list({ limit: 100 }) scan
(last_analysis_date !== null on any row) rather than a dedicated backend flag or
count endpoint. Fine at today's scale; worth a real endpoint if this page is ever
exercised against a tenant with meaningfully more than 100 products, since past
that the flag can go stale (a classified product outside the first 100 reads as
"nothing classified yet").

Verification: 241/241 backend tests pass (up from 236 after Log-48; 5 new, all in
tests/test_products.py's top-selling coverage). npx tsc --noEmit clean (0 errors)
— confirmed directly, not inferred from npm run build, same caveat as every prior
frontend entry in this log. Not yet done: a live browser walkthrough exercising a
real Run Analysis / Run Optimization cycle against Vertex AI and the local DataHub
instance, and clicking through to a real SKU's DataHub entity page from the audit
trail bar. Verified by reading the diff and the backend contracts it now calls,
not by driving the running app.
```

## Log-50
```
feat: batch-run the Putaway Planner Agent over every pending task, auto-fired
after inventory/GRN upload commit

Removes the last manual click between the Data Engineer Agent and the Putaway
Planner Agent in a demo run: uploading inventory or a GRN used to still require
opening Assign Location on each resulting task one at a time. Now both upload
wizards' success screens hand straight off to the Putaway Planner for everything
the import just created, so the two agents read as one visible sequence.

New backend: PutawayTaskService.suggest_pending_locations() — queries
status='pending' AND suggested_location_guid IS NULL, oldest-first with a guid
tiebreaker (created_date is a server default, so every task one import creates
shares a timestamp to the microsecond), capped at 25 tasks
(SUGGEST_PENDING_MAX_TASKS) so a large upload can't hang the request past the
ngrok tunnel's timeout. The IS NULL half of the filter is load-bearing:
suggest_location() only refuses on status != "pending", so without it every
already-suggested-but-unconfirmed task would be re-planned, at the cost of a
fresh LLM call, on every later upload. Reuses suggest_location() per task rather
than duplicating its scoring/DataHub-publish logic, sharing one
DataHubPutawayPublisher across the whole batch. New route POST
/putaway-tasks/suggest-pending, declared above GET /{task_guid} per this API's
usual path-shadowing rule. Always returns 200 — a task that raises lands in a
per-task `failed` list rather than failing the request, since this fires
automatically after an already-successful import and one bad row must never
turn that into a visible error.

One real problem the implementation solved that the prompt didn't anticipate:
mid-batch failure isolation requires a session rollback to keep a bad task from
poisoning every later statement, but AsyncSession.rollback() expires every
mapped attribute on every instance the session is holding — including tasks that
already succeeded earlier in the same loop. Reading an expired column from a
plain coroutine afterward raises MissingGreenlet. Fixed by never carrying ORM
rows out of the loop: a new PendingSuggestion dataclass snapshots just the task
guid plus the two unmapped transients (_suggestion, _datahub_publish) the
service already attaches, and the router's response-building was refactored into
a shared _build_suggest_response() that reads only that detached snapshot — used
by both the single-task and batch endpoints now, which also incidentally dropped
the single-task endpoint's old separate DB query to resolve
suggested_location_code, since the agent's own output already carries it.

New frontend: putawayTaskService.suggestPending(), and a new
PutawayPlannerHandoff component (components/agents/PutawayPlannerHandoff.tsx)
rather than duplicating the trigger inline in both wizards — fires once per
mount via a hasRunRef guard (so a re-render or StrictMode double-invoke can't
spend a second round of LLM calls), shows AgentActivityIndicator
("Putaway Planner Agent — suggesting potential locations for pending goods…")
through useMinDuration while in flight, then a one-line summary ("N locations
suggested — review on the Putaway tab") or nothing if nothing was pending.
Failures are logged and swallowed, never surfaced on the success screen — this
is a bonus step riding on an already-succeeded import, and it never gates the
Done button. Wired identically into both InventoryUploadWizard's and
GrnUploadWizard's ConfirmStep.tsx success branches.

PRD.md gained FR-3.5.12 (§3.5) documenting the batch endpoint and its trigger,
plus a "background execution deferred" note recording the explicit choice to
keep this synchronous/blocking (one LLM call per task, sequentially, inside one
request) rather than building queue/background-worker infra now — same
reasoning as §3.13's 3-way-match deferral: build it when a real workload needs
it, not on speculation.

Verification: 245/245 backend tests pass (up from 241; 4 new tests in
test_putaway_planner_agent.py covering the IS NULL filter, tenant scoping, a
no-op batch, and — the one that actually exercises the MissingGreenlet hazard
above — a failing task sandwiched between two good ones via a real empty-
warehouse code path, not a stubbed exception, asserting both good results
survive the failing task's rollback). npx tsc --noEmit clean (0 errors). Not yet
done: a live browser walkthrough of an actual upload driving this handoff end to
end against a running DataHub instance.
```

## Log-51
```
feat: add Dashboard landing page — four-tile operational summary, replaces
Floor Layout as the post-login destination

Dashboard was a BlankPage placeholder since Log-2. Implemented via a written
brief handed to Claude Code CLI after a design-decision round (tile scope,
agent-activity representation, tile click-through behavior, and whether
Dashboard should become the landing page were all settled as explicit
either/or choices first, not left to inference) — reviewed and verified after
the fact rather than built directly in this session.

New backend: one read-only aggregation endpoint, GET /dashboard/summary
(app_nwms_dashboard_{schema,service,router}.py), no new table, following the
Audit Trail feature's precedent exactly — DashboardService owns no
transaction, every query is tenant-scoped, and the whole summary is a handful
of round trips rather than a per-tile fan-out from the frontend. Four
sections:

- Inventory Health (total SKU count, count below reorder point) — the
  low-stock query outer-joins Inventory onto Product with the tenant filter
  inside the ON clause rather than a WHERE, specifically so a SKU with zero
  inventory rows (the single most under-stocked case there is) doesn't get
  silently dropped from either count the way an inner join would drop it.
- Order Funnel (pending/picking/packed/shipped counts) — cancelled orders are
  deliberately excluded from all four buckets rather than folded into one,
  since an order that was called off never moved through the funnel and
  counting it anywhere would overstate that stage's real throughput.
- Agent Activity Snapshot — one entry per agent, computed from current
  Postgres state only, no DataHub read (Dashboard loads on every login; a
  metadata-index lag would show a stale or empty answer with no way for the
  viewer to tell — same reasoning Audit Trail already established). Display
  names are imported from app_nwms_audit_trail_service.py's existing
  DATA_ENGINEER/PUTAWAY_PLANNER/MARKET_TREND_ANALYST/WAREHOUSE_OPTIMIZATION
  constants rather than re-spelled, so the two features can't drift apart on
  what an agent is called. Data Engineer's activity spans two separate tables
  (data_import_job, grn_import_job) with no shared key, so its "last active"
  timestamp is the max of two independent per-table queries combined in
  Python, not one SQL query.
- Inventory Value (sum of on-hand quantity × unit cost).

New frontend: DashboardView.tsx, four tiles in a responsive grid using the
app's existing ad hoc card convention (no Card primitive exists in this
codebase) — Inventory Health, Order Funnel, and Inventory Value stay visually
plain, while the Agent Activity tile carries the violet/Sparkles "an AI agent
did this" language already established by AgentActivityIndicator and the
Audit Trail journey diagram, so the color keeps meaning something rather than
decorating every tile. Every tile (and every individual agent row within the
Agent Activity tile) is a Link, not a static number — clicking navigates to
the relevant plain page (Inventory Health/Value and the first two agents →
/goods-allocation; Order Funnel and the last two agents → /fulfillment or
/market-trends respectively), deliberately unfiltered since none of those
pages have URL-addressable tab/filter state yet and building that was
explicitly scoped out. Uses the shared LoadingState component while the
summary loads rather than rendering blank, matching the fix just applied to
every other listing page in this app.

Landing-page change: both router.push("/floor-layout") calls in
auth-provider.tsx (the already-authenticated-on-"/" redirect and the one
inside login()) now point at "/dashboard". NAV_ITEMS was left untouched —
Dashboard was already first in that list.

Verification: 265/265 backend tests pass (up from 259; 6 new tests in
test_dashboard_service.py covering an empty tenant, the outer-join low-stock
edge cases — including a product exactly at its reorder point, which must NOT
count as low stock, and one with quantity split across two inventory rows
summed before the comparison — cancelled-order exclusion, a fully populated
tenant with cross-table max verification for the Data Engineer snapshot,
tenant isolation, and the unauthenticated-401 case). npx tsc --noEmit clean.
Live-verified against a real seeded tenant, not just read off the diff: all
four tiles rendered real numbers matching known ground truth from earlier in
this session (5 SKUs, 0 low-stock, 19 shipped orders, $9,133.75 inventory
value, "No imports yet" for Data Engineer since this tenant's data was seeded
directly via ORM rather than through the CSV/GRN wizards, 5 SKUs classified,
no reslot activity — every one of these independently cross-checked against
prior turns in this same session rather than taken on faith); confirmed the
Order Funnel tile navigates to /fulfillment; confirmed visiting "/" while
authenticated now lands on /dashboard instead of /floor-layout. Not yet done:
clicking through every remaining tile and agent row individually, and a live
check of the error-state branch (DashboardView's fetch-failure path was read,
not triggered).
```

## Log-52
```
feat: add per-SKU Audit Trail — in-app, DataHub-narrated journey diagram
across all four agents

Section 3.14's Phase 2 (in-app), shipped directly instead of the Phase 1
deep-link-to-DataHub plan that predated it — DataHub's own UI has no
single-screen "everything that happened to this SKU" view, so a deep link
would have meant judges bouncing between DataHub entity pages to reconstruct
the story by hand. This is the closed-loop payoff beat: one screen, one SKU,
every agent's touch labeled with which agent did it and why.

New backend: GET /audit-trail/{sku} (app_nwms_audit_trail_{schema,router}.py,
AuditTrailService in app_nwms_audit_trail_service.py). Postgres-only, same
precedent as Dashboard (Log-51) and for the same reason — polling DataHub
live for a demo-critical page risks showing a stale or empty answer during
search-index lag with no way for the viewer to tell it's lag and not a real
gap. Six event-building methods walk one product through onboarded → received
→ putaway → shipped → classified → reslot, each independently queried and
each falling back to a fixed placeholder label (_PLACEHOLDERS) when that
stage hasn't been reached yet — every journey renders the same six-stage
shape regardless of how far along the SKU actually is, which is the point:
it should read as "here is the loop, and here is where this SKU sits in it,"
not a truncated list of only what happened. Every event that was actually an
agent's doing carries an agent name (DATA_ENGINEER / PUTAWAY_PLANNER /
MARKET_TREND_ANALYST / WAREHOUSE_OPTIMIZATION — the same constants Log-51's
Dashboard imports, so the two features can't drift on what an agent is
called) and a datahub_note describing what got written to DataHub for that
step, without the app actually reading DataHub live to produce it. Reslot
activity splits into two groups per task — reslot_flagged and (only if the
task reached "completed") reslot_resolved — so a flag/resolve cycle reads as
two distinct beats rather than one ambiguous one.

New frontend: /audit-trail page, AuditTrailView.tsx (SKU search, defaults to
the top-selling SKU via the existing GET /products/top-selling), and
JourneyDiagram.tsx. Added as its own top-level NAV_ITEMS entry rather than
folded into Market Trends, on the reasoning that it's the demo's closing beat
and deserves to be found on its own, not buried in a tab.

Two follow-up passes on the same feature, both from live user feedback while
rehearsing the demo flow, not from an initial spec:

1. Rollup for repeated events. A SKU shipped in many orders was rendering one
   card per shipment, pushing the two AI-agent cards (Classified, Reslot) off
   the right edge of the screen — exactly the cards the demo most needs
   visible. groupEvents() now buckets consecutive-in-type events by a new
   `group` field on AuditTrailEvent (not just `stage`, so reslot's two
   sub-groups stay distinct) into one GroupCard per bucket ("Shipped ×4"),
   expandable in place via a chevron toggle to see every individual event.
   Deliberately scoped to full history rendered as grouped nodes rather than
   a windowed/paginated history — a real multi-cycle-reslot SKU could
   eventually make even the grouped row scroll, but that's a problem for
   whenever it actually shows up, not one to solve preemptively before a
   demo that only needs to show one clean end-to-end run.
2. Expandable rationale on the two AI-agent cards. Classified and Reslot
   render their `detail` (the agent's actual written rationale) clipped to
   two lines by default — enough to read as "the agent said something
   substantive here," but not enough to show a judge the reasoning itself.
   SingleCard now makes exactly those two stages (EXPANDABLE_STAGES) clickable
   to unclip the full rationale text in place, reusing the same chevron
   pattern GroupCard already established rather than inventing a second
   interaction.

Verification: npx tsc --noEmit clean on both passes. No dedicated backend
test file exists for AuditTrailService — it was verified live against a real
seeded tenant (top-selling-SKU default, full six-stage render, DataHub-note
copy) rather than under pytest, which is a real gap worth closing before
relying on this page's correctness for anything past this hackathon's demo.
```