"use client"

import { useEffect, useState } from "react"
import { TriangleAlert } from "lucide-react"
import { orderService } from "@/lib/api/service"
import type { OrderDiscrepancyReportResponse, OrderResponse } from "@/lib/api/model"
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Button } from "@/components/ui/button"

interface DiscrepancyReportModalProps {
  order: OrderResponse
  onClose: () => void
  /** [Proceed] is not itself a state change — packing confirmation is the real gate. */
  onProceed: () => void
}

export function DiscrepancyReportModal({
  order,
  onClose,
  onProceed,
}: DiscrepancyReportModalProps) {
  const [report, setReport] = useState<OrderDiscrepancyReportResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    orderService
      .getDiscrepancyReport(order.guid)
      .then(setReport)
      .catch((err: unknown) =>
        setError(err instanceof Error ? err.message : "Failed to load discrepancy report")
      )
      .finally(() => setLoading(false))
  }, [order.guid])

  const shortCount = report?.items.filter((item) => item.delta < 0).length ?? 0

  return (
    <Dialog open onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="flex max-h-[85vh] max-w-lg flex-col">
        <DialogHeader>
          <DialogTitle>Discrepancy Report — {order.order_number}</DialogTitle>
        </DialogHeader>

        <div className="flex-1 overflow-y-auto">
          {loading ? (
            <p className="py-6 text-center text-sm text-muted-foreground">Loading...</p>
          ) : error ? (
            <div className="rounded-md border border-destructive/20 bg-destructive/10 p-3 text-sm text-destructive">
              {error}
            </div>
          ) : (
            <>
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b border-border text-xs font-medium tracking-wide text-muted-foreground uppercase">
                    <th className="py-2">Product</th>
                    <th className="w-24 py-2 text-right">Requested</th>
                    <th className="w-20 py-2 text-right">Picked</th>
                    <th className="w-20 py-2 text-right">Δ</th>
                  </tr>
                </thead>
                <tbody>
                  {report?.items.map((item) => (
                    <tr key={item.product_guid} className="border-b border-border/60">
                      <td className="py-2">
                        <p className="font-medium text-foreground">{item.product_sku}</p>
                        <p className="text-xs text-muted-foreground">{item.product_name}</p>
                      </td>
                      <td className="py-2 text-right tabular-nums">{item.quantity_requested}</td>
                      <td className="py-2 text-right tabular-nums">{item.quantity_picked}</td>
                      <td className="py-2 text-right tabular-nums">
                        {item.delta < 0 ? (
                          <span className="inline-flex items-center gap-1 text-destructive">
                            <TriangleAlert className="size-3.5" />
                            {item.delta}
                          </span>
                        ) : item.delta > 0 ? (
                          <span className="text-muted-foreground">+{item.delta}</span>
                        ) : (
                          <span className="text-muted-foreground">—</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>

              {report?.has_shortages ? (
                <p className="mt-3 flex items-center gap-1.5 text-sm text-destructive">
                  <TriangleAlert className="size-4 shrink-0" />
                  {shortCount} item{shortCount === 1 ? "" : "s"} short — review before packing.
                </p>
              ) : (
                <p className="mt-3 text-sm text-muted-foreground">
                  Everything requested was picked in full.
                </p>
              )}
              <p className="mt-2 text-xs text-muted-foreground">
                Short-picked orders can still ship partial in this phase — there is no backorder or
                split-shipment handling.
              </p>
            </>
          )}
        </div>

        <DialogFooter>
          <Button variant="outline" size="sm" onClick={onClose}>
            Close
          </Button>
          <Button size="sm" onClick={onProceed} disabled={loading || Boolean(error)}>
            Proceed
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
