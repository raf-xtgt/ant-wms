"use client"

import { useEffect, useState } from "react"
import { productService } from "@/lib/api/service"
import type { ProductResponse } from "@/lib/api/model"
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetFooter,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"
import { Button } from "@/components/ui/button"
import { DeleteProductDialog } from "@/components/goods-allocation/inventory/DeleteProductDialog"

interface ProductFormDrawerProps {
  product: ProductResponse | null
  onClose: () => void
  onSaved: () => void
}

export function ProductFormDrawer({ product, onClose, onSaved }: ProductFormDrawerProps) {
  const isEditMode = product !== null

  const [sku, setSku] = useState("")
  const [name, setName] = useState("")
  const [category, setCategory] = useState("")
  const [description, setDescription] = useState("")
  const [unitCost, setUnitCost] = useState("0")
  const [reorderPoint, setReorderPoint] = useState("10")
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false)

  useEffect(() => {
    if (product) {
      setSku(product.sku)
      setName(product.name)
      setCategory(product.category || "")
      setDescription(product.description || "")
      setUnitCost(String(product.unit_cost))
      setReorderPoint(String(product.reorder_point))
    } else {
      setSku("")
      setName("")
      setCategory("")
      setDescription("")
      setUnitCost("0")
      setReorderPoint("10")
    }
    setError(null)
  }, [product])

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!name.trim()) {
      setError("Name is required")
      return
    }
    if (!isEditMode && !sku.trim()) {
      setError("SKU is required")
      return
    }

    setSaving(true)
    setError(null)
    try {
      if (isEditMode && product) {
        await productService.update(product.guid, {
          name: name.trim(),
          category: category.trim() || null,
          description: description.trim() || null,
          unit_cost: Number(unitCost) || 0,
          reorder_point: Number(reorderPoint) || 0,
        })
      } else {
        await productService.create({
          sku: sku.trim(),
          name: name.trim(),
          category: category.trim() || null,
          description: description.trim() || null,
          unit_cost: Number(unitCost) || 0,
          reorder_point: Number(reorderPoint) || 0,
        })
      }
      onSaved()
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to save product")
    } finally {
      setSaving(false)
    }
  }

  return (
    <>
      <Sheet open onOpenChange={(next) => !next && onClose()}>
        <SheetContent className="flex flex-col">
          <SheetHeader>
            <SheetTitle>{isEditMode ? "Edit Product" : "Add Product"}</SheetTitle>
            <SheetDescription>
              {isEditMode ? "Update this product's details." : "Add a new SKU to the catalog."}
            </SheetDescription>
          </SheetHeader>

          <form onSubmit={handleSubmit} className="flex flex-1 flex-col gap-4 overflow-y-auto">
            <div className="space-y-1.5">
              <Label htmlFor="product-sku">SKU {!isEditMode && "*"}</Label>
              <Input
                id="product-sku"
                value={sku}
                onChange={(e) => setSku(e.target.value)}
                disabled={isEditMode || saving}
                placeholder="SKU-1001"
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="product-name">Name *</Label>
              <Input
                id="product-name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                disabled={saving}
                placeholder="Steel Water Bottle"
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="product-category">Category</Label>
              <Input
                id="product-category"
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                disabled={saving}
                placeholder="Housewares"
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="product-description">Description</Label>
              <Textarea
                id="product-description"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                disabled={saving}
                rows={3}
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1.5">
                <Label htmlFor="product-unit-cost">Unit Cost</Label>
                <Input
                  id="product-unit-cost"
                  type="number"
                  min="0"
                  step="0.01"
                  value={unitCost}
                  onChange={(e) => setUnitCost(e.target.value)}
                  disabled={saving}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="product-reorder-point">Reorder Point</Label>
                <Input
                  id="product-reorder-point"
                  type="number"
                  min="0"
                  step="1"
                  value={reorderPoint}
                  onChange={(e) => setReorderPoint(e.target.value)}
                  disabled={saving}
                />
              </div>
            </div>

            {isEditMode && product && (
              <div className="rounded-md border border-border bg-muted/30 p-3 text-sm">
                <p className="font-medium text-foreground">{product.quantity_on_hand} units total</p>
                {product.quantity_unassigned > 0 && (
                  <p className="mt-0.5 text-muted-foreground">
                    · {product.quantity_unassigned} unassigned — see Putaway tab
                  </p>
                )}
              </div>
            )}

            {error && (
              <div className="rounded-md border border-destructive/20 bg-destructive/10 p-3 text-sm text-destructive">
                {error}
              </div>
            )}

            <SheetFooter className="flex-row items-center justify-between border-t border-border pt-4">
              {isEditMode ? (
                <Button
                  type="button"
                  variant="destructive"
                  size="sm"
                  onClick={() => setDeleteDialogOpen(true)}
                  disabled={saving}
                >
                  Delete
                </Button>
              ) : (
                <span />
              )}
              <div className="flex gap-2">
                <Button type="button" variant="outline" size="sm" onClick={onClose} disabled={saving}>
                  Cancel
                </Button>
                <Button type="submit" size="sm" disabled={saving}>
                  Save
                </Button>
              </div>
            </SheetFooter>
          </form>
        </SheetContent>
      </Sheet>

      {isEditMode && product && (
        <DeleteProductDialog
          open={deleteDialogOpen}
          product={product}
          onClose={() => setDeleteDialogOpen(false)}
          onDeleted={() => {
            setDeleteDialogOpen(false)
            onSaved()
          }}
        />
      )}
    </>
  )
}
