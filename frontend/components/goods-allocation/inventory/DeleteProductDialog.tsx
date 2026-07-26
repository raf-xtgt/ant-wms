"use client"

import { useState } from "react"
import { productService } from "@/lib/api/service"
import type { ProductResponse } from "@/lib/api/model"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Button } from "@/components/ui/button"

interface DeleteProductDialogProps {
  open: boolean
  product: ProductResponse
  onClose: () => void
  onDeleted: () => void
}

export function DeleteProductDialog({
  open,
  product,
  onClose,
  onDeleted,
}: DeleteProductDialogProps) {
  const [deleting, setDeleting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const handleDelete = async () => {
    setDeleting(true)
    setError(null)
    try {
      await productService.delete(product.guid)
      onDeleted()
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to delete product")
      setDeleting(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="max-w-sm">
        <DialogHeader>
          <DialogTitle>Delete &quot;{product.name}&quot;?</DialogTitle>
          <DialogDescription>
            {product.quantity_on_hand > 0
              ? `This product has ${product.quantity_on_hand} units on hand. Deleting it will also remove its inventory records. This cannot be undone.`
              : "This cannot be undone."}
          </DialogDescription>
        </DialogHeader>

        {error && (
          <div className="rounded-md border border-destructive/20 bg-destructive/10 p-3 text-sm text-destructive">
            {error}
          </div>
        )}

        <DialogFooter>
          <Button variant="outline" size="sm" onClick={onClose} disabled={deleting}>
            Cancel
          </Button>
          <Button variant="destructive" size="sm" onClick={handleDelete} disabled={deleting}>
            Delete
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
