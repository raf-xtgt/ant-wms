"use client"

import { FileText, Lock, MoreHorizontal, Pencil, Trash2 } from "lucide-react"
import type {
  GrnResponse,
  PurchaseOrderResponse,
  WarehouseResponse,
} from "@/lib/api/model"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"

interface GrnTableProps {
  grns: GrnResponse[]
  warehouses: WarehouseResponse[]
  purchaseOrders: PurchaseOrderResponse[]
  onView: (grn: GrnResponse) => void
  onEdit: (grn: GrnResponse) => void
  onDelete: (grn: GrnResponse) => void
  /** Absent when the tab is rendered without a PO tab to jump to. */
  onOpenPurchaseOrder?: (poGuid: string) => void
}

// The operational status only starts progressing once the document is Final —
// while Draft nothing has happened to the goods yet, so the column reads "—".
const STATUS_BADGE: Record<string, { label: string; variant: "outline" | "secondary" | "default" }> = {
  uploaded: { label: "Uploaded", variant: "outline" },
  processing: { label: "Allocated", variant: "secondary" },
  completed: { label: "Completed", variant: "default" },
  cancelled: { label: "Cancelled", variant: "outline" },
}

const FINAL_TOOLTIP = "Finalized GRNs can't be edited."

function formatDate(value: string): string {
  const parsed = new Date(value)
  return Number.isNaN(parsed.getTime()) ? "—" : parsed.toISOString().slice(0, 10)
}

export function GrnTable({
  grns,
  warehouses,
  purchaseOrders,
  onView,
  onEdit,
  onDelete,
  onOpenPurchaseOrder,
}: GrnTableProps) {
  const warehouseNames = new Map(warehouses.map((w) => [w.guid, w.name]))
  const poNumbers = new Map(purchaseOrders.map((po) => [po.guid, po.po_number]))

  return (
    <table className="w-full text-left text-sm">
      <thead className="sticky top-0 bg-background">
        <tr className="border-b border-border text-xs font-medium tracking-wide text-muted-foreground uppercase">
          <th className="px-6 py-2.5">GRN Number</th>
          <th className="px-6 py-2.5">Warehouse</th>
          <th className="px-6 py-2.5">Linked PO</th>
          <th className="px-6 py-2.5">Doc Status</th>
          <th className="px-6 py-2.5">Status</th>
          <th className="px-6 py-2.5 text-right">Items</th>
          <th className="px-6 py-2.5">Created</th>
          <th className="px-6 py-2.5 text-right sr-only">Actions</th>
        </tr>
      </thead>
      <tbody>
        {grns.map((grn) => {
          const isFinal = grn.doc_status === "FINAL"
          const status = STATUS_BADGE[grn.status] ?? { label: grn.status, variant: "outline" as const }

          return (
            <tr
              key={grn.guid}
              onClick={() => onView(grn)}
              className="cursor-pointer border-b border-border/60 transition-colors hover:bg-accent/40"
            >
              <td className="px-6 py-2.5 font-medium text-foreground">{grn.grn_number}</td>
              <td className="px-6 py-2.5 text-muted-foreground">
                {(grn.warehouse_guid && warehouseNames.get(grn.warehouse_guid)) || "—"}
              </td>
              {/* "—" is an off-PO / ad hoc receipt, still fully supported. */}
              <td className="px-6 py-2.5" onClick={(e) => e.stopPropagation()}>
                {grn.po_guid ? (
                  onOpenPurchaseOrder ? (
                    <button
                      type="button"
                      onClick={() => onOpenPurchaseOrder(grn.po_guid as string)}
                      className="text-foreground underline-offset-4 hover:underline"
                    >
                      {poNumbers.get(grn.po_guid) ?? "Linked PO"}
                    </button>
                  ) : (
                    <span className="text-foreground">
                      {poNumbers.get(grn.po_guid) ?? "Linked PO"}
                    </span>
                  )
                ) : (
                  <span className="text-muted-foreground">—</span>
                )}
              </td>
              <td className="px-6 py-2.5">
                <Badge variant={isFinal ? "secondary" : "outline"}>
                  {isFinal ? <Lock className="size-3" /> : <FileText className="size-3" />}
                  {isFinal ? "Final" : "Draft"}
                </Badge>
              </td>
              <td className="px-6 py-2.5">
                {isFinal ? (
                  <Badge variant={status.variant}>{status.label}</Badge>
                ) : (
                  <span className="text-muted-foreground">—</span>
                )}
              </td>
              <td className="px-6 py-2.5 text-right tabular-nums">{grn.item_count}</td>
              <td className="px-6 py-2.5 text-muted-foreground tabular-nums">
                {formatDate(grn.created_date)}
              </td>
              <td className="px-6 py-2.5 text-right" onClick={(e) => e.stopPropagation()}>
                <DropdownMenu>
                  <DropdownMenuTrigger asChild>
                    <Button size="icon-xs" variant="ghost" aria-label={`Actions for ${grn.grn_number}`}>
                      <MoreHorizontal className="size-4" />
                    </Button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end">
                    <DropdownMenuItem onSelect={() => onView(grn)}>
                      <FileText className="size-4" />
                      View
                    </DropdownMenuItem>
                    <DropdownMenuItem
                      disabled={isFinal}
                      title={isFinal ? FINAL_TOOLTIP : undefined}
                      onSelect={() => onEdit(grn)}
                    >
                      <Pencil className="size-4" />
                      Edit
                    </DropdownMenuItem>
                    <DropdownMenuItem
                      variant="destructive"
                      disabled={isFinal}
                      title={isFinal ? FINAL_TOOLTIP : undefined}
                      onSelect={() => onDelete(grn)}
                    >
                      <Trash2 className="size-4" />
                      Delete
                    </DropdownMenuItem>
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
