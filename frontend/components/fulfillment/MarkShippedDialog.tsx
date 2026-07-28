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

interface MarkShippedDialogProps {
  order: OrderResponse
  onClose: () => void
  onShipped: () => void
}

export function MarkShippedDialog({ order, onClose, onShipped }: MarkShippedDialogProps) {
  const [shipping, setShipping] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const handleShip = async () => {
    setShipping(true)
    setError(null)
    try {
      await orderService.markShipped(order.guid)
      onShipped()
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to mark order shipped")
      setShipping(false)
    }
  }

  return (
    <Dialog open onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="max-w-sm">
        <DialogHeader>
          <DialogTitle>Mark Order Shipped — {order.order_number}</DialogTitle>
          <DialogDescription>
            Confirm this order has been packed and handed off for delivery.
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
          <Button size="sm" onClick={handleShip} disabled={shipping}>
            {shipping ? "Shipping..." : "Mark Shipped"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
