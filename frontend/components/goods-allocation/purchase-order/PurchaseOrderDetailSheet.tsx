"use client"

import { useCallback, useEffect, useState } from "react"
import { CheckCircle2, Circle, CircleDot, Info, Lock, Plus } from "lucide-react"
import {
  grnItemService,
  grnService,
  purchaseOrderItemService,
  purchaseOrderService,
} from "@/lib/api/service"
import type {
  EntityHdrResponse,
  PurchaseOrderItemListResponse,
  PurchaseOrderResponse,
  WarehouseResponse,
} from "@/lib/api/model"
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Label } from "@/components/ui/label"
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { PurchaseOrderItemsTable } from "@/components/goods-allocation/purchase-order/PurchaseOrderItemsTable"
import { PurchaseOrderItemFormDrawer } from "@/components/goods-allocation/purchase-order/PurchaseOrderItemFormDrawer"
import { DeletePurchaseOrderDialog } from "@/components/goods-allocation/purchase-order/DeletePurchaseOrderDialog"
import { FinalizePurchaseOrderDialog } from "@/components/goods-allocation/purchase-order/FinalizePurchaseOrderDialog"

interface PurchaseOrderDetailSheetProps {
  purchaseOrder: PurchaseOrderResponse
  suppliers: EntityHdrResponse[]
  warehouses: WarehouseResponse[]
  onClose: () => void
  /** Fired whenever the PO or its lines changed, so the list behind can refresh. */
  onChanged: () => void
  onDeleted: () => void
}

const PAGE_SIZE = 25

const STATUS_BADGE: Record<
  string,
  { label: string; variant: "outline" | "secondary" | "default"; Icon: typeof Circle }
> = {
  open: { label: "Open", variant: "outline", Icon: Circle },
  partially_received: { label: "Partially Received", variant: "secondary", Icon: CircleDot },
  closed: { label: "Closed", variant: "default", Icon: CheckCircle2 },
}

/**
 * Lists every GRN that has contributed to one PO line's `quantity_received`.
 *
 * There is no server-side filter for "GRNs matching this PO line", so this walks
 * the tenant's Final GRNs and keeps the ones carrying a line matched to it. That
 * is only affordable because it runs on demand, from one row's menu — never as
 * part of rendering the table.
 */
function MatchedGrnsDialog({
  poGuid,
  item,
  onClose,
}: {
  poGuid: string
  item: PurchaseOrderItemListResponse
  onClose: () => void
}) {
  const [grnNumbers, setGrnNumbers] = useState<string[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false

    const load = async () => {
      try {
        const grns = await grnService.list({ doc_status: "FINAL", limit: 100 })
        const linked = grns.filter((grn) => grn.po_guid === poGuid)
        const matched: string[] = []
        for (const grn of linked) {
          const items = await grnItemService.list({ grn_guid: grn.guid, limit: 100 })
          if (items.some((line) => line.matched_po_item_guid === item.guid)) {
            matched.push(grn.grn_number)
          }
        }
        if (!cancelled) setGrnNumbers(matched)
      } catch (err: unknown) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load matched GRNs")
          setGrnNumbers([])
        }
      }
    }

    load()
    return () => {
      cancelled = true
    }
  }, [poGuid, item.guid])

  return (
    <Dialog open onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="max-w-sm">
        <DialogHeader>
          <DialogTitle>Matched GRNs — {item.product_sku}</DialogTitle>
        </DialogHeader>

        {error && (
          <div className="rounded-md border border-destructive/20 bg-destructive/10 p-3 text-sm text-destructive">
            {error}
          </div>
        )}

        {grnNumbers === null ? (
          <p className="text-sm text-muted-foreground">Loading...</p>
        ) : grnNumbers.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            Nothing has been received against this line yet.
          </p>
        ) : (
          <>
            <p className="text-sm text-muted-foreground">
              {item.quantity_received} of {item.quantity_ordered} received via:
            </p>
            <ul className="space-y-1 text-sm">
              {grnNumbers.map((number) => (
                <li key={number} className="font-medium text-foreground">
                  {number}
                </li>
              ))}
            </ul>
          </>
        )}

        <DialogFooter>
          <Button size="sm" onClick={onClose}>
            Close
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

