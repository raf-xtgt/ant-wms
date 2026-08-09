"use client"

import { useState } from "react"
import { TriangleAlert } from "lucide-react"
import { orderService } from "@/lib/api/service"
import type { OrderResponse } from "@/lib/api/model"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Button } from "@/components/ui/button"

interface FinalizeShippedDialogProps {
  order: OrderResponse
  onClose: () => void
  onShipped: () => void
}

/**
 * Collapses confirm-packing and mark-shipped into one action. A "picking" order
 * needs both calls; a "packed" order (e.g. a retry after mark-shipped failed
 * last time) only needs the second — the backend has no combined endpoint, so
 * this is the frontend's call to make them read as one step.
 */
export function FinalizeShippedDialog({ order, onClose, onShipped }: FinalizeShippedDialogProps) {
  const [shipping, setShipping] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const handleConfirm = async () => {
    setShipping(true)
    setError(null)
    try {
      if (order.status === "picking") {
        await orderService.confirmPacking(order.guid)
      }
      await orderService.markShipped(order.guid)
      onShipped()
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to finalize and ship this order")
      setShipping(false)
    }
  }

  return (
    <Dialog open onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="max-w-sm">
        <DialogHeader>
          <DialogTitle>Finalize &amp; Mark Shipped — {order.order_number}</DialogTitle>
          <DialogDescription>
            Confirms packing and marks this order shipped in one step. Inventory is decremented
            for everything picked.
          </DialogDescription>
        </DialogHeader>

        <p className="flex items-start gap-1.5 rounded-md border border-border bg-muted/40 p-3 text-xs text-muted-foreground">
          <TriangleAlert className="mt-0.5 size-3.5 shrink-0" />
          <span>
            FR-3.8.11 calls for generating a &quot;delivery order&quot; — there is no dedicated data
            model for one yet (no carrier or tracking fields anywhere in the schema). This action
            only transitions order status to Shipped for now.
          </span>
        </p>

        {error && (
          <div className="rounded-md border border-destructive/20 bg-destructive/10 p-3 text-sm text-destructive">
            {error}
          </div>
        )}

        <DialogFooter>
          <Button variant="outline" size="sm" onClick={onClose} disabled={shipping}>
            Cancel
          </Button>
          <Button size="sm" onClick={handleConfirm} disabled={shipping}>
            {shipping ? "Finalizing..." : "Confirm & Ship"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
