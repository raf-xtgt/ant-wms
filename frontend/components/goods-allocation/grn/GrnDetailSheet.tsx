"use client"

import { useCallback, useEffect, useState } from "react"
import { Info, Lock, Plus } from "lucide-react"
import { grnItemService, grnService } from "@/lib/api/service"
import type {
  GrnItemListResponse,
  GrnResponse,
  PurchaseOrderResponse,
  WarehouseResponse,
} from "@/lib/api/model"
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { GrnLineItemsTable } from "@/components/goods-allocation/grn/GrnLineItemsTable"
import { GrnItemFormDrawer } from "@/components/goods-allocation/grn/GrnItemFormDrawer"
import { DeleteGrnDialog } from "@/components/goods-allocation/grn/DeleteGrnDialog"
import { FinalizeGrnDialog } from "@/components/goods-allocation/grn/FinalizeGrnDialog"

interface GrnDetailSheetProps {
  grn: GrnResponse
  warehouses: WarehouseResponse[]
  purchaseOrders: PurchaseOrderResponse[]
  onClose: () => void
  /** Fired whenever the GRN or its lines changed, so the list behind can refresh. */
  onChanged: () => void
  onDeleted: () => void
}

const PAGE_SIZE = 25

export function GrnDetailSheet({
  grn: initialGrn,
  warehouses,
  purchaseOrders,
  onClose,
  onChanged,
  onDeleted,
}: GrnDetailSheetProps) {
  const [grn, setGrn] = useState(initialGrn)
  const [items, setItems] = useState<GrnItemListResponse[]>([])
  const [page, setPage] = useState(0)
  const [loadingItems, setLoadingItems] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const [addingItem, setAddingItem] = useState(false)
  const [editingItem, setEditingItem] = useState<GrnItemListResponse | null>(null)
  const [confirmingDelete, setConfirmingDelete] = useState(false)
  const [confirmingFinalize, setConfirmingFinalize] = useState(false)

  const isFinal = grn.doc_status === "FINAL"
  const warehouseName =
    (grn.warehouse_guid && warehouses.find((w) => w.guid === grn.warehouse_guid)?.name) || "—"
  // The link is set once at creation and never changes, so it is always read-only
  // here — Draft or Final.
  const linkedPoNumber = grn.po_guid
    ? (purchaseOrders.find((po) => po.guid === grn.po_guid)?.po_number ?? "Linked PO")
    : null

  const fetchItems = useCallback(
    async (currentPage: number) => {
      setLoadingItems(true)
      try {
        const result = await grnItemService.list({
          grn_guid: grn.guid,
          skip: currentPage * PAGE_SIZE,
          limit: PAGE_SIZE,
        })
        setItems(result)
      } catch (err) {
        console.error(err)
      } finally {
        setLoadingItems(false)
      }
    },
    [grn.guid]
  )

  useEffect(() => {
    fetchItems(page)
  }, [fetchItems, page])

  // Re-reads the header so item_count (and doc_status after a finalize) stay true.
  const refreshAll = useCallback(async () => {
    try {
      setGrn(await grnService.get(grn.guid))
    } catch (err) {
      console.error(err)
    }
    await fetchItems(page)
    onChanged()
  }, [grn.guid, fetchItems, page, onChanged])

  const handleWarehouseChange = async (value: string) => {
    setError(null)
    try {
      const updated = await grnService.update(grn.guid, { warehouse_guid: value })
      setGrn(updated)
      onChanged()
    } catch (err: unknown) {
      // The backend locks the warehouse once any line exists — surface that
      // rather than leaving the select showing a value that didn't stick.
      setError(err instanceof Error ? err.message : "Failed to update warehouse")
    }
  }

  const handleDeleteItem = async (item: GrnItemListResponse) => {
    setError(null)
    try {
      await grnItemService.delete(item.guid)
      await refreshAll()
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to delete line item")
    }
  }

  const firstShown = grn.item_count === 0 ? 0 : page * PAGE_SIZE + 1
  const lastShown = page * PAGE_SIZE + items.length
  const hasNextPage = lastShown < grn.item_count

  return (
    <>
      <Sheet open onOpenChange={(next) => !next && onClose()}>
        <SheetContent className="w-full max-w-2xl gap-0 overflow-hidden p-0 sm:max-w-2xl">
          <SheetHeader className="border-b border-border p-6">
            <SheetTitle>{grn.grn_number}</SheetTitle>
            <p className="flex items-center gap-2 text-sm text-muted-foreground">
              <Badge variant={isFinal ? "secondary" : "outline"}>
                {isFinal && <Lock className="size-3" />}
                {isFinal ? "Final" : "Draft"}
              </Badge>
              <span>
                {warehouseName}
                {linkedPoNumber && ` · Linked to ${linkedPoNumber}`} · Created{" "}
                {new Date(grn.created_date).toISOString().slice(0, 10)}
              </span>
            </p>
          </SheetHeader>

          <div className="flex-1 space-y-5 overflow-y-auto p-6">
            <div className="grid grid-cols-2 gap-4">
              <div className="space-y-1.5">
                <Label>GRN Number {!isFinal && "(auto-generated)"}</Label>
                <p className="rounded-md border border-border bg-muted/40 px-3 py-2 text-sm font-medium">
                  {grn.grn_number}
                </p>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="detail-warehouse">Warehouse {!isFinal && "*"}</Label>
                {isFinal ? (
                  <p className="rounded-md border border-border bg-muted/40 px-3 py-2 text-sm">
                    {warehouseName}{" "}
                    <span className="text-xs text-muted-foreground">(read-only)</span>
                  </p>
                ) : (
                  <Select value={grn.warehouse_guid ?? ""} onValueChange={handleWarehouseChange}>
                    <SelectTrigger id="detail-warehouse" className="w-full">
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
              <div className="space-y-1.5">
                <Label>Linked Purchase Order</Label>
                <p className="rounded-md border border-border bg-muted/40 px-3 py-2 text-sm">
                  {linkedPoNumber ?? (
                    <span className="text-muted-foreground">— off-PO receipt</span>
                  )}{" "}
                  <span className="text-xs text-muted-foreground">(read-only)</span>
                </p>
              </div>
            </div>

            <p className="flex items-start gap-1.5 rounded-md border border-border bg-muted/30 p-3 text-xs text-muted-foreground">
              <Info className="mt-0.5 size-3.5 shrink-0" />
              <span>
                {isFinal
                  ? "This GRN is finalized and can no longer be edited. Track placement of these items on the Putaway tab."
                  : "This GRN is a draft. Inventory and putaway tasks are only created once it's finalized."}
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
                  Line Items ({grn.item_count}){isFinal && " — read-only"}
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
                <GrnLineItemsTable
                  items={items}
                  editable={!isFinal}
                  // The match only exists once a PO-linked GRN has been finalized;
                  // on an off-PO GRN the column is absent entirely, not empty.
                  showMatch={isFinal && grn.po_guid !== null}
                  linkedPoNumber={linkedPoNumber}
                  onEdit={setEditingItem}
                  onDelete={handleDeleteItem}
                />
              )}

              {grn.item_count > 0 && (
                <div className="flex items-center justify-between pt-1 text-xs text-muted-foreground">
                  <span>
                    Showing {firstShown}–{lastShown} of {grn.item_count}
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
                Delete GRN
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
                  disabled={grn.item_count === 0}
                  title={grn.item_count === 0 ? "Add at least one line item first." : undefined}
                  onClick={() => setConfirmingFinalize(true)}
                >
                  Finalize GRN →
                </Button>
              )}
            </div>
          </div>
        </SheetContent>
      </Sheet>

      {(addingItem || editingItem) && (
        <GrnItemFormDrawer
          grnGuid={grn.guid}
          warehouseGuid={grn.warehouse_guid}
          // On a PO-linked GRN the deterministic match decides whether a SKU
          // belongs on this receipt — not a human guess made while typing (§4.4).
          allowProductCreate={grn.po_guid === null}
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

      {confirmingDelete && (
        <DeleteGrnDialog
          grn={grn}
          itemCount={grn.item_count}
          onClose={() => setConfirmingDelete(false)}
          onDeleted={() => {
            setConfirmingDelete(false)
            onDeleted()
          }}
        />
      )}

      {confirmingFinalize && (
        <FinalizeGrnDialog
          grn={grn}
          itemCount={grn.item_count}
          linkedPoNumber={linkedPoNumber}
          onClose={() => setConfirmingFinalize(false)}
          onFinalized={(updated) => {
            setConfirmingFinalize(false)
            setGrn(updated)
            onChanged()
          }}
        />
      )}
    </>
  )
}
