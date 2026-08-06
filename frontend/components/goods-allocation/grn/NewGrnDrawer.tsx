"use client"

import { useState } from "react"
import { Info } from "lucide-react"
import { grnService } from "@/lib/api/service"
import type {
  GrnResponse,
  PurchaseOrderResponse,
  WarehouseResponse,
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

interface NewGrnDrawerProps {
  warehouses: WarehouseResponse[]
  purchaseOrders: PurchaseOrderResponse[]
  onClose: () => void
  onCreated: (grn: GrnResponse) => void
}

const NO_PO_VALUE = "__none__"

export function NewGrnDrawer({
  warehouses,
  purchaseOrders,
  onClose,
  onCreated,
}: NewGrnDrawerProps) {
  const [warehouseGuid, setWarehouseGuid] = useState("")
  const [poSearch, setPoSearch] = useState("")
  const [poGuid, setPoGuid] = useState("")
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Only Final POs, and only for the warehouse being received into: matching
  // against a still-editable Draft PO would reconcile against a moving target.
  // The backend doesn't enforce either constraint, so it is enforced here.
  const query = poSearch.trim().toLowerCase()
  const selectablePos = purchaseOrders.filter(
    (po) =>
      po.doc_status === "FINAL" &&
      (!warehouseGuid || po.warehouse_guid === warehouseGuid) &&
      (!query || po.po_number.toLowerCase().includes(query))
  )

  const handleWarehouseChange = (value: string) => {
    setWarehouseGuid(value)
    // A PO chosen under the previous warehouse no longer qualifies.
    setPoGuid("")
  }

  const handleCreate = async () => {
    if (!warehouseGuid) {
      setError("Please select a warehouse")
      return
    }
    setSaving(true)
    setError(null)
    try {
      const grn = await grnService.create({
        warehouse_guid: warehouseGuid,
        po_guid: poGuid || null,
      })
      onCreated(grn)
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to create GRN")
      setSaving(false)
    }
  }

  return (
    <Dialog open onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="flex max-h-[85vh] max-w-md flex-col">
        <DialogHeader>
          <DialogTitle>New GRN</DialogTitle>
        </DialogHeader>

        <div className="flex-1 space-y-4 overflow-y-auto">
          <div className="space-y-1.5">
            <Label htmlFor="new-grn-warehouse">Warehouse *</Label>
            <Select value={warehouseGuid} onValueChange={handleWarehouseChange}>
              <SelectTrigger id="new-grn-warehouse" className="w-full">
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
            <Label htmlFor="new-grn-po">Linked Purchase Order (optional)</Label>
            <Input
              id="new-grn-po"
              value={poSearch}
              onChange={(e) => setPoSearch(e.target.value)}
              placeholder="Search PO number..."
              disabled={!warehouseGuid}
            />
            <Select
              value={poGuid || NO_PO_VALUE}
              onValueChange={(value) => setPoGuid(value === NO_PO_VALUE ? "" : value)}
              disabled={!warehouseGuid}
            >
              <SelectTrigger className="w-full">
                <SelectValue placeholder="No linked PO" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={NO_PO_VALUE}>No linked PO</SelectItem>
                {selectablePos.map((po) => (
                  <SelectItem key={po.guid} value={po.guid}>
                    {po.po_number}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
              <Info className="mt-0.5 size-3.5 shrink-0" />
              <span>
                Leave blank for an off-PO / ad hoc receipt. Only Final POs for the selected
                warehouse are listed — matching against a still-editable Draft PO would be
                reconciling against a moving target.
              </span>
            </p>
          </div>

          <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
            <Info className="mt-0.5 size-3.5 shrink-0" />
            <span>
              GRN number is generated automatically (e.g. GRN-10001). You&apos;ll add line items
              next.
            </span>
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
          <Button size="sm" onClick={handleCreate} disabled={saving}>
            {saving ? "Creating..." : "Create"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
