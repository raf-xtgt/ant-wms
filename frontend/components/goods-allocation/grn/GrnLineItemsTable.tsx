"use client"

import { AlertTriangle, Check, MoreHorizontal, Pencil, Trash2, X } from "lucide-react"
import type { GrnItemListResponse, GrnMatchStatus } from "@/lib/api/model"
import { Badge } from "@/components/ui/badge"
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
  /**
   * Only a finalized, PO-linked GRN has a match to show. On an off-PO GRN the
   * column is absent entirely rather than rendered empty (§4.3).
   */
  showMatch?: boolean
  linkedPoNumber?: string | null
  onEdit: (item: GrnItemListResponse) => void
  onDelete: (item: GrnItemListResponse) => void
}

const MATCH_BADGE: Record<
  GrnMatchStatus,
  { label: string; variant: "secondary" | "outline" | "destructive"; Icon: typeof Check }
> = {
  matched: { label: "Matched", variant: "secondary", Icon: Check },
  quantity_variance: { label: "Quantity Variance", variant: "outline", Icon: AlertTriangle },
  receiving_exception: { label: "Receiving Exception", variant: "destructive", Icon: X },
}

function formatDate(value: string | null): string {
  if (!value) return "—"
  const parsed = new Date(value)
  return Number.isNaN(parsed.getTime()) ? "—" : parsed.toISOString().slice(0, 10)
}

export function GrnLineItemsTable({
  items,
  editable,
  showMatch = false,
  linkedPoNumber,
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
          {showMatch && <th className="py-2 pl-4">Match</th>}
          <th className="py-2 pl-4">Location</th>
          {editable && <th className="py-2 text-right sr-only">Actions</th>}
        </tr>
      </thead>
      <tbody>
        {items.map((item) => {
          const match = item.match_status ? MATCH_BADGE[item.match_status] : null
          const MatchIcon = match?.Icon
          const isException = item.match_status === "receiving_exception"

          return (
            <tr key={item.guid} className="border-b border-border/60 align-top">
              <td className="py-2">
                <p className="font-medium text-foreground">{item.product_sku}</p>
                <p className="text-xs text-muted-foreground">{item.product_name}</p>
                {showMatch && isException && (
                  <p className="mt-1 text-xs text-destructive">
                    Not on {linkedPoNumber ?? "the linked PO"} — no inventory/putaway task created.
                  </p>
                )}
              </td>
              <td className="py-2 text-muted-foreground">{item.batch_number || "—"}</td>
              <td className="py-2 text-muted-foreground tabular-nums">
                {formatDate(item.expiration_date)}
              </td>
              <td className="py-2 text-right tabular-nums">{item.quantity_received}</td>
              {showMatch && (
                <td className="py-2 pl-4">
                  {match && MatchIcon ? (
                    <Badge variant={match.variant}>
                      <MatchIcon className="size-3" />
                      {match.label}
                    </Badge>
                  ) : (
                    <span className="text-muted-foreground">—</span>
                  )}
                </td>
              )}
              <td className="py-2 pl-4 text-muted-foreground">
                {/* An exception line never got a location — and never will, until
                    the exception is resolved. */}
                {item.location_code || (showMatch && isException ? "Not placed" : "—")}
              </td>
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
          )
        })}
      </tbody>
    </table>
  )
}
