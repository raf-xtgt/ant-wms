"use client"

import { useEffect, useState } from "react"
import {
  warehouseService,
  whFloorService,
  whLayoutNodeLocationService,
  putawayTaskService,
} from "@/lib/api/service"
import type {
  WarehouseResponse,
  WhFloorResponse,
  WhLayoutNodeLocationResponse,
  PutawayTaskResponse,
} from "@/lib/api/model"
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

interface AssignLocationModalProps {
  task: PutawayTaskResponse
  onClose: () => void
  onAssigned: () => void
}

export function AssignLocationModal({ task, onClose, onAssigned }: AssignLocationModalProps) {
  const [warehouses, setWarehouses] = useState<WarehouseResponse[]>([])
  const [floors, setFloors] = useState<WhFloorResponse[]>([])
  const [locations, setLocations] = useState<WhLayoutNodeLocationResponse[]>([])

  const [selectedWarehouse, setSelectedWarehouse] = useState(task.warehouse_guid)
  const [selectedFloor, setSelectedFloor] = useState("")
  const [selectedLocation, setSelectedLocation] = useState(task.suggested_location_guid ?? "")
  const [locationSearch, setLocationSearch] = useState("")

  const [loadingFloors, setLoadingFloors] = useState(false)
  const [loadingLocations, setLoadingLocations] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    warehouseService
      .list()
      .then(setWarehouses)
      .catch((err) => console.error(err))
  }, [])

  useEffect(() => {
    if (!selectedWarehouse) {
      setFloors([])
      return
    }
    setLoadingFloors(true)
    whFloorService
      .list({ wh_guid: selectedWarehouse })
      .then(setFloors)
      .catch((err) => console.error(err))
      .finally(() => setLoadingFloors(false))
  }, [selectedWarehouse])

  useEffect(() => {
    if (!selectedWarehouse) {
      setLocations([])
      return
    }
    setLoadingLocations(true)
    const timeout = setTimeout(() => {
      whLayoutNodeLocationService
        .list({
          warehouse_guid: selectedWarehouse,
          floor_guid: selectedFloor || undefined,
          search: locationSearch || undefined,
          status: "active",
          limit: 100,
        })
        .then(setLocations)
        .catch((err) => console.error(err))
        .finally(() => setLoadingLocations(false))
    }, 250)
    return () => clearTimeout(timeout)
  }, [selectedWarehouse, selectedFloor, locationSearch])

  const handleSubmit = async () => {
    if (!selectedLocation) {
      setError("Please select a location")
      return
    }
    setSaving(true)
    setError(null)
    try {
      await putawayTaskService.update(task.guid, {
        suggested_location_guid: selectedLocation,
        status: "allocated",
      })
      onAssigned()
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to assign location")
    } finally {
      setSaving(false)
    }
  }

  return (
    <Dialog open onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="max-w-md max-h-[85vh] flex flex-col">
        <DialogHeader>
          <DialogTitle>Assign Location</DialogTitle>
        </DialogHeader>

        <div className="flex-1 overflow-y-auto space-y-4">
        <p className="text-sm text-muted-foreground">Quantity to place: {task.quantity}</p>

        <div className="space-y-1.5">
          <Label htmlFor="assign-warehouse">Warehouse</Label>
          <Select
            value={selectedWarehouse}
            onValueChange={(value) => {
              setSelectedWarehouse(value)
              setSelectedFloor("")
              setSelectedLocation("")
            }}
          >
            <SelectTrigger id="assign-warehouse" className="w-full">
              <SelectValue placeholder="Select a warehouse" />
            </SelectTrigger>
            <SelectContent>
              {warehouses.map((warehouse) => (
                <SelectItem key={warehouse.guid} value={warehouse.guid}>
                  {warehouse.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="assign-floor">Floor</Label>
          <Select
            value={selectedFloor}
            onValueChange={(value) => {
              setSelectedFloor(value)
              setSelectedLocation("")
            }}
            disabled={!selectedWarehouse || loadingFloors}
          >
            <SelectTrigger id="assign-floor" className="w-full">
              <SelectValue placeholder={loadingFloors ? "Loading..." : "Select a floor"} />
            </SelectTrigger>
            <SelectContent>
              {floors.map((floor) => (
                <SelectItem key={floor.guid} value={floor.guid}>
                  {floor.floor_code}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="assign-location-search">Location</Label>
          <Input
            id="assign-location-search"
            value={locationSearch}
            onChange={(e) => setLocationSearch(e.target.value)}
            placeholder="Search by location code..."
            disabled={!selectedWarehouse}
          />
          <Select
            value={selectedLocation}
            onValueChange={setSelectedLocation}
            disabled={!selectedWarehouse}
          >
            <SelectTrigger className="w-full">
              <SelectValue placeholder={loadingLocations ? "Loading..." : "Select a location"} />
            </SelectTrigger>
            <SelectContent>
              {locations.map((location) => (
                <SelectItem key={location.guid} value={location.guid}>
                  {location.display_label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <p className="text-xs text-muted-foreground">
          Selecting a location sets status to &quot;Pending Placement&quot; until physically confirmed
          on the floor.
        </p>

        {error && (
          <div className="rounded-md border border-destructive/20 bg-destructive/10 p-3 text-sm text-destructive">
            {error}
          </div>
        )}
        </div>

        <DialogFooter>
          <Button variant="outline" size="sm" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button size="sm" onClick={handleSubmit} disabled={saving}>
            {saving ? "Assigning..." : "Assign"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
