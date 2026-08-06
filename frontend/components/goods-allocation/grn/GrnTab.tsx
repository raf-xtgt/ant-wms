"use client"

import { useCallback, useEffect, useRef, useState } from "react"
import { CheckCircle2, ClipboardList, Plus, Upload } from "lucide-react"
import { grnService, purchaseOrderService, warehouseService } from "@/lib/api/service"
import type {
  GrnCommitResponse,
  GrnDocStatus,
  GrnResponse,
  PurchaseOrderResponse,
  WarehouseResponse,
} from "@/lib/api/model"
import { Button } from "@/components/ui/button"
import { GrnToolbar } from "@/components/goods-allocation/grn/GrnToolbar"
import { GrnTable } from "@/components/goods-allocation/grn/GrnTable"
import { NewGrnDrawer } from "@/components/goods-allocation/grn/NewGrnDrawer"
import { GrnDetailSheet } from "@/components/goods-allocation/grn/GrnDetailSheet"
import { DeleteGrnDialog } from "@/components/goods-allocation/grn/DeleteGrnDialog"
import { GrnUploadWizard } from "@/components/goods-allocation/grn/GrnUploadWizard"

const PAGE_SIZE = 25

interface GrnTabProps {
  /** Lets the LINKED PO column hand a guid back up to the tab bar (§4.2). */
  onOpenPurchaseOrder?: (poGuid: string) => void
}