export function PurchaseOrderDetailSheet({
  purchaseOrder: initialPo,
  suppliers,
  warehouses,
  onClose,
  onChanged,
  onDeleted,
}: PurchaseOrderDetailSheetProps) {
  const [po, setPo] = useState(initialPo)
  const [items, setItems] = useState<PurchaseOrderItemListResponse[]>([])
  const [page, setPage] = useState(0)
  const [loadingItems, setLoadingItems] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const [addingItem, setAddingItem] = useState(false)
  const [editingItem, setEditingItem] = useState<PurchaseOrderItemListResponse | null>(null)
  const [matchedGrnsFor, setMatchedGrnsFor] = useState<PurchaseOrderItemListResponse | null>(null)
  const [confirmingDelete, setConfirmingDelete] = useState(false)
  const [confirmingFinalize, setConfirmingFinalize] = useState(false)

  const isFinal = po.doc_status === "FINAL"
  const supplierName = suppliers.find((s) => s.guid === po.supplier_entity_guid)?.name || "—"
  const warehouseName = warehouses.find((w) => w.guid === po.warehouse_guid)?.name || "—"
  const status = STATUS_BADGE[po.status] ?? {
    label: po.status,
    variant: "outline" as const,
    Icon: Circle,
  }
  const StatusIcon = status.Icon

  const fetchItems = useCallback(
    async (currentPage: number) => {
      setLoadingItems(true)
      try {
        setItems(
          await purchaseOrderItemService.list({
            po_guid: po.guid,
            skip: currentPage * PAGE_SIZE,
            limit: PAGE_SIZE,
          })
        )
      } catch (err) {
        console.error(err)
      } finally {
        setLoadingItems(false)
      }
    },
    [po.guid]
  )

  useEffect(() => {
    fetchItems(page)
  }, [fetchItems, page])

  // Re-reads the header so item_count (and doc_status after a finalize) stay true.
  const refreshAll = useCallback(async () => {
    try {
      setPo(await purchaseOrderService.get(po.guid))
    } catch (err) {
      console.error(err)
    }
    await fetchItems(page)
    onChanged()
  }, [po.guid, fetchItems, page, onChanged])

  const handleSupplierChange = async (value: string) => {
    setError(null)
    try {
      setPo(await purchaseOrderService.update(po.guid, { supplier_entity_guid: value }))
      onChanged()
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to update supplier")
    }
  }

  const handleWarehouseChange = async (value: string) => {
    setError(null)
    try {
      setPo(await purchaseOrderService.update(po.guid, { warehouse_guid: value }))
      onChanged()
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to update warehouse")
    }
  }

  const handleDeleteItem = async (item: PurchaseOrderItemListResponse) => {
    setError(null)
    try {
      await purchaseOrderItemService.delete(item.guid)
      await refreshAll()
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to delete line item")
    }
  }

  const firstShown = po.item_count === 0 ? 0 : page * PAGE_SIZE + 1
  const lastShown = page * PAGE_SIZE + items.length
  const hasNextPage = lastShown < po.item_count

  return (
    <>
      <Sheet open onOpenChange={(next) => !next && onClose()}>
        <SheetContent className="w-full max-w-2xl gap-0 overflow-hidden p-0 sm:max-w-2xl">
          <SheetHeader className="border-b border-border p-6">
            <SheetTitle>{po.po_number}</SheetTitle>
            <p className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
              <Badge variant={isFinal ? "secondary" : "outline"}>
                {isFinal && <Lock className="size-3" />}
                {isFinal ? "Final" : "Draft"}
              </Badge>
              <span>
                {supplierName} · {warehouseName}
              </span>
              {isFinal ? (
                <Badge variant={status.variant}>
                  <StatusIcon className="size-3" />
                  {status.label}
                </Badge>
              ) : (
                <span>· Created {new Date(po.created_date).toISOString().slice(0, 10)}</span>
              )}
            </p>
          </SheetHeader>

          <div className="flex-1 space-y-5 overflow-y-auto p-6">
            <div className="grid grid-cols-2 gap-4">
              <div className="space-y-1.5">
                <Label>PO Number {!isFinal && "(auto-generated)"}</Label>
                <p className="rounded-md border border-border bg-muted/40 px-3 py-2 text-sm font-medium">
                  {po.po_number}
                </p>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="po-detail-supplier">Supplier {!isFinal && "*"}</Label>
                {isFinal ? (
                  <p className="rounded-md border border-border bg-muted/40 px-3 py-2 text-sm">
                    {supplierName}{" "}
                    <span className="text-xs text-muted-foreground">(read-only)</span>
                  </p>
                ) : (
                  <Select value={po.supplier_entity_guid} onValueChange={handleSupplierChange}>
                    <SelectTrigger id="po-detail-supplier" className="w-full">
                      <SelectValue placeholder="Select a supplier" />
                    </SelectTrigger>
                    <SelectContent>
                      {suppliers.map((supplier) => (
                        <SelectItem key={supplier.guid} value={supplier.guid}>
                          {supplier.name}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                )}
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="po-detail-warehouse">Warehouse {!isFinal && "*"}</Label>
                {isFinal ? (
                  <p className="rounded-md border border-border bg-muted/40 px-3 py-2 text-sm">
                    {warehouseName}{" "}
                    <span className="text-xs text-muted-foreground">(read-only)</span>
                  </p>
                ) : (
                  <Select value={po.warehouse_guid} onValueChange={handleWarehouseChange}>
                    <SelectTrigger id="po-detail-warehouse" className="w-full">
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
                )}
              </div>
            </div>

            <p className="flex items-start gap-1.5 rounded-md border border-border bg-muted/30 p-3 text-xs text-muted-foreground">
              <Info className="mt-0.5 size-3.5 shrink-0" />
              <span>
                {isFinal
                  ? "This PO is finalized. Line items can no longer be edited. Progress below reflects everything received against it via linked GRNs so far."
                  : "Finalizing locks this PO. It creates no inventory by itself — goods are matched against it later when a GRN links to it and is finalized."}
              </span>
            </p>

            {error && (
              <div className="rounded-md border border-destructive/20 bg-destructive/10 p-3 text-sm text-destructive">
                {error}
              </div>
            )}

            <div className="space-y-2">
              <div className="flex items-center justify-between border-b border-border pb-2">
                <p className="text-sm font-medium text-foreground">
                  Line Items ({po.item_count}){isFinal && " — read-only"}
                </p>
                {!isFinal && (
                  <Button size="xs" variant="outline" onClick={() => setAddingItem(true)}>
                    <Plus className="size-3" />
                    Add Item
                  </Button>
                )}
              </div>

              {loadingItems ? (
                <p className="py-6 text-center text-sm text-muted-foreground">Loading items...</p>
              ) : items.length === 0 ? (
                <p className="py-6 text-center text-sm text-muted-foreground">
                  No line items yet.{!isFinal && " Add one to enable finalizing."}
                </p>
              ) : (
                <PurchaseOrderItemsTable
                  items={items}
                  editable={!isFinal}
                  onEdit={setEditingItem}
                  onDelete={handleDeleteItem}
                  onViewMatchedGrns={setMatchedGrnsFor}
                />
              )}

              {po.item_count > 0 && (
                <div className="flex items-center justify-between pt-1 text-xs text-muted-foreground">
                  <span>
                    Showing {firstShown}–{lastShown} of {po.item_count}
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
            </div>
          </div>

          <div className="flex items-center justify-between gap-2 border-t border-border p-6">
            {!isFinal ? (
              <Button variant="destructive" size="sm" onClick={() => setConfirmingDelete(true)}>
                Delete PO
              </Button>
            ) : (
              <span />
            )}
            <div className="flex gap-2">
              <Button variant="outline" size="sm" onClick={onClose}>
                Close
              </Button>
              {!isFinal && (
                <Button
                  size="sm"
                  disabled={po.item_count === 0}
                  title={po.item_count === 0 ? "Add at least one line item first." : undefined}
                  onClick={() => setConfirmingFinalize(true)}
                >
                  Finalize PO →
                </Button>
              )}
            </div>
          </div>
        </SheetContent>
      </Sheet>

      {(addingItem || editingItem) && (
        <PurchaseOrderItemFormDrawer
          poGuid={po.guid}
          item={editingItem}
          onClose={() => {
            setAddingItem(false)
            setEditingItem(null)
          }}
          onSaved={async () => {
            setAddingItem(false)
            setEditingItem(null)
            await refreshAll()
          }}
        />
      )}

      {matchedGrnsFor && (
        <MatchedGrnsDialog
          poGuid={po.guid}
          item={matchedGrnsFor}
          onClose={() => setMatchedGrnsFor(null)}
        />
      )}

      {confirmingDelete && (
        <DeletePurchaseOrderDialog
          purchaseOrder={po}
          itemCount={po.item_count}
          onClose={() => setConfirmingDelete(false)}
          onDeleted={() => {
            setConfirmingDelete(false)
            onDeleted()
          }}
        />
      )}

      {confirmingFinalize && (
        <FinalizePurchaseOrderDialog
          purchaseOrder={po}
          onClose={() => setConfirmingFinalize(false)}
          onFinalized={(updated) => {
            setConfirmingFinalize(false)
            setPo(updated)
            onChanged()
          }}
        />
      )}
    </>
  )
}
