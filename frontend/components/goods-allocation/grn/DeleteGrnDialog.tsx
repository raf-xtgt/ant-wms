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

interface DeleteGrnDialogProps {
  grn: GrnResponse
  /** Overrides grn.item_count when the caller has a fresher number (the detail sheet does). */
  itemCount?: number
  onClose: () => void
  onDeleted: () => void
}

/**
 * Only ever reachable while the GRN is a Draft — deleting a Final GRN would
 * orphan the inventory and putaway rows it already created, so the backend
 * rejects it with a 409 and the UI hides the action entirely.
 */
export function DeleteGrnDialog({ grn, itemCount, onClose, onDeleted }: DeleteGrnDialogProps) {
  const [deleting, setDeleting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const count = itemCount ?? grn.item_count

  const handleDelete = async () => {
    setDeleting(true)
    setError(null)
    try {
      await grnService.delete(grn.guid)
      onDeleted()
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to delete GRN")
      setDeleting(false)
    }
  }

  return (
    <Dialog open onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="max-w-sm">
        <DialogHeader>
          <DialogTitle>Delete &quot;{grn.grn_number}&quot;?</DialogTitle>
          <DialogDescription>
            {count > 0
              ? `This draft GRN has ${count} line item${count === 1 ? "" : "s"}. Deleting it removes them too. This cannot be undone.`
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