export function GrnTab({ onOpenPurchaseOrder }: GrnTabProps = {}) {
  const [grns, setGrns] = useState<GrnResponse[]>([])
  const [warehouses, setWarehouses] = useState<WarehouseResponse[]>([])
  // Resolves po_guid → po_number for the list column and feeds the New GRN
  // drawer's picker, which only ever offers the Final ones.
  const [purchaseOrders, setPurchaseOrders] = useState<PurchaseOrderResponse[]>([])
  const [loading, setLoading] = useState(true)

  const [search, setSearch] = useState("")
  const [docStatus, setDocStatus] = useState<GrnDocStatus | "">("")
  const [warehouseGuid, setWarehouseGuid] = useState("")
  const [page, setPage] = useState(0)

  const [openGrn, setOpenGrn] = useState<GrnResponse | null>(null)
  const [creatingNew, setCreatingNew] = useState(false)
  const [deletingGrn, setDeletingGrn] = useState<GrnResponse | null>(null)
  const [uploadWizardOpen, setUploadWizardOpen] = useState(false)
  const [importBanner, setImportBanner] = useState<GrnCommitResponse | null>(null)

  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  useEffect(() => {
    warehouseService
      .list()
      .then(setWarehouses)
      .catch((err) => console.error(err))
    purchaseOrderService
      .list({ limit: 100 })
      .then(setPurchaseOrders)
      .catch((err) => console.error(err))
  }, [])

  const fetchGrns = useCallback(
    async (
      currentSearch: string,
      currentDocStatus: GrnDocStatus | "",
      currentWarehouse: string,
      currentPage: number
    ) => {
      setLoading(true)
      try {
        setGrns(
          await grnService.list({
            search: currentSearch || undefined,
            doc_status: currentDocStatus || undefined,
            warehouse_guid: currentWarehouse || undefined,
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
      fetchGrns(search, docStatus, warehouseGuid, page)
    }, 300)
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current)
    }
  }, [search, docStatus, warehouseGuid, page, fetchGrns])

  // Any filter change invalidates the current page offset.
  useEffect(() => {
    setPage(0)
  }, [search, docStatus, warehouseGuid])

  const refresh = useCallback(
    () => fetchGrns(search, docStatus, warehouseGuid, page),
    [fetchGrns, search, docStatus, warehouseGuid, page]
  )

  const hasActiveFilters =
    search.trim().length > 0 || docStatus !== "" || warehouseGuid !== ""
  const showEmptyState = !loading && grns.length === 0 && !hasActiveFilters && page === 0
  const showNoResults = !loading && grns.length === 0 && hasActiveFilters

  // The list endpoint returns a bare page, so a full page is the only signal
  // that another one might exist.
  const hasNextPage = grns.length === PAGE_SIZE

  return (
    <div className="flex flex-1 flex-col overflow-hidden">
      <GrnToolbar
        search={search}
        docStatus={docStatus}
        warehouseGuid={warehouseGuid}
        warehouses={warehouses}
        onSearchChange={setSearch}
        onDocStatusChange={setDocStatus}
        onWarehouseChange={setWarehouseGuid}
        onUploadClick={() => setUploadWizardOpen(true)}
        onNewClick={() => setCreatingNew(true)}
      />

      {importBanner && (
        <div className="flex items-center gap-2 border-b border-emerald-500/20 bg-emerald-500/10 px-6 py-2.5 text-sm text-emerald-700 dark:text-emerald-400">
          <CheckCircle2 className="size-4 shrink-0" />
          <span>
            {importBanner.grn_number} imported and finalized — {importBanner.items_created} item
            {importBanner.items_created === 1 ? "" : "s"}, {importBanner.products_created} new
            product{importBanner.products_created === 1 ? "" : "s"}.
          </span>
          <Button
            size="xs"
            variant="outline"
            className="ml-auto"
            onClick={async () => {
              try {
                setOpenGrn(await grnService.get(importBanner.grn_guid))
              } catch (err) {
                console.error(err)
              }
            }}
          >
            View GRN
          </Button>
        </div>
      )}

      <div className="flex flex-1 flex-col overflow-y-auto">
        {showEmptyState ? (
          <div className="flex flex-1 items-center justify-center p-6">
            <div className="flex max-w-sm flex-col items-center gap-3 rounded-lg border border-dashed border-border p-8 text-center">
              <ClipboardList className="size-8 text-muted-foreground" />
              <div>
                <p className="text-sm font-medium text-foreground">No GRNs yet</p>
                <p className="mt-1 text-sm text-muted-foreground">
                  Upload a GRN file, or create one manually to start adding line items.
                </p>
              </div>
              <div className="flex gap-2">
                <Button size="sm" onClick={() => setUploadWizardOpen(true)}>
                  <Upload className="size-4" />
                  Upload GRN
                </Button>
                <Button size="sm" variant="outline" onClick={() => setCreatingNew(true)}>
                  <Plus className="size-4" />
                  New GRN
                </Button>
              </div>
            </div>
          </div>
        ) : showNoResults ? (
          <div className="flex flex-1 items-center justify-center p-6">
            <p className="text-sm text-muted-foreground">No GRNs match your filters.</p>
          </div>
        ) : (
          <>
            <GrnTable
              grns={grns}
              warehouses={warehouses}
              purchaseOrders={purchaseOrders}
              onView={setOpenGrn}
              onEdit={setOpenGrn}
              onDelete={setDeletingGrn}
              onOpenPurchaseOrder={onOpenPurchaseOrder}
            />
            {(page > 0 || hasNextPage) && (
              <div className="mt-auto flex items-center justify-between border-t border-border px-6 py-2 text-xs text-muted-foreground">
                <span>
                  Showing {page * PAGE_SIZE + 1}–{page * PAGE_SIZE + grns.length}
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
        <NewGrnDrawer
          warehouses={warehouses}
          purchaseOrders={purchaseOrders}
          onClose={() => setCreatingNew(false)}
          onCreated={(grn) => {
            setCreatingNew(false)
            // Straight into the detail panel so line items can be added next.
            setOpenGrn(grn)
            refresh()
          }}
        />
      )}

      {openGrn && (
        <GrnDetailSheet
          grn={openGrn}
          warehouses={warehouses}
          purchaseOrders={purchaseOrders}
          onClose={() => setOpenGrn(null)}
          onChanged={refresh}
          onDeleted={() => {
            setOpenGrn(null)
            refresh()
          }}
        />
      )}

      {deletingGrn && (
        <DeleteGrnDialog
          grn={deletingGrn}
          onClose={() => setDeletingGrn(null)}
          onDeleted={() => {
            setDeletingGrn(null)
            refresh()
          }}
        />
      )}

      {uploadWizardOpen && (
        <GrnUploadWizard
          onClose={() => setUploadWizardOpen(false)}
          onImported={(result) => {
            setUploadWizardOpen(false)
            setImportBanner(result)
            refresh()
          }}
        />
      )}
    </div>
  )
}
