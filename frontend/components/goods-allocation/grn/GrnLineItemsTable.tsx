"use client"

import { MoreHorizontal, Pencil, Trash2 } from "lucide-react"
import type { GrnItemListResponse } from "@/lib/api/model"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"

interface GrnLineItemsTableProps {
  items: GrnItemListResponse[]
  /** Final GRNs are view-only — no row menu at all, per §3.3. */
  editable: boolean
  onEdit: (item: GrnItemListResponse) => void
  onDelete: (item: GrnItemListResponse) => void
}

function formatDate(value: string | null): string {
  if (!value) return "—"
  const parsed = new Date(value)
  return Number.isNaN(parsed.getTime()) ? "—" : parsed.toISOString().slice(0, 10)
}

export function GrnLineItemsTable({
  items,
  editable,
  onEdit,
  onDelete,
}: GrnLineItemsTableProps) {
  return (
    <table className="w-full text-left text-sm">
      <thead>
        <tr className="border-b border-border text-xs font-medium tracking-wide text-muted-foreground uppercase">
          <th className="py-2">SKU / Name</th>
          <th className="py-2">Batch</th>
          <th className="py-2">Expiry</th>
          <th className="py-2 text-right">Qty</th>
          <th className="py-2">Location</th>
          {editable && <th className="py-2 text-right sr-only">Actions</th>}
        </tr>
      </thead>
      <tbody>
        {items.map((item) => (
          <tr key={item.guid} className="border-b border-border/60 align-top">
            <td className="py-2">
              <p className="font-medium text-foreground">{item.product_sku}</p>
              <p className="text-xs text-muted-foreground">{item.product_name}</p>
            </td>
            <td className="py-2 text-muted-foreground">{item.batch_number || "—"}</td>
            <td className="py-2 text-muted-foreground tabular-nums">
              {formatDate(item.expiration_date)}
            </td>
            <td className="py-2 text-right tabular-nums">{item.quantity_received}</td>
            <td className="py-2 text-muted-foreground">{item.location_code || "—"}</td>
            {editable && (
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
                    <DropdownMenuItem onSelect={() => onEdit(item)}>
                      <Pencil className="size-4" />
                      Edit
                    </DropdownMenuItem>
                    <DropdownMenuItem variant="destructive" onSelect={() => onDelete(item)}>
                      <Trash2 className="size-4" />
                      Delete
                    </DropdownMenuItem>
                  </DropdownMenuContent>
                </DropdownMenu>
              </td>
            )}
          </tr>
        ))}
      </tbody>
    </table>
  )
}
