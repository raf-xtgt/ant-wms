"use client"

import { useEffect, useState } from "react"
import { Info } from "lucide-react"
import { productService, purchaseOrderItemService } from "@/lib/api/service"
import type { ProductResponse, PurchaseOrderItemListResponse } from "@/lib/api/model"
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

interface PurchaseOrderItemFormDrawerProps {
  poGuid: string
  /** Present when editing — the product picker locks and only the quantity moves. */
  item: PurchaseOrderItemListResponse | null
  onClose: () => void
  onSaved: () => void
}

export function PurchaseOrderItemFormDrawer({
  poGuid,
  item,
  onClose,
  onSaved,
}: PurchaseOrderItemFormDrawerProps) {
  const isEditing = item !== null

  const [productSearch, setProductSearch] = useState("")
  const [products, setProducts] = useState<ProductResponse[]>([])
  const [searchingProducts, setSearchingProducts] = useState(false)
  const [productGuid, setProductGuid] = useState(item?.product_guid ?? "")

  const [quantity, setQuantity] = useState(item ? String(item.quantity_ordered) : "")
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Debounced product search — skipped entirely while editing, where the product
  // is locked and the list would just be dead weight.
  useEffect(() => {
    if (isEditing) return
    setSearchingProducts(true)
    const timeout = setTimeout(() => {
      productService
        .list({ search: productSearch || undefined, limit: 25 })
        .then(setProducts)
        .catch((err) => console.error(err))
        .finally(() => setSearchingProducts(false))
    }, 250)
    return () => clearTimeout(timeout)
  }, [productSearch, isEditing])

  const trimmedSearch = productSearch.trim()
  const showNoMatch =
    !isEditing && trimmedSearch.length > 0 && !searchingProducts && products.length === 0

  const handleSubmit = async () => {
    const parsedQuantity = Number(quantity)
    if (!Number.isInteger(parsedQuantity) || parsedQuantity <= 0) {
      setError("Quantity ordered must be a whole number greater than zero")
      return
    }

    setSaving(true)
    setError(null)
    try {
      if (isEditing) {
        await purchaseOrderItemService.update(item.guid, {
          quantity_ordered: parsedQuantity,
        })
      } else {
        if (!productGuid) {
          setError("Please select a product")
          setSaving(false)
          return
        }
        await purchaseOrderItemService.create({
          po_guid: poGuid,
          product_guid: productGuid,
          quantity_ordered: parsedQuantity,
        })
      }
      onSaved()
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to save line item")
      setSaving(false)
    }
  }

  return (
    <Dialog open onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="flex max-h-[85vh] max-w-md flex-col">
        <DialogHeader>
          <DialogTitle>{isEditing ? "Edit PO Item" : "Add PO Item"}</DialogTitle>
        </DialogHeader>

        <div className="flex-1 space-y-4 overflow-y-auto">
          <div className="space-y-1.5">
            <Label htmlFor="po-item-product">Product *</Label>
            {isEditing ? (
              <div className="rounded-md border border-border bg-muted/40 px-3 py-2 text-sm">
                <p className="font-medium text-foreground">{item.product_sku}</p>
                <p className="text-xs text-muted-foreground">{item.product_name}</p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Product can&apos;t be changed — delete this line and re-add it instead.
                </p>
              </div>
            ) : (
              <>
                <Input
                  id="po-item-product"
                  value={productSearch}
                  onChange={(e) => setProductSearch(e.target.value)}
                  placeholder="Search SKU or name..."
                />
                <Select value={productGuid} onValueChange={setProductGuid}>
                  <SelectTrigger className="w-full">
                    <SelectValue
                      placeholder={searchingProducts ? "Searching..." : "Select a product"}
                    />
                  </SelectTrigger>
                  <SelectContent>
                    {products.map((product) => (
                      <SelectItem key={product.guid} value={product.guid}>
                        {product.sku} — {product.name}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>

                {showNoMatch && (
                  <p className="rounded-md border border-dashed border-border p-3 text-sm text-muted-foreground">
                    No match for &quot;{trimmedSearch}&quot;
                  </p>
                )}
              </>
            )}
            {!isEditing && (
              <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
                <Info className="mt-0.5 size-3.5 shrink-0" />
                <span>
                  A PO line must reference a product already in your catalog — unlike a GRN line,
                  there is no &quot;create new product&quot; shortcut here, since a PO describes
                  what you&apos;re ordering from a known catalog, not receiving unknowns.
                </span>
              </p>
            )}
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="po-item-qty">Quantity Ordered *</Label>
            <Input
              id="po-item-qty"
              type="number"
              min={1}
              value={quantity}
              onChange={(e) => setQuantity(e.target.value)}
            />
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
          <Button size="sm" onClick={handleSubmit} disabled={saving}>
            {saving ? "Saving..." : isEditing ? "Save Changes" : "Add Item"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
