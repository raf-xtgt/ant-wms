"use client"

import { useState } from "react"
import { Info, Plus } from "lucide-react"
import { entityHdrService, purchaseOrderService } from "@/lib/api/service"
import type {
  EntityHdrResponse,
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

interface NewPurchaseOrderDrawerProps {
  suppliers: EntityHdrResponse[]
  warehouses: WarehouseResponse[]
  onClose: () => void
  onCreated: (po: PurchaseOrderResponse) => void
  /** Lets the tab fold a quick-created supplier into its own list without a refetch. */
  onSupplierCreated: (supplier: EntityHdrResponse) => void
}

export function NewPurchaseOrderDrawer({
  suppliers,
  warehouses,
  onClose,
  onCreated,
  onSupplierCreated,
}: NewPurchaseOrderDrawerProps) {
  const [supplierSearch, setSupplierSearch] = useState("")
  const [supplierGuid, setSupplierGuid] = useState("")
  const [warehouseGuid, setWarehouseGuid] = useState("")

  // Inline supplier quick-create — the only way to add one today, since PRD
  // §3.12's dedicated Suppliers admin page isn't built yet.
  const [creatingSupplier, setCreatingSupplier] = useState(false)
  const [newSupplierName, setNewSupplierName] = useState("")
  const [newSupplierAddress, setNewSupplierAddress] = useState("")
  const [newSupplierPhone, setNewSupplierPhone] = useState("")
  const [newSupplierEmail, setNewSupplierEmail] = useState("")
  const [savingSupplier, setSavingSupplier] = useState(false)

  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const query = supplierSearch.trim().toLowerCase()
  const visibleSuppliers = query
    ? suppliers.filter((s) => s.name.toLowerCase().includes(query))
    : suppliers

  const handleCreateSupplier = async () => {
    if (!newSupplierName.trim()) {
      setError("New suppliers need a name")
      return
    }
    setSavingSupplier(true)
    setError(null)
    try {
      const supplier = await entityHdrService.create({
        entity_type: "SUPPLIER",
        name: newSupplierName.trim(),
        address: newSupplierAddress.trim() || null,
        phone: newSupplierPhone.trim() || null,
        email: newSupplierEmail.trim() || null,
      })
      onSupplierCreated(supplier)
      // Selecting it immediately is the whole point of the quick-create.
      setSupplierGuid(supplier.guid)
      setSupplierSearch("")
      setCreatingSupplier(false)
      setNewSupplierName("")
      setNewSupplierAddress("")
      setNewSupplierPhone("")
      setNewSupplierEmail("")
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to create supplier")
    } finally {
      setSavingSupplier(false)
    }
  }

  const handleCreate = async () => {
    if (!supplierGuid) {
      setError("Please select a supplier")
      return
    }
    if (!warehouseGuid) {
      setError("Please select a warehouse")
      return
    }
    setSaving(true)
    setError(null)
    try {
      onCreated(
        await purchaseOrderService.create({
          supplier_entity_guid: supplierGuid,
          warehouse_guid: warehouseGuid,
        })
      )
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to create purchase order")
      setSaving(false)
    }
  }

  return (
    <Dialog open onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="flex max-h-[85vh] max-w-md flex-col">
        <DialogHeader>
          <DialogTitle>New Purchase Order</DialogTitle>
        </DialogHeader>

        <div className="flex-1 space-y-4 overflow-y-auto">
          <div className="space-y-1.5">
            <Label htmlFor="new-po-supplier">Supplier *</Label>
            <Input
              id="new-po-supplier"
              value={supplierSearch}
              onChange={(e) => setSupplierSearch(e.target.value)}
              placeholder="Search suppliers..."
            />
            <Select value={supplierGuid} onValueChange={setSupplierGuid}>
              <SelectTrigger className="w-full">
                <SelectValue placeholder="Select a supplier" />
              </SelectTrigger>
              <SelectContent>
                {visibleSuppliers.map((supplier) => (
                  <SelectItem key={supplier.guid} value={supplier.guid}>
                    {supplier.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            {!creatingSupplier && (
              <Button size="xs" variant="outline" onClick={() => setCreatingSupplier(true)}>
                <Plus className="size-3" />
                New Supplier
              </Button>
            )}
          </div>

          {creatingSupplier && (
            <div className="space-y-3 rounded-md border border-border p-3">
              <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
                New supplier
              </p>
              <div className="space-y-1.5">
                <Label htmlFor="new-supplier-name">Name *</Label>
                <Input
                  id="new-supplier-name"
                  value={newSupplierName}
                  onChange={(e) => setNewSupplierName(e.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="new-supplier-address">Address</Label>
                <Input
                  id="new-supplier-address"
                  value={newSupplierAddress}
                  onChange={(e) => setNewSupplierAddress(e.target.value)}
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1.5">
                  <Label htmlFor="new-supplier-phone">Phone</Label>
                  <Input
                    id="new-supplier-phone"
                    value={newSupplierPhone}
                    onChange={(e) => setNewSupplierPhone(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="new-supplier-email">Email</Label>
                  <Input
                    id="new-supplier-email"
                    type="email"
                    value={newSupplierEmail}
                    onChange={(e) => setNewSupplierEmail(e.target.value)}
                  />
                </div>
              </div>
              <div className="flex gap-2">
                <Button size="xs" onClick={handleCreateSupplier} disabled={savingSupplier}>
                  {savingSupplier ? "Adding..." : "Add Supplier"}
                </Button>
                <Button
                  size="xs"
                  variant="ghost"
                  onClick={() => setCreatingSupplier(false)}
                  disabled={savingSupplier}
                >
                  Cancel new supplier
                </Button>
              </div>
            </div>
          )}

          <div className="space-y-1.5">
            <Label htmlFor="new-po-warehouse">Warehouse *</Label>
            <Select value={warehouseGuid} onValueChange={setWarehouseGuid}>
              <SelectTrigger id="new-po-warehouse" className="w-full">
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

          <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
            <Info className="mt-0.5 size-3.5 shrink-0" />
            <span>
              PO number is generated automatically (e.g. PO-10006). You&apos;ll add line items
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
