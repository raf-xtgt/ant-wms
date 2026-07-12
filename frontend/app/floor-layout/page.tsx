"use client";

import { useState } from "react";
import WarehouseList from "@/components/WarehouseList";
import WarehouseForm from "@/components/WarehouseForm";
import WarehouseLayoutEditor from "@/components/WarehouseLayoutEditor";
import { warehouseService } from "@/lib/api/service/app_nwms_warehouse_service";
import type { WarehouseResponse, WhFloorResponse } from "@/lib/api/model";
import { Warehouse, Layers } from "lucide-react";

export default function FloorLayoutPage() {
  const [selectedWarehouse, setSelectedWarehouse] = useState<WarehouseResponse | null>(null);
  const [selectedFloor, setSelectedFloor] = useState<WhFloorResponse | null>(null);
  const [activeFormWarehouse, setActiveFormWarehouse] = useState<WarehouseResponse | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [refreshListTrigger, setRefreshListTrigger] = useState(0);

  const handleSelectFloor = (floor: WhFloorResponse) => {
    setSelectedFloor(floor);
    setShowForm(false);
  };

  const handleSelectWarehouse = (wh: WarehouseResponse) => {
    setSelectedWarehouse(wh);
  };

  const handleAddWarehouseClick = () => {
    setActiveFormWarehouse(null);
    setSelectedFloor(null);
    setShowForm(true);
  };

  const handleEditWarehouseClick = (wh: WarehouseResponse) => {
    setActiveFormWarehouse(wh);
    setSelectedFloor(null);
    setShowForm(true);
  };

  const handleSaveWarehouse = async (data: { name: string; address: string | null }) => {
    try {
      if (activeFormWarehouse) {
        await warehouseService.update(activeFormWarehouse.guid, data);
      } else {
        await warehouseService.create(data);
      }
      setShowForm(false);
      setActiveFormWarehouse(null);
      setRefreshListTrigger((prev) => prev + 1);
    } catch (err) {
      console.error("Failed to save warehouse", err);
      throw err;
    }
  };

  const handleCancelForm = () => {
    setShowForm(false);
    setActiveFormWarehouse(null);
  };

  return (
    <div className="flex h-full w-full bg-background overflow-hidden">
      {/* Sidebar Explorer */}
      <div className="w-80 shrink-0 h-full border-r border-border bg-card">
        <WarehouseList
          selectedWarehouseGuid={selectedWarehouse?.guid || null}
          selectedFloorGuid={selectedFloor?.guid || null}
          onSelectFloor={handleSelectFloor}
          onSelectWarehouse={handleSelectWarehouse}
          onAddWarehouse={handleAddWarehouseClick}
          onEditWarehouse={handleEditWarehouseClick}
          refreshTrigger={refreshListTrigger}
        />
      </div>

      {/* Main Workspace */}
      <div className="flex-1 h-full min-w-0 bg-neutral-950/20 relative">
        {selectedFloor ? (
          <WarehouseLayoutEditor
            floorGuid={selectedFloor.guid}
            warehouseGuid={selectedFloor.wh_guid}
            onClose={() => setSelectedFloor(null)}
          />
        ) : showForm ? (
          <WarehouseForm
            initialWarehouse={activeFormWarehouse}
            onSave={handleSaveWarehouse}
            onCancel={handleCancelForm}
          />
        ) : (
          <div className="flex h-full w-full flex-col justify-center items-center p-6 text-center">
            <div className="size-16 rounded-2xl bg-neutral-900 border border-neutral-800 flex items-center justify-center text-muted-foreground mb-4">
              <Warehouse className="size-7" />
            </div>
            <h2 className="text-lg font-semibold tracking-tight text-neutral-200">
              Warehouse Floor Designer
            </h2>
            <p className="text-sm text-neutral-400 max-w-sm mt-1.5 leading-normal">
              Select an existing floor on the left to customize its storage layout, or click the plus button to register a new warehouse.
            </p>
          </div>
        )}
      </div>
    </div>
  );
}
