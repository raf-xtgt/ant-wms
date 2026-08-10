"use client"

import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { putawayTaskService } from "@/lib/api/service"
import type { PutawayStatusCounts, PutawayTaskBoardItem } from "@/lib/api/model"
import { LoadingState } from "@/components/ui/loading-state"
import { REVIEW_CONFIDENCE } from "@/components/agents/constants"
import { PutawaySummaryTiles } from "@/components/goods-allocation/putaway/PutawaySummaryTiles"
import { PutawayFilters } from "@/components/goods-allocation/putaway/PutawayFilters"
import { PutawayTable } from "@/components/goods-allocation/putaway/PutawayTable"
import {
  PutawayBulkActionBar,
  type BulkAssignPreview,
} from "@/components/goods-allocation/putaway/PutawayBulkActionBar"
import { PutawayTaskDetailDrawer } from "@/components/goods-allocation/putaway/PutawayTaskDetailDrawer"
import { AssignLocationModal } from "@/components/goods-allocation/putaway/AssignLocationModal"
import { ConfirmPlacementModal } from "@/components/goods-allocation/putaway/ConfirmPlacementModal"

type StatusFilter = "all" | "pending" | "allocated" | "stored"

const EMPTY_COUNTS: PutawayStatusCounts = {
  total: 0,
  unallocated: 0,
  pending_placement: 0,
  placed: 0,
}

