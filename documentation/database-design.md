# Revised Multi-Tenant Database Table Design for Ant-WMS

This document outlines the revised proposed multi-tenant relational database schema in Postgres for **Ant-WMS**. 

## User Review Required

### Key Schema Revisions:
1. **Warehouse Floor Management (`app_nwms_wh_floor`)**: We added a dedicated floor table referencing `app_nwms_warehouse` and `app_nwms_tenant`, containing coordinates configuration (`grid_width`, `grid_height` as `BIGINT`) and `floor_code` based on the design screenshot.
2. **Layout Nodes & Location Renaming**:
   - `app_nwms_warehouse_asset` has been renamed to `app_nwms_wh_layout_node` to reflect that each asset represents a structural node on a warehouse floor.
   - `app_nwms_warehouse_location` has been renamed to `app_nwms_wh_layout_node_location` (referencing `layout_node_guid` instead of `asset_guid`).
3. **Data Type Promotion to `BIGINT`**: All integer inputs, counts, coordinates, sequences, and quantities across all tables have been updated from `INT` to `BIGINT` to prevent overflow and ensure compatibility with large numeric ids and inventory amounts.
4. **User-Tenant Links (`app_nwms_user_tenant_link`)**: The membership table has been renamed and updated with a dedicated primary key (`guid UUID`), roles, timestamps, and status fields as shown in the screenshot.
5. **Tenant Identification**: Added a `code VARCHAR(100)` field to the `app_nwms_tenant` table to facilitate easier tenant identification/lookup.

---

## Proposed Changes

We introduce the revised Postgres SQL schema setup.

### Schema Blueprint

#### [NEW] [schema.sql](file:///home/rafxtgt/Documents/work/hackathons/datahub-agent/schema.sql)

