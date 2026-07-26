"use client"

import { useEffect, useState } from "react"
import { putawayTaskService, whLayoutNodeLocationService } from "@/lib/api/service"
import type { PutawayTaskResponse, WhLayoutNodeLocationResponse } from "@/lib/api/model"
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

interface ConfirmPlacementModalProps {
  task: PutawayTaskResponse
  location: WhLayoutNodeLocationResponse | null
  onClose: () => void
  onConfirmed: () => void
}

export function ConfirmPlacementModal({
  task,
  location,
  onClose,
  onConfirmed,
}: ConfirmPlacementModalProps) {
  const [showOverride, setShowOverride] = useState(false)
  const [overrideSearch, setOverrideSearch] = useState("")
  const [overrideOptions, setOverrideOptions] = useState<WhLayoutNodeLocationResponse[]>([])
  const [overrideLocationGuid, setOverrideLocationGuid] = useState(task.suggested_location_guid ?? "")
  const [confirming, setConfirming] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!showOverride) return
    const timeout = setTimeout(() => {
      whLayoutNodeLocationService
        .list({
          warehouse_guid: task.warehouse_guid,
          search: overrideSearch || undefined,
          status: "active",
          limit: 50,
        })
        .then(setOverrideOptions)
        .catch((err) => console.error(err))
    }, 250)
    return () => clearTimeout(timeout)
  }, [showOverride, overrideSearch, task.warehouse_guid])

  const handleConfirm = async () => {
    setConfirming(true)
    setError(null)
    try {
      const overrideGuid =
        showOverride && overrideLocationGuid && overrideLocationGuid !== task.suggested_location_guid
          ? overrideLocationGuid
          : undefined
      await putawayTaskService.confirmPlacement(task.guid, overrideGuid)
      onConfirmed()
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to confirm placement")
      setConfirming(false)
    }
  }

  return (
    <Dialog open onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="max-w-sm">
        <DialogHeader>
          <DialogTitle>Confirm Placement</DialogTitle>
        </DialogHeader>

        <div className="space-y-1 text-sm">
          <p>
            Assigned location:{" "}
            <span className="font-medium text-foreground">{location?.location_code ?? "—"}</span>
          </p>
          <p>
            Quantity: <span className="font-medium text-foreground">{task.quantity}</span>
          </p>
        </div>

        <p className="text-sm text-muted-foreground">
          Confirm that this quantity has been physically placed at this location.
        </p>

        {!showOverride ? (
          <button
            type="button"
            onClick={() => setShowOverride(true)}
            className="text-left text-xs font-medium text-primary hover:underline"
          >
            It ended up somewhere else — change location
          </button>
        ) : (
          <div className="space-y-1.5">
            <Label htmlFor="confirm-location-override">Actual location</Label>
            <Input
              id="confirm-location-override"
              value={overrideSearch}
              onChange={(e) => setOverrideSearch(e.target.value)}
              placeholder="Search by location code..."
            />
            <Select value={overrideLocationGuid} onValueChange={setOverrideLocationGuid}>
              <SelectTrigger className="w-full">
                <SelectValue placeholder="Select a location" />
              </SelectTrigger>
              <SelectContent>
                {overrideOptions.map((option) => (
                  <SelectItem key={option.guid} value={option.guid}>
                    {option.location_code}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        )}

        {error && (
          <div className="rounded-md border border-destructive/20 bg-destructive/10 p-3 text-sm text-destructive">
            {error}
          </div>
        )}

        <DialogFooter>
          <Button variant="outline" size="sm" onClick={onClose} disabled={confirming}>
            Cancel
          </Button>
          <Button size="sm" onClick={handleConfirm} disabled={confirming}>
            {confirming ? "Confirming..." : "Confirm Placed"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
