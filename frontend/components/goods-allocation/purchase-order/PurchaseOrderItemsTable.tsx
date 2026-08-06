"use client"

import { Link2, MoreHorizontal, Pencil, Trash2 } from "lucide-react"
import type { PurchaseOrderItemListResponse } from "@/lib/api/model"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"

interface PurchaseOrderItemsTableProps {
  items: PurchaseOrderItemListResponse[]
  /** Draft POs get Edit/Delete; Final ones are view-only, per §3.3. */
  editable: boolean
  onEdit: (item: PurchaseOrderItemListResponse) => void
  onDelete: (item: PurchaseOrderItemListResponse) => void
  onViewMatchedGrns: (item: PurchaseOrderItemListResponse) => void
}

/**
 * Per-line variance and exception badges deliberately live on the GRN side, not
 * here (§3.3): a PO item only ever shows matched progress accumulating, since
 * the anomaly happened on the receipt, not on the order.
 */
export function PurchaseOrderItemsTable({
  items,
  editable,
  onEdit,
  onDelete,
  onViewMatchedGrns,
}: PurchaseOrderItemsTableProps) {
  return (
    <table className="w-full text-left text-sm">
      <thead>
        <tr className="border-b border-border text-xs font-medium tracking-wide text-muted-foreground uppercase">
          <th className="py-2">SKU / Name</th>
          <th className="py-2 text-right">Qty Ordered</th>
          <th className="py-2 text-right">Qty Received</th>
          {!editable && <th className="py-2 pl-4">Progress</th>}
          <th className="py-2 text-right sr-only">Actions</th>
        </tr>
      </thead>
      <tbody>
        {items.map((item) => {
          const percent =
            item.quantity_ordered > 0
              ? Math.min(
                  100,
                  Math.round((item.quantity_received / item.quantity_ordered) * 100)
                )
              : 0

          return (
            <tr key={item.guid} className="border-b border-border/60 align-top">
              <td className="py-2">
                <p className="font-medium text-foreground">{item.product_sku}</p>
                <p className="text-xs text-muted-foreground">{item.product_name}</p>
              </td>
              <td className="py-2 text-right tabular-nums">{item.quantity_ordered}</td>
              <td className="py-2 text-right tabular-nums">
                {/* Nothing can have matched against a Draft PO yet. */}
                {editable ? (
                  <span className="text-muted-foreground">—</span>
                ) : (
                  item.quantity_received
                )}
              </td>
              {!editable && (
                <td className="py-2 pl-4">
                  <div className="flex items-center gap-2">
                    <div className="h-1.5 w-20 overflow-hidden rounded-full bg-muted">
                      <div
                        className="h-full rounded-full bg-primary"
                        style={{ width: `${percent}%` }}
                      />
                    </div>
                    <span className="text-xs text-muted-foreground tabular-nums">{percent}%</span>
                  </div>
                </td>
              )}
              <td className="py-2 text-right">
                <DropdownMenu>
                  <DropdownMenuTrigger asChild>
                    <Button
                      size="icon-xs"
                      variant="ghost"
                      aria-label={`Actions for ${item.product_sku}`}
                    >
                      <MoreHorizontal className="size-4" />
                    </Button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end">
                    {editable ? (
                      <>
                        <DropdownMenuItem onSelect={() => onEdit(item)}>
                          <Pencil className="size-4" />
                          Edit
                        </DropdownMenuItem>
                        <DropdownMenuItem variant="destructive" onSelect={() => onDelete(item)}>
                          <Trash2 className="size-4" />
                          Delete
                        </DropdownMenuItem>
                      </>
                    ) : (
                      <DropdownMenuItem onSelect={() => onViewMatchedGrns(item)}>
                        <Link2 className="size-4" />
                        View matched GRNs
                      </DropdownMenuItem>
                    )}
                  </DropdownMenuContent>
                </DropdownMenu>
              </td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}
