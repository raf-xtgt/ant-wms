"use client"

import { useEffect, useState } from "react"
import { Info, Plus, Search, X } from "lucide-react"
import {
  entityHdrService,
  productService,
  purchaseOrderItemService,
  purchaseOrderService,
} from "@/lib/api/service"
import type {
  EntityHdrResponse,
  ProductResponse,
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

interface LineDraft {
  /** Local-only key — line items get their real guid once the PO is created. */
  key: string
  productGuid: string
  quantity: string
}

let lineCounter = 0
const newLine = (): LineDraft => ({ key: `po-line-${lineCounter++}`, productGuid: "", quantity: "" })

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

  const [productSearch, setProductSearch] = useState("")
  const [products, setProducts] = useState<ProductResponse[]>([])
  const [lines, setLines] = useState<LineDraft[]>([newLine()])

  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // One debounced search feeding every row's picker — shadcn's Select has no
  // built-in filter, and a search box per row would be four identical widgets.
  useEffect(() => {
    const timeout = setTimeout(() => {
      productService
        .list({ search: productSearch || undefined, limit: 50 })
        .then(setProducts)
        .catch((err) => console.error(err))
    }, 250)
    return () => clearTimeout(timeout)
  }, [productSearch])

  const query = supplierSearch.trim().toLowerCase()
  const visibleSuppliers = query
    ? suppliers.filter((s) => s.name.toLowerCase().includes(query))
    : suppliers

  const updateLine = (key: string, patch: Partial<LineDraft>) =>
    setLines((current) =>
      current.map((line) => (line.key === key ? { ...line, ...patch } : line))
    )

  const removeLine = (key: string) =>
    setLines((current) => current.filter((line) => line.key !== key))

  const validLines = lines.filter(
    (line) => line.productGuid && Number(line.quantity) > 0
  )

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
    if (validLines.length === 0) {
      setError("Add at least one line item with a product and a quantity above zero")
      return
    }
    const duplicate = validLines.length !== new Set(validLines.map((l) => l.productGuid)).size
    if (duplicate) {
      setError("Each product can only appear once — merge the duplicate rows")
      return
    }

    setSaving(true)
    setError(null)
    try {
      const po = await purchaseOrderService.create({
        supplier_entity_guid: supplierGuid,
        warehouse_guid: warehouseGuid,
      })
      // Lines are created one call at a time — there is no bulk PO-item endpoint.
      for (const line of validLines) {
        await purchaseOrderItemService.create({
          po_guid: po.guid,
          product_guid: line.productGuid,
          quantity_ordered: Number(line.quantity),
        })
      }
      // `po` is the header as it was right after creation — item_count is still
      // 0 at that point, since the lines above didn't exist yet. Re-fetch so the
      // detail sheet opens with an accurate count instead of showing "Finalize"
      // as disabled until the caller re-opens it themselves.
      onCreated(await purchaseOrderService.get(po.guid))
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to create purchase order")
      setSaving(false)
    }
  }

  return (
    <Dialog open onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="flex max-h-[85vh] max-w-2xl flex-col">
        <DialogHeader>
          <DialogTitle>New Purchase Order</DialogTitle>
        </DialogHeader>

        <div className="flex-1 space-y-4 overflow-y-auto">
          <div className="grid grid-cols-2 gap-3">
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

          <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
            <Info className="mt-0.5 size-3.5 shrink-0" />
            <span>
              PO number is generated automatically (e.g. PO-10006). Finalizing later locks it — it
              creates no inventory by itself, goods are matched against it when a GRN links to it
              and is finalized.
            </span>
          </p>

          <div className="space-y-2 rounded-md border border-border p-3">
            <div className="flex items-center gap-2">
              <span className="text-sm font-medium text-foreground">Line Items</span>
              <div className="relative ml-auto w-52">
                <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
                <Input
                  value={productSearch}
                  onChange={(e) => setProductSearch(e.target.value)}
                  placeholder="Search products..."
                  className="h-8 pl-8 text-xs"
                />
              </div>
              <Button size="xs" variant="outline" onClick={() => setLines((c) => [...c, newLine()])}>
                <Plus className="size-3.5" />
                Add Row
              </Button>
            </div>

            <table className="w-full text-left text-sm">
              <thead>
                <tr className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
                  <th className="py-1.5">Product</th>
                  <th className="w-32 py-1.5">Qty Ordered</th>
                  <th className="w-10 py-1.5 sr-only">Remove</th>
                </tr>
              </thead>
              <tbody>
                {lines.map((line) => (
                  <tr key={line.key}>
                    <td className="py-1 pr-2">
                      <Select
                        value={line.productGuid}
                        onValueChange={(value) => updateLine(line.key, { productGuid: value })}
                      >
                        <SelectTrigger className="w-full">
                          <SelectValue placeholder="Select a product" />
                        </SelectTrigger>
                        <SelectContent>
                          {products.map((product) => (
                            <SelectItem key={product.guid} value={product.guid}>
                              {product.sku} — {product.name}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </td>
                    <td className="py-1 pr-2">
                      <Input
                        type="number"
                        min={1}
                        value={line.quantity}
                        onChange={(e) => updateLine(line.key, { quantity: e.target.value })}
                        placeholder="0"
                      />
                    </td>
                    <td className="py-1 text-right">
                      <Button
                        size="icon-xs"
                        variant="ghost"
                        aria-label="Remove row"
                        disabled={lines.length === 1}
                        onClick={() => removeLine(line.key)}
                      >
                        <X className="size-4" />
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>

            <p className="text-xs text-muted-foreground">
              At least one line item is required to finalize later. A PO line must reference a
              product already in your catalog.
            </p>
          </div>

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
