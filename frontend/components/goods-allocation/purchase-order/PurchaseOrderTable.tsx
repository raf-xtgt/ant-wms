"use client"

import {
  CheckCircle2,
  Circle,
  CircleDot,
  FileText,
  Lock,
  MoreHorizontal,
  Pencil,
  Plus,
  Receipt,
  Trash2,
} from "lucide-react"
import type {
  EntityHdrResponse,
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

interface PurchaseOrderTableProps {
  purchaseOrders: PurchaseOrderResponse[]
  suppliers: EntityHdrResponse[]
  warehouses: WarehouseResponse[]
  onView: (po: PurchaseOrderResponse) => void
  onEdit: (po: PurchaseOrderResponse) => void
  onDelete: (po: PurchaseOrderResponse) => void
}

// The operational status is derived by the matching step, so it only starts
// meaning something once the document is Final — while Draft nothing can have
// matched against the PO yet and the column reads "—".
const STATUS_BADGE: Record<
  string,
  { label: string; variant: "outline" | "secondary" | "default"; Icon: typeof Circle }
> = {
  open: { label: "Open", variant: "outline", Icon: Circle },
  partially_received: { label: "Partially Received", variant: "secondary", Icon: CircleDot },
  closed: { label: "Closed", variant: "default", Icon: CheckCircle2 },
}

const FINAL_TOOLTIP = "Finalized POs can't be edited."

function formatDate(value: string): string {
  const parsed = new Date(value)
  return Number.isNaN(parsed.getTime()) ? "—" : parsed.toISOString().slice(0, 10)
}

/** Shown on a first visit with no POs at all — not when filters merely match nothing. */
export function PurchaseOrderEmptyState({ onNewClick }: { onNewClick: () => void }) {
  return (
    <div className="flex flex-1 items-center justify-center p-6">
      <div className="flex max-w-sm flex-col items-center gap-3 rounded-lg border border-dashed border-border p-8 text-center">
        <Receipt className="size-8 text-muted-foreground" />
        <div>
          <p className="text-sm font-medium text-foreground">No purchase orders yet</p>
          <p className="mt-1 text-sm text-muted-foreground">
            Create a PO to track what&apos;s expected from a supplier before goods arrive.
          </p>
        </div>
        <Button size="sm" onClick={onNewClick}>
          <Plus className="size-4" />
          New PO
        </Button>
      </div>
    </div>
  )
}

export function PurchaseOrderTable({
  purchaseOrders,
  suppliers,
  warehouses,
  onView,
  onEdit,
  onDelete,
}: PurchaseOrderTableProps) {
  const supplierNames = new Map(suppliers.map((s) => [s.guid, s.name]))
  const warehouseNames = new Map(warehouses.map((w) => [w.guid, w.name]))

  return (
    <table className="w-full text-left text-sm">
      <thead className="sticky top-0 bg-background">
        <tr className="border-b border-border text-xs font-medium tracking-wide text-muted-foreground uppercase">
          <th className="px-6 py-2.5">PO Number</th>
          <th className="px-6 py-2.5">Supplier</th>
          <th className="px-6 py-2.5">Warehouse</th>
          <th className="px-6 py-2.5">Doc Status</th>
          <th className="px-6 py-2.5">Status</th>
          <th className="px-6 py-2.5 text-right">Items</th>
          <th className="px-6 py-2.5">Created</th>
          <th className="px-6 py-2.5 text-right sr-only">Actions</th>
        </tr>
      </thead>
      <tbody>
        {purchaseOrders.map((po) => {
          const isFinal = po.doc_status === "FINAL"
          const status = STATUS_BADGE[po.status] ?? {
            label: po.status,
            variant: "outline" as const,
            Icon: Circle,
          }
          const StatusIcon = status.Icon

          return (
            <tr
              key={po.guid}
              onClick={() => onView(po)}
              className="cursor-pointer border-b border-border/60 transition-colors hover:bg-accent/40"
            >
              <td className="px-6 py-2.5 font-medium text-foreground">{po.po_number}</td>
              <td className="px-6 py-2.5 text-muted-foreground">
                {supplierNames.get(po.supplier_entity_guid) || "—"}
              </td>
              <td className="px-6 py-2.5 text-muted-foreground">
                {warehouseNames.get(po.warehouse_guid) || "—"}
              </td>
              <td className="px-6 py-2.5">
                <Badge variant={isFinal ? "secondary" : "outline"}>
                  {isFinal ? <Lock className="size-3" /> : <FileText className="size-3" />}
                  {isFinal ? "Final" : "Draft"}
                </Badge>
              </td>
              <td className="px-6 py-2.5">
                {isFinal ? (
                  <Badge variant={status.variant}>
                    <StatusIcon className="size-3" />
                    {status.label}
                  </Badge>
                ) : (
                  <span className="text-muted-foreground">—</span>
                )}
              </td>
              <td className="px-6 py-2.5 text-right tabular-nums">{po.item_count}</td>
              <td className="px-6 py-2.5 text-muted-foreground tabular-nums">
                {formatDate(po.created_date)}
              </td>
              <td className="px-6 py-2.5 text-right" onClick={(e) => e.stopPropagation()}>
                <DropdownMenu>
                  <DropdownMenuTrigger asChild>
                    <Button
                      size="icon-xs"
                      variant="ghost"
                      aria-label={`Actions for ${po.po_number}`}
                    >
                      <MoreHorizontal className="size-4" />
                    </Button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end">
                    <DropdownMenuItem onSelect={() => onView(po)}>
                      <FileText className="size-4" />
                      View
                    </DropdownMenuItem>
                    <DropdownMenuItem
                      disabled={isFinal}
                      title={isFinal ? FINAL_TOOLTIP : undefined}
                      onSelect={() => onEdit(po)}
                    >
                      <Pencil className="size-4" />
                      Edit
                    </DropdownMenuItem>
                    <DropdownMenuItem
                      variant="destructive"
                      disabled={isFinal}
                      title={isFinal ? FINAL_TOOLTIP : undefined}
                      onSelect={() => onDelete(po)}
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
