"use client"

import { useCallback, useEffect, useMemo, useState } from "react"
import { productService, putawayTaskService, whLayoutNodeLocationService } from "@/lib/api/service"
import type {
  ProductResponse,
  PutawayTaskResponse,
  WhLayoutNodeLocationResponse,
} from "@/lib/api/model"
import { PutawaySummaryTiles } from "@/components/goods-allocation/putaway/PutawaySummaryTiles"
import { PutawayFilters } from "@/components/goods-allocation/putaway/PutawayFilters"
import { PutawayTable } from "@/components/goods-allocation/putaway/PutawayTable"
import { PutawayTaskDetailDrawer } from "@/components/goods-allocation/putaway/PutawayTaskDetailDrawer"
import { AssignLocationModal } from "@/components/goods-allocation/putaway/AssignLocationModal"
import { ConfirmPlacementModal } from "@/components/goods-allocation/putaway/ConfirmPlacementModal"

type StatusFilter = "all" | "pending" | "allocated" | "stored"

export function PutawayTab() {
  const [tasks, setTasks] = useState<PutawayTaskResponse[]>([])
  const [productMap, setProductMap] = useState<Map<string, ProductResponse>>(new Map())
  const [locationMap, setLocationMap] = useState<Map<string, WhLayoutNodeLocationResponse>>(new Map())
  const [loading, setLoading] = useState(true)

  const [warehouseFilter, setWarehouseFilter] = useState("")
  const [sourceFilter, setSourceFilter] = useState("")
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all")
  const [searchTerm, setSearchTerm] = useState("")

  const [selectedTask, setSelectedTask] = useState<PutawayTaskResponse | null>(null)
  const [assigningTask, setAssigningTask] = useState<PutawayTaskResponse | null>(null)
  const [confirmingTask, setConfirmingTask] = useState<PutawayTaskResponse | null>(null)

  const fetchTasks = useCallback(async () => {
    setLoading(true)
    try {
      // NOTE: GET /putaway-tasks has no total-count response and no search param.
      // We fetch up to the backend's max page size (100) and do status
      // filtering, search, and the summary tile counts entirely client-side
      // below. This undercounts tenants with more than 100 matching tasks — a
      // real count endpoint would be needed to fix that properly.
      const result = await putawayTaskService.list({
        warehouse_guid: warehouseFilter || undefined,
        source: sourceFilter || undefined,
        limit: 100,
      })
      setTasks(result)

      const productGuids = Array.from(new Set(result.map((task) => task.product_guid)))
      const locationGuids = Array.from(
        new Set(
          result
            .flatMap((task) => [task.suggested_location_guid, task.confirmed_location_guid])
            .filter((guid): guid is string => Boolean(guid))
        )
      )

      const [products, locations] = await Promise.all([
        Promise.all(productGuids.map((guid) => productService.get(guid).catch(() => null))),
        Promise.all(
          locationGuids.map((guid) => whLayoutNodeLocationService.get(guid).catch(() => null))
        ),
      ])

      setProductMap(
        new Map(
          products
            .filter((product): product is ProductResponse => Boolean(product))
            .map((product) => [product.guid, product])
        )
      )
      setLocationMap(
        new Map(
          locations
            .filter((location): location is WhLayoutNodeLocationResponse => Boolean(location))
            .map((location) => [location.guid, location])
        )
      )
    } catch (err) {
      console.error(err)
    } finally {
      setLoading(false)
    }
  }, [warehouseFilter, sourceFilter])

  useEffect(() => {
    fetchTasks()
  }, [fetchTasks])

  const summary = useMemo(() => {
    return {
      total: tasks.length,
      unallocated: tasks.filter((task) => task.status === "pending").length,
      pendingPlacement: tasks.filter((task) => task.status === "allocated").length,
      placed: tasks.filter((task) => task.status === "stored" || task.status === "completed").length,
    }
  }, [tasks])

  const visibleTasks = useMemo(() => {
    const term = searchTerm.trim().toLowerCase()
    return tasks.filter((task) => {
      if (statusFilter === "pending" && task.status !== "pending") return false
      if (statusFilter === "allocated" && task.status !== "allocated") return false
      if (statusFilter === "stored" && task.status !== "stored" && task.status !== "completed")
        return false

      if (term) {
        const product = productMap.get(task.product_guid)
        const haystack = `${product?.sku ?? ""} ${product?.name ?? ""}`.toLowerCase()
        if (!haystack.includes(term)) return false
      }
      return true
    })
  }, [tasks, statusFilter, searchTerm, productMap])

  const hasAnyTasks = tasks.length > 0
  const showEmptyState = !loading && !hasAnyTasks
  const showNoResults = !loading && hasAnyTasks && visibleTasks.length === 0

  return (
    <div className="flex flex-1 flex-col overflow-hidden">
      <PutawaySummaryTiles
        total={summary.total}
        unallocated={summary.unallocated}
        pendingPlacement={summary.pendingPlacement}
        placed={summary.placed}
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

      <div className="flex flex-1 flex-col overflow-y-auto">
        {showEmptyState ? (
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
            productMap={productMap}
            locationMap={locationMap}
            onAssign={setAssigningTask}
            onConfirm={setConfirmingTask}
            onViewDetails={setSelectedTask}
          />
        )}
      </div>

      {selectedTask && (
        <PutawayTaskDetailDrawer
          task={selectedTask}
          product={productMap.get(selectedTask.product_guid) ?? null}
          locationMap={locationMap}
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
          onAssigned={() => {
            setAssigningTask(null)
            fetchTasks()
          }}
        />
      )}

      {confirmingTask && (
        <ConfirmPlacementModal
          task={confirmingTask}
          location={
            confirmingTask.suggested_location_guid
              ? (locationMap.get(confirmingTask.suggested_location_guid) ?? null)
              : null
          }
          onClose={() => setConfirmingTask(null)}
          onConfirmed={() => {
            setConfirmingTask(null)
            fetchTasks()
          }}
        />
      )}
    </div>
  )
}
