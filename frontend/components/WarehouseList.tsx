"use client";

import { useEffect, useState, useCallback } from "react";
import { Plus, Edit2, Trash2, Layers, Warehouse, MapPin, Check, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { warehouseService } from "@/lib/api/service/app_nwms_warehouse_service";
import { whFloorService } from "@/lib/api/service/app_nwms_wh_floor_service";
import type { WarehouseResponse, WhFloorResponse } from "@/lib/api/model";

interface WarehouseListProps {
  selectedWarehouseGuid: string | null;
  selectedFloorGuid: string | null;
  onSelectFloor: (floor: WhFloorResponse) => void;
  onSelectWarehouse: (wh: WarehouseResponse) => void;
  onAddWarehouse: () => void;
  onEditWarehouse: (wh: WarehouseResponse) => void;
  refreshTrigger: number;
}

export default function WarehouseList({
  selectedWarehouseGuid,
  selectedFloorGuid,
  onSelectFloor,
  onSelectWarehouse,
  onAddWarehouse,
  onEditWarehouse,
  refreshTrigger,
}: WarehouseListProps) {
  const [warehouses, setWarehouses] = useState<WarehouseResponse[]>([]);
  const [floors, setFloors] = useState<WhFloorResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [addingFloorWhGuid, setAddingFloorWhGuid] = useState<string | null>(null);
  const [newFloorCode, setNewFloorCode] = useState("");

  const loadData = useCallback(async () => {
    try {
      setLoading(true);
      const whList = await warehouseService.list();
      const flList = await whFloorService.list();
      setWarehouses(whList);
      setFloors(flList);
    } catch (err) {
      console.error("Failed to load warehouses/floors", err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData, refreshTrigger]);

  const handleAddFloor = async (whGuid: string) => {
    if (!newFloorCode.trim()) return;
    try {
      const created = await whFloorService.create({
        floor_code: newFloorCode.trim(),
        wh_guid: whGuid,
        grid_width: 60,
        grid_height: 40,
      });
      setNewFloorCode("");
      setAddingFloorWhGuid(null);
      await loadData();
      onSelectFloor(created);
    } catch (err) {
      console.error("Failed to create floor", err);
    }
  };

  const handleDeleteFloor = async (e: React.MouseEvent, floorGuid: string) => {
    e.stopPropagation();
    if (!confirm("Are you sure you want to delete this floor and all its layout nodes?")) return;
    try {
      await whFloorService.delete(floorGuid);
      loadData();
    } catch (err) {
      console.error("Failed to delete floor", err);
    }
  };

  const handleDeleteWarehouse = async (e: React.MouseEvent, whGuid: string) => {
    e.stopPropagation();
    if (!confirm("Are you sure you want to delete this warehouse and all its floors?")) return;
    try {
      await warehouseService.delete(whGuid);
      loadData();
    } catch (err) {
      console.error("Failed to delete warehouse", err);
    }
  };

  if (loading && warehouses.length === 0) {
    return (
      <div className="flex h-full items-center justify-center p-4 text-sm text-muted-foreground">
        Loading Explorer...
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col bg-card border-r border-border text-card-foreground">
      {/* List Header */}
      <div className="flex h-14 items-center justify-between px-4 border-b border-border">
        <div className="flex items-center gap-2">
          <Warehouse className="size-4 text-primary" />
          <h2 className="text-sm font-semibold tracking-tight">Warehouse Explorer</h2>
        </div>
        <Button
          variant="ghost"
          size="icon"
          onClick={onAddWarehouse}
          className="size-8"
          title="Create New Warehouse"
        >
          <Plus className="size-4" />
        </Button>
      </div>

      {/* Warehouse Items */}
      <div className="flex-1 overflow-y-auto p-3 space-y-3">
        {warehouses.length === 0 ? (
          <div className="text-center py-8 px-4">
            <p className="text-xs text-muted-foreground mb-3">No warehouses registered yet.</p>
            <Button size="xs" onClick={onAddWarehouse} className="h-8 text-xs font-semibold">
              <Plus className="size-3.5 mr-1" /> Add Warehouse
            </Button>
          </div>
        ) : (
          warehouses.map((wh) => {
            const whFloors = floors.filter((f) => f.wh_guid === wh.guid);
            const isSelectedWh = selectedWarehouseGuid === wh.guid;

            return (
              <div
                key={wh.guid}
                className={`rounded-lg border p-3 transition-colors ${
                  isSelectedWh
                    ? "border-primary/40 bg-accent/20"
                    : "border-border hover:bg-muted/40"
                }`}
              >
                {/* Warehouse details */}
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0 flex-1">
                    <h3 className="font-semibold text-sm truncate">{wh.name}</h3>
                    {wh.address && (
                      <p className="text-xs text-muted-foreground flex items-center gap-1 mt-0.5 truncate">
                        <MapPin className="size-3 shrink-0" />
                        {wh.address}
                      </p>
                    )}
                  </div>
                  <div className="flex items-center gap-0.5 shrink-0 opacity-70 hover:opacity-100 transition-opacity">
                    <Button
                      variant="ghost"
                      size="icon"
                      className="size-7"
                      onClick={() => onEditWarehouse(wh)}
                      title="Edit Warehouse Details"
                    >
                      <Edit2 className="size-3" />
                    </Button>
                    <Button
                      variant="ghost"
                      size="icon"
                      className="size-7 hover:text-destructive hover:bg-destructive/10"
                      onClick={(e) => handleDeleteWarehouse(e, wh.guid)}
                      title="Delete Warehouse"
                    >
                      <Trash2 className="size-3" />
                    </Button>
                  </div>
                </div>

                {/* Floors header & list */}
                <div className="mt-3 pt-3 border-t border-border/60">
                  <div className="flex items-center justify-between mb-1.5">
                    <span className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground flex items-center gap-1">
                      <Layers className="size-3" /> Floors
                    </span>
                    {addingFloorWhGuid !== wh.guid && (
                      <Button
                        variant="link"
                        size="xs"
                        onClick={() => {
                          setAddingFloorWhGuid(wh.guid);
                          setNewFloorCode("");
                        }}
                        className="h-auto p-0 text-[10px] font-semibold text-primary"
                      >
                        + Add Floor
                      </Button>
                    )}
                  </div>

                  {/* Add Floor inline form */}
                  {addingFloorWhGuid === wh.guid && (
                    <div className="flex items-center gap-1.5 mb-2 p-1.5 rounded bg-muted/50 border border-border/40">
                      <Input
                        value={newFloorCode}
                        onChange={(e) => setNewFloorCode(e.target.value)}
                        placeholder="Floor code (e.g. F1)"
                        className="h-7 text-xs py-1 px-2 focus-visible:ring-1"
                        autoFocus
                        onKeyDown={(e) => {
                          if (e.key === "Enter") handleAddFloor(wh.guid);
                          if (e.key === "Escape") setAddingFloorWhGuid(null);
                        }}
                      />
                      <Button
                        variant="ghost"
                        size="icon"
                        className="size-7 shrink-0 text-emerald-600 hover:bg-emerald-500/10"
                        onClick={() => handleAddFloor(wh.guid)}
                      >
                        <Check className="size-3.5" />
                      </Button>
                      <Button
                        variant="ghost"
                        size="icon"
                        className="size-7 shrink-0 text-muted-foreground hover:bg-neutral-500/10"
                        onClick={() => setAddingFloorWhGuid(null)}
                      >
                        <X className="size-3.5" />
                      </Button>
                    </div>
                  )}

                  {/* Floor rows */}
                  <div className="space-y-1">
                    {whFloors.length === 0 ? (
                      <p className="text-[11px] text-muted-foreground italic px-1 py-0.5">
                        No floors added yet.
                      </p>
                    ) : (
                      whFloors.map((floor) => {
                        const isSelectedFloor = selectedFloorGuid === floor.guid;
                        return (
                          <div
                            key={floor.guid}
                            onClick={() => {
                              onSelectWarehouse(wh);
                              onSelectFloor(floor);
                            }}
                            className={`flex items-center justify-between rounded px-2 py-1 text-xs cursor-pointer select-none transition-colors ${
                              isSelectedFloor
                                ? "bg-primary/10 text-primary font-medium"
                                : "hover:bg-muted/70 text-neutral-300"
                            }`}
                          >
                            <span className="truncate">{floor.floor_code}</span>
                            <Button
                              variant="ghost"
                              size="icon"
                              className="size-5 opacity-0 group-hover:opacity-100 hover:text-destructive"
                              onClick={(e) => handleDeleteFloor(e, floor.guid)}
                              title="Delete Floor"
                            >
                              <Trash2 className="size-3" />
                            </Button>
                          </div>
                        );
                      })
                    )}
                  </div>
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
