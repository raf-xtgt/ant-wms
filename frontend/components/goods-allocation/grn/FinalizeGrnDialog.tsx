"use client"

import { useState } from "react"
import { grnService } from "@/lib/api/service"
import type { GrnResponse } from "@/lib/api/model"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Button } from "@/components/ui/button"

interface FinalizeGrnDialogProps {
  grn: GrnResponse
  itemCount: number
  /** Present when the GRN is PO-linked — finalizing then runs the 2-way match first. */
  linkedPoNumber?: string | null
  onClose: () => void
  onFinalized: (grn: GrnResponse) => void
}

export function FinalizeGrnDialog({
  grn,
  itemCount,
  linkedPoNumber,
  onClose,
  onFinalized,
}: FinalizeGrnDialogProps) {
  const [finalizing, setFinalizing] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const handleFinalize = async () => {
    setFinalizing(true)
    setError(null)
    try {
      const updated = await grnService.finalize(grn.guid)
      onFinalized(updated)
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to finalize GRN")
      setFinalizing(false)
    }
  }

  return (
    <Dialog open onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="max-w-sm">
        <DialogHeader>
          <DialogTitle>Finalize &quot;{grn.grn_number}&quot;?</DialogTitle>
          <DialogDescription>
            This will lock the GRN — it can no longer be edited or deleted afterward.
          </DialogDescription>
        </DialogHeader>

        {linkedPoNumber ? (
          <div className="space-y-2 text-sm text-muted-foreground">
            <p>
              {itemCount} line item{itemCount === 1 ? "" : "s"} will be matched against{" "}
              {linkedPoNumber} before any inventory or putaway task is created:
            </p>
            <ul className="ml-4 list-disc space-y-1">
              <li>
                Lines on the PO, within ordered quantity → <strong>matched</strong>, downstream rows
                created
              </li>
              <li>
                Lines on the PO, over-received → flagged <strong>quantity_variance</strong>, rows
                still created
              </li>
              <li>
                Lines not on the PO at all → flagged <strong>receiving_exception</strong>, NO rows
                created until you resolve them
              </li>
            </ul>
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">
            {itemCount} line item{itemCount === 1 ? "" : "s"} will create unlocated inventory and{" "}
            {itemCount} putaway task{itemCount === 1 ? "" : "s"} (visible on the Putaway tab right
            after).
          </p>
        )}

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
