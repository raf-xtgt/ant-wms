"use client"

import { useEffect, useRef, useState } from "react"
import { Sparkles } from "lucide-react"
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
  PutawayTaskBoardItem,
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
import {
  AgentActivityIndicator,
  useMinDuration,
} from "@/components/agents/AgentActivityIndicator"
import { AiFilledField } from "@/components/agents/AiFilledField"
import { AiRationaleHint } from "@/components/agents/AiRationaleHint"
import { NeedsReviewBadge } from "@/components/agents/NeedsReviewBadge"
import { REVIEW_CONFIDENCE } from "@/components/agents/constants"

interface AssignLocationModalProps {
  task: PutawayTaskBoardItem
  onClose: () => void
  onAssigned: () => void
  /**
   * Fired once the agent has persisted a suggestion, so the board can refetch.
   * Without it the caller's copy of the task keeps a null `ai_confidence` and
   * reopening this modal would re-run the agent over its own answer.
   */
  onSuggested?: () => void
}

/** The agent's answer, normalised out of whichever source it arrived from. */
interface ActiveSuggestion {
  /** 0–100, as the backend persists it. */
  confidence: number
  rationale: string
}

export function AssignLocationModal({
  task,
  onClose,
  onAssigned,
  onSuggested,
}: AssignLocationModalProps) {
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

  // A suggestion already on the task needs no round trip — seed straight from it.
  const [suggestion, setSuggestion] = useState<ActiveSuggestion | null>(
    task.ai_confidence !== null
      ? { confidence: task.ai_confidence, rationale: task.ai_allocation_rationale ?? "" }
      : null
  )
  // Only ever true for a task that has never been scored and is still pending;
  // the agent refuses any other status, so there is nothing to wait for.
  const [suggesting, setSuggesting] = useState(
    task.ai_confidence === null && task.status === "pending"
  )
  // One edit anywhere in the picker hands the choice back to the human.
  const [humanEdited, setHumanEdited] = useState(false)
  const hasRequestedRef = useRef(false)

  // Never let the indicator flash past too fast to read.
  const thinking = useMinDuration(suggesting)

  const aiActive = suggestion !== null && !humanEdited
  const needsReview = aiActive && suggestion.confidence / 100 < REVIEW_CONFIDENCE

  useEffect(() => {
    warehouseService
      .list()
      .then(setWarehouses)
      .catch((err) => console.error(err))
  }, [])

  // Ask the Putaway Planner Agent to score the floor, once per mount and only
  // when this task has never been scored. The call persists its answer, so
  // re-running it on every open would overwrite a good suggestion with a
  // re-narrated one for no benefit.
  useEffect(() => {
    if (hasRequestedRef.current) return
    hasRequestedRef.current = true

    if (task.ai_confidence !== null) {
      // Pre-fill the search with the suggested code so the picker can actually
      // find it — `selectedLocation` alone would leave the trigger blank if the
      // location is not in the first page of results.
      setLocationSearch(task.suggested_location_code ?? "")
      return
    }
    // Reassign on an already-allocated task: the agent only scores pending work.
    if (task.status !== "pending") return

    const requestSuggestion = async () => {
      try {
        const response = await putawayTaskService.suggestLocation(task.guid)
        setSuggestion({
          confidence: response.ai_confidence,
          rationale: response.ai_allocation_rationale,
        })
        setLocationSearch(response.suggested_location_code ?? "")
        setSelectedLocation(response.suggested_location_guid)
        onSuggested?.()
      } catch {
        // Swallowed on purpose. The agent is an accelerator, not a gate: the
        // picker below still works exactly as it did before it existed.
      } finally {
        setSuggesting(false)
      }
    }

    void requestSuggestion()
    // eslint-disable-next-line react-hooks/exhaustive-deps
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
        {thinking && (
          <AgentActivityIndicator
            agentName="Putaway Planner Agent"
            action="Scoring candidate locations…"
          />
        )}

        <p className="text-sm text-muted-foreground">Quantity to place: {task.quantity}</p>

        <div className="space-y-1.5">
          <Label htmlFor="assign-warehouse">Warehouse</Label>
          <Select
            value={selectedWarehouse}
            onValueChange={(value) => {
              setHumanEdited(true)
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
              setHumanEdited(true)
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
          <div className="flex min-w-0 items-center gap-1.5">
            <Label htmlFor="assign-location-search">Location</Label>
            {aiActive && suggestion.rationale && (
              <AiRationaleHint rationale={suggestion.rationale}>
                <span className="inline-flex shrink-0 cursor-help text-violet-500">
                  <Sparkles className="size-3.5" />
                </span>
              </AiRationaleHint>
            )}
            {needsReview && <NeedsReviewBadge className="shrink-0" />}
          </div>
          <Input
            id="assign-location-search"
            value={locationSearch}
            onChange={(e) => setLocationSearch(e.target.value)}
            placeholder="Search by location code..."
            disabled={!selectedWarehouse}
          />
          <AiFilledField active={aiActive}>
            <Select
              value={selectedLocation}
              onValueChange={(value) => {
                setHumanEdited(true)
                setSelectedLocation(value)
              }}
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
          </AiFilledField>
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