export function PutawayTab() {
  const [tasks, setTasks] = useState<PutawayTaskBoardItem[]>([])
  const [counts, setCounts] = useState<PutawayStatusCounts>(EMPTY_COUNTS)
  const [loading, setLoading] = useState(true)

  const [warehouseFilter, setWarehouseFilter] = useState("")
  const [sourceFilter, setSourceFilter] = useState("")
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all")
  const [searchTerm, setSearchTerm] = useState("")

  const [selectedTask, setSelectedTask] = useState<PutawayTaskBoardItem | null>(null)
  const [assigningTask, setAssigningTask] = useState<PutawayTaskBoardItem | null>(null)
  const [confirmingTask, setConfirmingTask] = useState<PutawayTaskBoardItem | null>(null)

  const [selectedGuids, setSelectedGuids] = useState<Set<string>>(new Set())
  const [bulkPreview, setBulkPreview] = useState<BulkAssignPreview | null>(null)
  const [bulkProcessing, setBulkProcessing] = useState(false)
  const [bulkError, setBulkError] = useState<string | null>(null)

  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  const fetchTasks = useCallback(
    async (currentWarehouse: string, currentSource: string, currentSearch: string) => {
      setLoading(true)
      try {
        const board = await putawayTaskService.getBoard({
          warehouse_guid: currentWarehouse || undefined,
          source: currentSource || undefined,
          search: currentSearch || undefined,
          limit: 100,
        })
        setTasks(board.items)
        setCounts(board.counts)
      } catch (err) {
        console.error(err)
      } finally {
        setLoading(false)
      }
    },
    []
  )

  useEffect(() => {
    if (debounceRef.current) clearTimeout(debounceRef.current)
    debounceRef.current = setTimeout(() => {
      fetchTasks(warehouseFilter, sourceFilter, searchTerm)
    }, 300)
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current)
    }
  }, [warehouseFilter, sourceFilter, searchTerm, fetchTasks])

  const refresh = useCallback(
    () => fetchTasks(warehouseFilter, sourceFilter, searchTerm),
    [fetchTasks, warehouseFilter, sourceFilter, searchTerm]
  )

  // Warehouse, source and search are applied server-side; only the status chip
  // narrows the page further.
  const visibleTasks = useMemo(() => {
    return tasks.filter((task) => {
      if (statusFilter === "pending") return task.status === "pending"
      if (statusFilter === "allocated") return task.status === "allocated"
      if (statusFilter === "stored")
        return task.status === "stored" || task.status === "completed"
      return true
    })
  }, [tasks, statusFilter])

  const hasActiveFilters =
    Boolean(warehouseFilter) ||
    Boolean(sourceFilter) ||
    statusFilter !== "all" ||
    searchTerm.trim().length > 0
  const showEmptyState = !loading && tasks.length === 0 && !hasActiveFilters
  const showNoResults = !loading && visibleTasks.length === 0 && !showEmptyState

  // Rows can disappear out from under a selection (a filter change, a refetch
  // after another action) — drop anything no longer visible and pending
  // rather than let the count silently drift from what's on screen.
  useEffect(() => {
    const stillSelectable = new Set(
      visibleTasks.filter((t) => t.status === "pending").map((t) => t.guid)
    )
    setSelectedGuids((prev) => {
      const next = new Set([...prev].filter((guid) => stillSelectable.has(guid)))
      return next.size === prev.size ? prev : next
    })
  }, [visibleTasks])

  const toggleSelect = (guid: string) => {
    setBulkPreview(null)
    setSelectedGuids((prev) => {
      const next = new Set(prev)
      if (next.has(guid)) next.delete(guid)
      else next.add(guid)
      return next
    })
  }

  const toggleSelectAll = () => {
    setBulkPreview(null)
    const selectableGuids = visibleTasks
      .filter((t) => t.status === "pending")
      .map((t) => t.guid)
    const allSelected = selectableGuids.every((guid) => selectedGuids.has(guid))
    setSelectedGuids(allSelected ? new Set() : new Set(selectableGuids))
  }

  const clearSelection = () => {
    setSelectedGuids(new Set())
    setBulkPreview(null)
  }

  const handleBulkPreview = () => {
    const selected = visibleTasks.filter((t) => selectedGuids.has(t.guid))
    const eligible: PutawayTaskBoardItem[] = []
    const skippedLowConfidence: PutawayTaskBoardItem[] = []
    const skippedNoSuggestion: PutawayTaskBoardItem[] = []

    for (const task of selected) {
      if (!task.suggested_location_guid || task.ai_confidence === null) {
        skippedNoSuggestion.push(task)
      } else if (task.ai_confidence / 100 < REVIEW_CONFIDENCE) {
        skippedLowConfidence.push(task)
      } else {
        eligible.push(task)
      }
    }

    setBulkError(null)
    setBulkPreview({ eligible, skippedLowConfidence, skippedNoSuggestion })
  }

  const handleBulkConfirm = async () => {
    if (!bulkPreview) return
    setBulkProcessing(true)
    setBulkError(null)
    const failures: string[] = []

    await Promise.all(
      bulkPreview.eligible.map(async (task) => {
        try {
          await putawayTaskService.update(task.guid, {
            suggested_location_guid: task.suggested_location_guid!,
            status: "allocated",
          })
          await putawayTaskService.confirmPlacement(task.guid)
        } catch {
          failures.push(task.product_sku)
        }
      })
    )

    setBulkProcessing(false)
    setBulkPreview(null)
    setSelectedGuids(new Set())
    if (failures.length > 0) {
      setBulkError(`Failed to place ${failures.length} item(s): ${failures.join(", ")}`)
    }
    await refresh()
  }

  return (
    <div className="flex flex-1 flex-col overflow-hidden">
      <PutawaySummaryTiles
        total={counts.total}
        unallocated={counts.unallocated}
        pendingPlacement={counts.pending_placement}
        placed={counts.placed}
        activeStatus={statusFilter}
        onSelectStatus={setStatusFilter}
      />

      <PutawayFilters
        statusFilter={statusFilter}
        onStatusFilterChange={setStatusFilter}
        warehouseFilter={warehouseFilter}
        onWarehouseFilterChange={setWarehouseFilter}
        sourceFilter={sourceFilter}
        onSourceFilterChange={setSourceFilter}
        searchTerm={searchTerm}
        onSearchTermChange={setSearchTerm}
      />

      <PutawayBulkActionBar
        selectedCount={selectedGuids.size}
        preview={bulkPreview}
        processing={bulkProcessing}
        onPreview={handleBulkPreview}
        onCancelPreview={() => setBulkPreview(null)}
        onConfirm={handleBulkConfirm}
        onClearSelection={clearSelection}
      />

      {bulkError && (
        <p className="border-b border-destructive/20 bg-destructive/10 px-6 py-2 text-sm text-destructive">
          {bulkError}
        </p>
      )}

      <div className="flex flex-1 flex-col overflow-y-auto">
        {loading ? (
          <LoadingState />
        ) : showEmptyState ? (
          <div className="flex flex-1 items-center justify-center p-6">
            <div className="flex max-w-sm flex-col items-center gap-2 rounded-lg border border-dashed border-border p-8 text-center">
              <p className="text-sm font-medium text-foreground">Nothing to put away</p>
              <p className="text-sm text-muted-foreground">
                Items appear here once you upload inventory or receive a GRN with quantity that has
                no location yet.
              </p>
            </div>
          </div>
        ) : showNoResults ? (
          <div className="flex flex-1 items-center justify-center p-6">
            <p className="text-sm text-muted-foreground">No putaway tasks match your filters.</p>
          </div>
        ) : (
          <PutawayTable
            tasks={visibleTasks}
            selectedGuids={selectedGuids}
            onToggleSelect={toggleSelect}
            onToggleSelectAll={toggleSelectAll}
            onAssign={setAssigningTask}
            onConfirm={setConfirmingTask}
            onViewDetails={setSelectedTask}
          />
        )}
      </div>

      {selectedTask && (
        <PutawayTaskDetailDrawer
          task={selectedTask}
          onClose={() => setSelectedTask(null)}
          onAssign={(task) => {
            setSelectedTask(null)
            setAssigningTask(task)
          }}
        />
      )}

      {assigningTask && (
        <AssignLocationModal
          task={assigningTask}
          onClose={() => setAssigningTask(null)}
          onSuggested={refresh}
          onAssigned={() => {
            setAssigningTask(null)
            refresh()
          }}
        />
      )}

      {confirmingTask && (
        <ConfirmPlacementModal
          task={confirmingTask}
          onClose={() => setConfirmingTask(null)}
          onConfirmed={() => {
            setConfirmingTask(null)
            refresh()
          }}
        />
      )}
    </div>
  )
}
