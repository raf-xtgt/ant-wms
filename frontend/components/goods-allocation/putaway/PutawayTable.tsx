"use client"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import type {
  ProductResponse,
  PutawayTaskResponse,
  WhLayoutNodeLocationResponse,
} from "@/lib/api/model"

interface PutawayTableProps {
  tasks: PutawayTaskResponse[]
  productMap: Map<string, ProductResponse>
  locationMap: Map<string, WhLayoutNodeLocationResponse>
  onAssign: (task: PutawayTaskResponse) => void
  onConfirm: (task: PutawayTaskResponse) => void
  onViewDetails: (task: PutawayTaskResponse) => void
}

const STATUS_BADGE: Record<string, { label: string; variant: "outline" | "secondary" | "default" }> = {
  pending: { label: "Unallocated", variant: "outline" },
  allocated: { label: "Pending Placement", variant: "secondary" },
  stored: { label: "Placed", variant: "default" },
  completed: { label: "Placed", variant: "default" },
}

function resolveLocationCode(
  task: PutawayTaskResponse,
  locationMap: Map<string, WhLayoutNodeLocationResponse>
): string {
  const guid =
    task.status === "pending"
      ? null
      : task.status === "allocated"
        ? task.suggested_location_guid
        : (task.confirmed_location_guid ?? task.suggested_location_guid)
  if (!guid) return "— Unassigned"
  return locationMap.get(guid)?.location_code ?? "— Unassigned"
}

export function PutawayTable({
  tasks,
  productMap,
  locationMap,
  onAssign,
  onConfirm,
  onViewDetails,
}: PutawayTableProps) {
  return (
    <table className="w-full text-left text-sm">
      <thead className="sticky top-0 bg-background">
        <tr className="border-b border-border text-xs font-medium tracking-wide text-muted-foreground uppercase">
          <th className="px-6 py-2.5">SKU / Name</th>
          <th className="px-6 py-2.5 text-right">Qty</th>
          <th className="px-6 py-2.5">Source</th>
          <th className="px-6 py-2.5">Status</th>
          <th className="px-6 py-2.5">Location</th>
          <th className="px-6 py-2.5 text-right">Actions</th>
        </tr>
      </thead>
      <tbody>
        {tasks.map((task) => {
          const product = productMap.get(task.product_guid)
          const badge = STATUS_BADGE[task.status] ?? { label: task.status, variant: "outline" as const }
          const locationCode = resolveLocationCode(task, locationMap)

          return (
            <tr
              key={task.guid}
              className="cursor-pointer border-b border-border/60 transition-colors hover:bg-accent/40"
              onClick={() => onViewDetails(task)}
            >
              <td className="px-6 py-2.5">
                <p className="font-medium text-foreground">{product?.sku ?? task.product_guid}</p>
                <p className="text-xs text-muted-foreground">{product?.name ?? "—"}</p>
              </td>
              <td className="px-6 py-2.5 text-right tabular-nums">{task.quantity}</td>
              <td className="px-6 py-2.5 text-muted-foreground">{task.source_label ?? "—"}</td>
              <td className="px-6 py-2.5">
                <Badge variant={badge.variant}>{badge.label}</Badge>
              </td>
              <td className="px-6 py-2.5 text-muted-foreground">{locationCode}</td>
              <td className="px-6 py-2.5 text-right" onClick={(e) => e.stopPropagation()}>
                {task.status === "pending" && (
                  <Button size="xs" variant="outline" onClick={() => onAssign(task)}>
                    Assign Location
                  </Button>
                )}
                {task.status === "allocated" && (
                  <div className="flex justify-end gap-1.5">
                    <Button size="xs" variant="outline" onClick={() => onAssign(task)}>
                      Reassign
                    </Button>
                    <Button size="xs" onClick={() => onConfirm(task)}>
                      Confirm Placement
                    </Button>
                  </div>
                )}
                {(task.status === "stored" || task.status === "completed") && (
                  <Button size="xs" variant="outline" onClick={() => onViewDetails(task)}>
                    View Details
                  </Button>
                )}
              </td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}