```sql
-- ============================================================================
-- 1. IDENTITY & TENANT MANAGEMENT
-- ============================================================================

-- Provided user schema (DO NOT MODIFY)
CREATE TABLE IF NOT EXISTS app_nwms_user (
    guid UUID PRIMARY KEY,
    email VARCHAR(255),
    phone VARCHAR(50),
    created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    status VARCHAR(50)
);
CREATE INDEX IF NOT EXISTS idx_app_nwms_user_email ON app_nwms_user USING BTREE (email);
CREATE INDEX IF NOT EXISTS idx_app_nwms_user_phone ON app_nwms_user USING BTREE (phone);
CREATE INDEX IF NOT EXISTS idx_app_nwms_user_status ON app_nwms_user USING BTREE (status);
CREATE INDEX IF NOT EXISTS idx_app_nwms_user_created_date ON app_nwms_user USING BTREE (created_date);

-- Tenant table
CREATE TABLE IF NOT EXISTS app_nwms_tenant (
    guid UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    code VARCHAR(100) UNIQUE NOT NULL, -- Added tenant lookup code
    name VARCHAR(255) NOT NULL,
    domain_name VARCHAR(255),
    created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    status VARCHAR(50) DEFAULT 'active'
);
CREATE INDEX IF NOT EXISTS idx_app_nwms_tenant_status ON app_nwms_tenant(status);

-- Tenant Memberships linking users to tenants
CREATE TABLE IF NOT EXISTS app_nwms_user_tenant_link (
    guid UUID PRIMARY KEY DEFAULT gen_random_uuid(), -- Dedicated GUID PK
    user_guid UUID NOT NULL REFERENCES app_nwms_user(guid) ON DELETE CASCADE,
    tenant_guid UUID NOT NULL REFERENCES app_nwms_tenant(guid) ON DELETE CASCADE,
    role VARCHAR(50) NOT NULL DEFAULT 'viewer', -- 'owner', 'manager', 'picker', 'viewer'
    created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    status VARCHAR(50) DEFAULT 'active'
);
CREATE INDEX IF NOT EXISTS idx_user_tenant_link_user ON app_nwms_user_tenant_link(user_guid);
CREATE INDEX IF NOT EXISTS idx_user_tenant_link_tenant ON app_nwms_user_tenant_link(tenant_guid);


-- ============================================================================
-- 2. WAREHOUSE FLOOR & LAYOUT
-- ============================================================================

-- Warehouse details
CREATE TABLE IF NOT EXISTS app_nwms_warehouse (
    guid UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_guid UUID NOT NULL REFERENCES app_nwms_tenant(guid) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    address TEXT,
    created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    status VARCHAR(50) DEFAULT 'active'
);
CREATE INDEX IF NOT EXISTS idx_warehouse_tenant ON app_nwms_warehouse(tenant_guid);

-- Warehouse Floors (Supports 1-to-many floors per warehouse)
CREATE TABLE IF NOT EXISTS app_nwms_wh_floor (
    guid UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    wh_guid UUID NOT NULL REFERENCES app_nwms_warehouse(guid) ON DELETE CASCADE,
    tenant_guid UUID NOT NULL REFERENCES app_nwms_tenant(guid) ON DELETE CASCADE,
    floor_code VARCHAR(100) NOT NULL,
    created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    status VARCHAR(50) DEFAULT 'active',
    grid_width BIGINT NOT NULL DEFAULT 60, -- Promoted to BIGINT
    grid_height BIGINT NOT NULL DEFAULT 40 -- Promoted to BIGINT
);
CREATE INDEX IF NOT EXISTS idx_wh_floor_warehouse ON app_nwms_wh_floor(wh_guid);
CREATE UNIQUE INDEX IF NOT EXISTS idx_wh_floor_code ON app_nwms_wh_floor(wh_guid, floor_code);

-- Floor layout nodes (racks, shelves, zones, etc.)
CREATE TABLE IF NOT EXISTS app_nwms_wh_layout_node (
    guid UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_guid UUID NOT NULL REFERENCES app_nwms_tenant(guid) ON DELETE CASCADE,
    warehouse_guid UUID NOT NULL REFERENCES app_nwms_warehouse(guid) ON DELETE CASCADE,
    floor_guid UUID NOT NULL REFERENCES app_nwms_wh_floor(guid) ON DELETE CASCADE,
    category VARCHAR(50) NOT NULL, -- 'storage' or 'zone'
    type VARCHAR(50) NOT NULL, -- 'rack', 'shelf', 'pallet', 'receiving', 'shipping' etc.
    name VARCHAR(255) NOT NULL,
    x BIGINT NOT NULL, -- Promoted to BIGINT
    y BIGINT NOT NULL, -- Promoted to BIGINT
    w BIGINT NOT NULL, -- Promoted to BIGINT
    h BIGINT NOT NULL, -- Promoted to BIGINT
    row_code VARCHAR(50), -- RASB row code e.g. 'A'
    aisle_code VARCHAR(50), -- RASB aisle code e.g. '01'
    shelves_count BIGINT, -- Promoted to BIGINT
    bins_per_shelf BIGINT, -- Promoted to BIGINT
    created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_layout_node_floor ON app_nwms_wh_layout_node(floor_guid);

-- Specific generated storage locations (A-01-01-01, etc.)
CREATE TABLE IF NOT EXISTS app_nwms_wh_layout_node_location (
    guid UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_guid UUID NOT NULL REFERENCES app_nwms_tenant(guid) ON DELETE CASCADE,
    layout_node_guid UUID NOT NULL REFERENCES app_nwms_wh_layout_node(guid) ON DELETE CASCADE,
    location_code VARCHAR(100) NOT NULL, -- Row-Aisle-Shelf-Bin
    row_code VARCHAR(50) NOT NULL,
    aisle_code VARCHAR(50) NOT NULL,
    shelf_number BIGINT NOT NULL, -- Promoted to BIGINT
    bin_number BIGINT NOT NULL, -- Promoted to BIGINT
    qr_code_token VARCHAR(255) UNIQUE NOT NULL,
    status VARCHAR(50) DEFAULT 'active',
    created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_location_code_tenant ON app_nwms_wh_layout_node_location(tenant_guid, location_code);
CREATE INDEX IF NOT EXISTS idx_location_node ON app_nwms_wh_layout_node_location(layout_node_guid);


-- ============================================================================
-- 3. PRODUCTS & INVENTORY
-- ============================================================================

-- Product / SKU definition
CREATE TABLE IF NOT EXISTS app_nwms_product (
    guid UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_guid UUID NOT NULL REFERENCES app_nwms_tenant(guid) ON DELETE CASCADE,
    sku VARCHAR(255) NOT NULL,
    name VARCHAR(255) NOT NULL,
    description TEXT,
    unit_cost NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
    category VARCHAR(255),
    reorder_point BIGINT NOT NULL DEFAULT 10, -- Promoted to BIGINT
    demand_classification VARCHAR(50) DEFAULT 'stable-demand', -- trending-up, declining-demand, stable-demand
    demand_rationale TEXT,
    last_analysis_date TIMESTAMP,
    created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_product_sku_tenant ON app_nwms_product(tenant_guid, sku);

-- Inventory Batches (expiration and manufacturing logs)
CREATE TABLE IF NOT EXISTS app_nwms_inventory_batch (
    guid UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_guid UUID NOT NULL REFERENCES app_nwms_tenant(guid) ON DELETE CASCADE,
    product_guid UUID NOT NULL REFERENCES app_nwms_product(guid) ON DELETE CASCADE,
    batch_number VARCHAR(100) NOT NULL,
    expiration_date TIMESTAMP,
    manufactured_date TIMESTAMP,
    created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_batch_number_tenant ON app_nwms_inventory_batch(tenant_guid, batch_number);

-- On-hand stock count by location & optional batch
CREATE TABLE IF NOT EXISTS app_nwms_inventory (
    guid UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_guid UUID NOT NULL REFERENCES app_nwms_tenant(guid) ON DELETE CASCADE,
    product_guid UUID NOT NULL REFERENCES app_nwms_product(guid) ON DELETE CASCADE,
    batch_guid UUID REFERENCES app_nwms_inventory_batch(guid) ON DELETE SET NULL,
    layout_node_location_guid UUID REFERENCES app_nwms_wh_layout_node_location(guid) ON DELETE SET NULL,
    quantity_on_hand BIGINT NOT NULL DEFAULT 0 CHECK (quantity_on_hand >= 0), -- Promoted to BIGINT
    last_movement_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_inventory_location ON app_nwms_inventory(layout_node_location_guid);
CREATE INDEX IF NOT EXISTS idx_inventory_product ON app_nwms_inventory(product_guid);


-- ============================================================================
-- 4. GOODS ALLOCATION (INBOUND & GRN)
-- ============================================================================

-- Goods Received Note (GRN) uploads
CREATE TABLE IF NOT EXISTS app_nwms_grn (
    guid UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_guid UUID NOT NULL REFERENCES app_nwms_tenant(guid) ON DELETE CASCADE,
    grn_number VARCHAR(100) NOT NULL,
    uploaded_by UUID REFERENCES app_nwms_user(guid) ON DELETE SET NULL,
    status VARCHAR(50) DEFAULT 'uploaded', -- 'uploaded', 'allocated', 'partially_stored', 'completed'
    created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_grn_number_tenant ON app_nwms_grn(tenant_guid, grn_number);

-- GRN items (lines to be placed)
CREATE TABLE IF NOT EXISTS app_nwms_grn_item (
    guid UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_guid UUID NOT NULL REFERENCES app_nwms_tenant(guid) ON DELETE CASCADE,
    grn_guid UUID NOT NULL REFERENCES app_nwms_grn(guid) ON DELETE CASCADE,
    product_guid UUID NOT NULL REFERENCES app_nwms_product(guid) ON DELETE CASCADE,
    batch_number VARCHAR(100),
    expiration_date TIMESTAMP,
    quantity_received BIGINT NOT NULL DEFAULT 0 CHECK (quantity_received > 0), -- Promoted to BIGINT
    quantity_stored BIGINT NOT NULL DEFAULT 0 CHECK (quantity_stored >= 0), -- Promoted to BIGINT
    target_location_guid UUID REFERENCES app_nwms_wh_layout_node_location(guid) ON DELETE SET NULL,
    ai_confidence NUMERIC(5, 2),
    ai_allocation_rationale TEXT,
    created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_grn_item_parent ON app_nwms_grn_item(grn_guid);


-- ============================================================================
-- 5. ORDER FULFILLMENT (OUTBOUND)
-- ============================================================================

-- Outbound orders
CREATE TABLE IF NOT EXISTS app_nwms_order (
    guid UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_guid UUID NOT NULL REFERENCES app_nwms_tenant(guid) ON DELETE CASCADE,
    order_number VARCHAR(100) NOT NULL,
    channel VARCHAR(100),
    status VARCHAR(50) DEFAULT 'pending',
    order_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_order_number_tenant ON app_nwms_order(tenant_guid, order_number);

-- Order item lines
CREATE TABLE IF NOT EXISTS app_nwms_order_item (
    guid UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_guid UUID NOT NULL REFERENCES app_nwms_tenant(guid) ON DELETE CASCADE,
    order_guid UUID NOT NULL REFERENCES app_nwms_order(guid) ON DELETE CASCADE,
    product_guid UUID NOT NULL REFERENCES app_nwms_product(guid) ON DELETE CASCADE,
    quantity_requested BIGINT NOT NULL DEFAULT 0 CHECK (quantity_requested > 0), -- Promoted to BIGINT
    quantity_picked BIGINT NOT NULL DEFAULT 0 CHECK (quantity_picked >= 0), -- Promoted to BIGINT
    created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_order_item_parent ON app_nwms_order_item(order_guid);

-- Picking Route (Collection report path)
CREATE TABLE IF NOT EXISTS app_nwms_picking_route (
    guid UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_guid UUID NOT NULL REFERENCES app_nwms_tenant(guid) ON DELETE CASCADE,
    order_guid UUID NOT NULL REFERENCES app_nwms_order(guid) ON DELETE CASCADE,
    assigned_user_guid UUID REFERENCES app_nwms_user(guid) ON DELETE SET NULL,
    status VARCHAR(50) DEFAULT 'generated',
    optimized_path_json JSONB,
    created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_picking_route_order ON app_nwms_picking_route(order_guid);

-- Step-by-step picking movements
CREATE TABLE IF NOT EXISTS app_nwms_picking_step (
    guid UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_guid UUID NOT NULL REFERENCES app_nwms_tenant(guid) ON DELETE CASCADE,
    route_guid UUID NOT NULL REFERENCES app_nwms_picking_route(guid) ON DELETE CASCADE,
    step_sequence BIGINT NOT NULL, -- Promoted to BIGINT
    product_guid UUID NOT NULL REFERENCES app_nwms_product(guid) ON DELETE CASCADE,
    location_guid UUID NOT NULL REFERENCES app_nwms_wh_layout_node_location(guid) ON DELETE CASCADE,
    quantity_to_pick BIGINT NOT NULL CHECK (quantity_to_pick > 0), -- Promoted to BIGINT
    quantity_actually_picked BIGINT DEFAULT 0 CHECK (quantity_actually_picked >= 0), -- Promoted to BIGINT
    status VARCHAR(50) DEFAULT 'pending',
    created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_picking_step_route ON app_nwms_picking_step(route_guid);


-- ============================================================================
-- 6. AGENT ACTIVITY LOGS & TASKS
-- ============================================================================

-- Data Engineer Uploads & Mapping metadata (Agent 1)
CREATE TABLE IF NOT EXISTS app_nwms_data_import_job (
    guid UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_guid UUID NOT NULL REFERENCES app_nwms_tenant(guid) ON DELETE CASCADE,
    uploaded_by UUID REFERENCES app_nwms_user(guid) ON DELETE SET NULL,
    filename VARCHAR(255) NOT NULL,
    raw_dataset_urn VARCHAR(255),
    status VARCHAR(50) DEFAULT 'uploaded',
    mapping_json JSONB,
    validation_findings JSONB,
    generated_script_path VARCHAR(255),
    process_urn VARCHAR(255),
    created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_data_import_tenant ON app_nwms_data_import_job(tenant_guid);

-- Relocation & Shuffling Tasks (Agent 3)
CREATE TABLE IF NOT EXISTS app_nwms_shuffle_task (
    guid UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_guid UUID NOT NULL REFERENCES app_nwms_tenant(guid) ON DELETE CASCADE,
    warehouse_guid UUID NOT NULL REFERENCES app_nwms_warehouse(guid) ON DELETE CASCADE,
    product_guid UUID NOT NULL REFERENCES app_nwms_product(guid) ON DELETE CASCADE,
    batch_guid UUID REFERENCES app_nwms_inventory_batch(guid) ON DELETE SET NULL,
    from_location_guid UUID NOT NULL REFERENCES app_nwms_wh_layout_node_location(guid) ON DELETE CASCADE,
    to_location_guid UUID NOT NULL REFERENCES app_nwms_wh_layout_node_location(guid) ON DELETE CASCADE,
    quantity BIGINT NOT NULL CHECK (quantity > 0), -- Promoted to BIGINT
    reason TEXT,
    priority VARCHAR(50) DEFAULT 'medium',
    status VARCHAR(50) DEFAULT 'pending',
    assigned_user_guid UUID REFERENCES app_nwms_user(guid) ON DELETE SET NULL,
    created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_shuffle_warehouse ON app_nwms_shuffle_task(warehouse_guid);
```

---

## Verification Plan

### Automated Tests
- Test database schema initialization locally:
  ```bash
  psql -d test_wms -f schema.sql
  ```

### Manual Verification
- Verify foreign keys mapping layout nodes and floor entries.
- Ensure all integers are mapped to PG `BIGINT` correctly.
- Review index distribution for high performance querying.
