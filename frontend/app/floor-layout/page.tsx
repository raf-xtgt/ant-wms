"use client";

import { useState } from "react";
import WarehouseList from "@/components/WarehouseList";
import WarehouseForm from "@/components/WarehouseForm";
import WarehouseLayoutEditor from "@/components/WarehouseLayoutEditor";
import { warehouseService } from "@/lib/api/service/app_nwms_warehouse_service";
import type { WarehouseResponse, WhFloorResponse } from "@/lib/api/model";
import { Warehouse, PanelLeftOpen, PanelLeftClose } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export default function FloorLayoutPage() {
  const [selectedWarehouse, setSelectedWarehouse] = useState<WarehouseResponse | null>(null);
  const [selectedFloor, setSelectedFloor] = useState<WhFloorResponse | null>(null);
  const [activeFormWarehouse, setActiveFormWarehouse] = useState<WarehouseResponse | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [refreshListTrigger, setRefreshListTrigger] = useState(0);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);

  const handleSelectFloor = (floor: WhFloorResponse) => {
    setSelectedFloor(floor);
    setShowForm(false);
    // Auto-collapse the sidebar when a floor is selected
    setSidebarCollapsed(true);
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
      {/* Sidebar Explorer — collapsible */}
      <div
        className={cn(
          "shrink-0 h-full border-r border-border bg-card transition-[width] duration-200 ease-in-out overflow-hidden",
          sidebarCollapsed ? "w-0 border-r-0" : "w-80"
        )}
      >
        <div className="w-80 h-full">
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
      </div>

      {/* Main Workspace */}
      <div className="flex-1 h-full min-w-0 bg-neutral-950/20 relative">
        {/* Toggle sidebar button */}
        <Button
          variant="ghost"
          size="icon"
          className="absolute top-3 left-3 z-20 size-8 text-muted-foreground hover:text-foreground"
          onClick={() => setSidebarCollapsed((v) => !v)}
          title={sidebarCollapsed ? "Show Warehouse Explorer" : "Hide Warehouse Explorer"}
        >
          {sidebarCollapsed ? <PanelLeftOpen className="size-4" /> : <PanelLeftClose className="size-4" />}
        </Button>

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
