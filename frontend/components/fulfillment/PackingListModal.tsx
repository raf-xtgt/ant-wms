"use client"

import { useState } from "react"
import { Printer } from "lucide-react"
import { orderService } from "@/lib/api/service"
import type { OrderResponse } from "@/lib/api/model"
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Button } from "@/components/ui/button"

export interface PackingLine {
  guid: string
  product_sku: string
  product_name: string
  quantity_picked: number
}

interface PackingListModalProps {
  order: OrderResponse
  lines: PackingLine[]
  /** Read-only view once the order is already packed — Confirm has nothing left to do. */
  readOnly?: boolean
  onClose: () => void
  onConfirmed: () => void
}

export function PackingListModal({
  order,
  lines,
  readOnly = false,
  onClose,
  onConfirmed,
}: PackingListModalProps) {
  const [confirming, setConfirming] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const handleConfirm = async () => {
    setConfirming(true)
    setError(null)
    try {
      await orderService.confirmPacking(order.guid)
      onConfirmed()
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to confirm packing")
      setConfirming(false)
    }
  }

  return (
    <Dialog open onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="flex max-h-[85vh] max-w-lg flex-col">
        <DialogHeader>
          <DialogTitle>Packing List — {order.order_number}</DialogTitle>
        </DialogHeader>

        <div className="flex-1 space-y-3 overflow-y-auto">
          <p className="text-sm text-muted-foreground">Channel: {order.channel ?? "—"}</p>

          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-border text-xs font-medium tracking-wide text-muted-foreground uppercase">
                <th className="py-2">Product</th>
                <th className="w-28 py-2 text-right">Qty Packed</th>
              </tr>
            </thead>
            <tbody>
              {lines.map((line) => (
                <tr key={line.guid} className="border-b border-border/60">
                  <td className="py-2">
                    <p className="font-medium text-foreground">{line.product_sku}</p>
                    <p className="text-xs text-muted-foreground">{line.product_name}</p>
                  </td>
                  <td className="py-2 text-right tabular-nums">{line.quantity_picked}</td>
                </tr>
              ))}
            </tbody>
          </table>

          <p className="text-xs text-muted-foreground">
            Qty Packed is what was actually picked, not what was requested. There is no ship-to
            field on the order schema — Channel is the only identifying context available.
          </p>

          <Button size="xs" variant="outline" onClick={() => window.print()}>
            <Printer className="size-3.5" />
            Print / Export
          </Button>

          {error && (
            <div className="rounded-md border border-destructive/20 bg-destructive/10 p-3 text-sm text-destructive">
              {error}
            </div>
          )}
        </div>

        <DialogFooter>
          <Button variant="outline" size="sm" onClick={onClose} disabled={confirming}>
            Close
          </Button>
          {!readOnly && (
            <Button size="sm" onClick={handleConfirm} disabled={confirming}>
              {confirming ? "Confirming..." : "Confirm"}
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
