"use client"

import { useState } from "react"
import { purchaseOrderService } from "@/lib/api/service"
import type { PurchaseOrderResponse } from "@/lib/api/model"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Button } from "@/components/ui/button"

interface FinalizePurchaseOrderDialogProps {
  purchaseOrder: PurchaseOrderResponse
  onClose: () => void
  onFinalized: (po: PurchaseOrderResponse) => void
}

/**
 * The copy here differs from the GRN's on purpose: finalizing a PO creates no
 * downstream Postgres rows at all (FR-3.13.2). It only produces an expectation
 * to match against later, when a linked GRN is finalized.
 */
export function FinalizePurchaseOrderDialog({
  purchaseOrder,
  onClose,
  onFinalized,
}: FinalizePurchaseOrderDialogProps) {
  const [finalizing, setFinalizing] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const handleFinalize = async () => {
    setFinalizing(true)
    setError(null)
    try {
      onFinalized(await purchaseOrderService.finalize(purchaseOrder.guid))
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to finalize purchase order")
      setFinalizing(false)
    }
  }

  return (
    <Dialog open onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="max-w-sm">
        <DialogHeader>
          <DialogTitle>Finalize &quot;{purchaseOrder.po_number}&quot;?</DialogTitle>
          <DialogDescription>
            This will lock the PO — line items can no longer be edited or deleted afterward.
          </DialogDescription>
        </DialogHeader>

        <p className="text-sm text-muted-foreground">
          No inventory or putaway tasks are created by this action. Goods will be matched against
          this PO once a linked GRN is finalized.
        </p>

        {error && (
          <div className="rounded-md border border-destructive/20 bg-destructive/10 p-3 text-sm text-destructive">
            {error}
          </div>
        )}

        <DialogFooter>
          <Button variant="outline" size="sm" onClick={onClose} disabled={finalizing}>
            Cancel
          </Button>
          <Button size="sm" onClick={handleFinalize} disabled={finalizing}>
            {finalizing ? "Finalizing..." : "Finalize"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
