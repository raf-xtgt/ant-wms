"use client"

import { useCallback, useEffect, useRef, useState } from "react"
import { entityHdrService, purchaseOrderService, warehouseService } from "@/lib/api/service"
import type {
  EntityHdrResponse,
  PurchaseOrderDocStatus,
  PurchaseOrderResponse,
  WarehouseResponse,
} from "@/lib/api/model"
import { Button } from "@/components/ui/button"
import { PurchaseOrderToolbar } from "@/components/goods-allocation/purchase-order/PurchaseOrderToolbar"
import {
  PurchaseOrderEmptyState,
  PurchaseOrderTable,
} from "@/components/goods-allocation/purchase-order/PurchaseOrderTable"
import { NewPurchaseOrderDrawer } from "@/components/goods-allocation/purchase-order/NewPurchaseOrderDrawer"
import { PurchaseOrderDetailSheet } from "@/components/goods-allocation/purchase-order/PurchaseOrderDetailSheet"
import { DeletePurchaseOrderDialog } from "@/components/goods-allocation/purchase-order/DeletePurchaseOrderDialog"

interface PurchaseOrderTabProps {
  /** Set when another tab deep-linked into a specific PO (the GRN tab's LINKED PO column). */
  focusPoGuid?: string | null
  onFocusHandled?: () => void
}

const PAGE_SIZE = 25

export function PurchaseOrderTab({ focusPoGuid, onFocusHandled }: PurchaseOrderTabProps = {}) {
  const [purchaseOrders, setPurchaseOrders] = useState<PurchaseOrderResponse[]>([])
  const [suppliers, setSuppliers] = useState<EntityHdrResponse[]>([])
  const [warehouses, setWarehouses] = useState<WarehouseResponse[]>([])
  const [loading, setLoading] = useState(true)

  const [search, setSearch] = useState("")
  const [status, setStatus] = useState("")
  const [docStatus, setDocStatus] = useState<PurchaseOrderDocStatus | "">("")
  const [supplierGuid, setSupplierGuid] = useState("")
  const [page, setPage] = useState(0)

  const [openPo, setOpenPo] = useState<PurchaseOrderResponse | null>(null)
  const [creatingNew, setCreatingNew] = useState(false)
  const [deletingPo, setDeletingPo] = useState<PurchaseOrderResponse | null>(null)

  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  useEffect(() => {
    warehouseService
      .list()
      .then(setWarehouses)
      .catch((err) => console.error(err))
    entityHdrService
      .list({ entity_type: "SUPPLIER", limit: 100 })
      .then(setSuppliers)
      .catch((err) => console.error(err))
  }, [])

  // A PO number clicked on the GRN tab opens straight into its detail panel.
  useEffect(() => {
    if (!focusPoGuid) return
    purchaseOrderService
      .get(focusPoGuid)
      .then(setOpenPo)
      .catch((err) => console.error(err))
      .finally(() => onFocusHandled?.())
  }, [focusPoGuid, onFocusHandled])

  const fetchPurchaseOrders = useCallback(
    async (
      currentSearch: string,
      currentStatus: string,
      currentDocStatus: PurchaseOrderDocStatus | "",
      currentSupplier: string,
      currentPage: number
    ) => {
      setLoading(true)
      try {
        setPurchaseOrders(
          await purchaseOrderService.list({
            search: currentSearch || undefined,
            status: currentStatus || undefined,
            doc_status: currentDocStatus || undefined,
            supplier_entity_guid: currentSupplier || undefined,
            skip: currentPage * PAGE_SIZE,
            limit: PAGE_SIZE,
          })
        )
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
      fetchPurchaseOrders(search, status, docStatus, supplierGuid, page)
    }, 300)
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current)
    }
  }, [search, status, docStatus, supplierGuid, page, fetchPurchaseOrders])

  // Any filter change invalidates the current page offset.
  useEffect(() => {
    setPage(0)
  }, [search, status, docStatus, supplierGuid])

  const refresh = useCallback(
    () => fetchPurchaseOrders(search, status, docStatus, supplierGuid, page),
    [fetchPurchaseOrders, search, status, docStatus, supplierGuid, page]
  )

  const hasActiveFilters =
    search.trim().length > 0 || status !== "" || docStatus !== "" || supplierGuid !== ""
  const showEmptyState =
    !loading && purchaseOrders.length === 0 && !hasActiveFilters && page === 0
  const showNoResults = !loading && purchaseOrders.length === 0 && hasActiveFilters

  // The list endpoint returns a bare page, so a full page is the only signal
  // that another one might exist.
  const hasNextPage = purchaseOrders.length === PAGE_SIZE

  return (
    <div className="flex flex-1 flex-col overflow-hidden">
      <PurchaseOrderToolbar
        search={search}
        status={status}
        docStatus={docStatus}
        supplierGuid={supplierGuid}
        suppliers={suppliers}
        onSearchChange={setSearch}
        onStatusChange={setStatus}
        onDocStatusChange={setDocStatus}
        onSupplierChange={setSupplierGuid}
        onNewClick={() => setCreatingNew(true)}
      />

      <div className="flex flex-1 flex-col overflow-y-auto">
        {showEmptyState ? (
          <PurchaseOrderEmptyState onNewClick={() => setCreatingNew(true)} />
        ) : showNoResults ? (
          <div className="flex flex-1 items-center justify-center p-6">
            <p className="text-sm text-muted-foreground">No purchase orders match your filters.</p>
          </div>
        ) : (
          <>
            <PurchaseOrderTable
              purchaseOrders={purchaseOrders}
              suppliers={suppliers}
              warehouses={warehouses}
              onView={setOpenPo}
              onEdit={setOpenPo}
              onDelete={setDeletingPo}
            />
            {(page > 0 || hasNextPage) && (
              <div className="mt-auto flex items-center justify-between border-t border-border px-6 py-2 text-xs text-muted-foreground">
                <span>
                  Showing {page * PAGE_SIZE + 1}–{page * PAGE_SIZE + purchaseOrders.length}
                </span>
                <div className="flex gap-1.5">
                  <Button
                    size="xs"
                    variant="outline"
                    disabled={page === 0}
                    onClick={() => setPage((p) => Math.max(0, p - 1))}
                  >
                    Prev
                  </Button>
                  <Button
                    size="xs"
                    variant="outline"
                    disabled={!hasNextPage}
                    onClick={() => setPage((p) => p + 1)}
                  >
                    Next
                  </Button>
                </div>
              </div>
            )}
          </>
        )}
      </div>

      {creatingNew && (
        <NewPurchaseOrderDrawer
          suppliers={suppliers}
          warehouses={warehouses}
          onClose={() => setCreatingNew(false)}
          onSupplierCreated={(supplier) => setSuppliers((prev) => [...prev, supplier])}
          onCreated={(po) => {
            setCreatingNew(false)
            // Straight into the detail panel so line items can be added next.
            setOpenPo(po)
            refresh()
          }}
        />
      )}

      {openPo && (
        <PurchaseOrderDetailSheet
          purchaseOrder={openPo}
          suppliers={suppliers}
          warehouses={warehouses}
          onClose={() => setOpenPo(null)}
          onChanged={refresh}
          onDeleted={() => {
            setOpenPo(null)
            refresh()
          }}
        />
      )}

      {deletingPo && (
        <DeletePurchaseOrderDialog
          purchaseOrder={deletingPo}
          onClose={() => setDeletingPo(null)}
          onDeleted={() => {
            setDeletingPo(null)
            refresh()
          }}
        />
      )}
    </div>
  )
}
