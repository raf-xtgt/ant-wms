"use client"

import { Sparkles } from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import type { PutawayTaskBoardItem } from "@/lib/api/model"

interface PutawayTableProps {
  tasks: PutawayTaskBoardItem[]
  selectedGuids: Set<string>
  onToggleSelect: (guid: string) => void
  onToggleSelectAll: () => void
  onAssign: (task: PutawayTaskBoardItem) => void
  onConfirm: (task: PutawayTaskBoardItem) => void
  onViewDetails: (task: PutawayTaskBoardItem) => void
}

const STATUS_BADGE: Record<string, { label: string; variant: "outline" | "secondary" | "default" }> = {
  pending: { label: "Unallocated", variant: "outline" },
  allocated: { label: "Pending Placement", variant: "secondary" },
  stored: { label: "Placed", variant: "default" },
  completed: { label: "Placed", variant: "default" },
}

function resolveLocationCode(task: PutawayTaskBoardItem): string {
  // The proposal has its own column now (AI Suggested Location), so this one
  // stays strictly "where the stock actually is" — unset until a human
  // confirms placement, not the moment the agent proposes one.
  return task.confirmed_location_code ?? "— Unassigned"
}

export function PutawayTable({
  tasks,
  selectedGuids,
  onToggleSelect,
  onToggleSelectAll,
  onAssign,
  onConfirm,
  onViewDetails,
}: PutawayTableProps) {
  // Only unallocated tasks are eligible for bulk assign — anything already
  // allocated or placed has moved past the point that action applies to.
  const selectableGuids = tasks.filter((t) => t.status === "pending").map((t) => t.guid)
  const allSelected =
    selectableGuids.length > 0 && selectableGuids.every((guid) => selectedGuids.has(guid))

  return (
    <table className="w-full text-left text-sm">
      <thead className="sticky top-0 bg-background">
        <tr className="border-b border-border text-xs font-medium tracking-wide text-muted-foreground uppercase">
          <th className="w-10 px-6 py-2.5">
            {selectableGuids.length > 0 && (
              <input
                type="checkbox"
                className="size-3.5 cursor-pointer accent-primary"
                checked={allSelected}
                onChange={onToggleSelectAll}
                aria-label="Select all unallocated tasks"
              />
            )}
          </th>
          <th className="px-6 py-2.5">SKU / Name</th>
          <th className="px-6 py-2.5 text-right">Qty</th>
          <th className="px-6 py-2.5">Source</th>
          <th className="px-6 py-2.5">Status</th>
          <th className="px-6 py-2.5">
            <span className="inline-flex items-center gap-1">
              <Sparkles className="size-3 shrink-0 text-violet-500" />
              AI Suggested Location
            </span>
          </th>
          <th className="px-6 py-2.5">Location</th>
          <th className="px-6 py-2.5 text-right">Actions</th>
        </tr>
      </thead>
      <tbody>
        {tasks.map((task) => {
          const badge = STATUS_BADGE[task.status] ?? { label: task.status, variant: "outline" as const }
          const locationCode = resolveLocationCode(task)

          return (
            <tr
              key={task.guid}
              className="cursor-pointer border-b border-border/60 transition-colors hover:bg-accent/40"
              onClick={() => onViewDetails(task)}
            >
              <td className="px-6 py-2.5" onClick={(e) => e.stopPropagation()}>
                {task.status === "pending" && (
                  <input
                    type="checkbox"
                    className="size-3.5 cursor-pointer accent-primary"
                    checked={selectedGuids.has(task.guid)}
                    onChange={() => onToggleSelect(task.guid)}
                    aria-label={`Select ${task.product_sku}`}
                  />
                )}
              </td>
              <td className="px-6 py-2.5">
                <p className="flex items-center gap-1.5 font-medium text-foreground">
                  {task.product_sku}
                  {/* Glance-level "this one got an AI assist" — the rationale
                      lives in the drawer and the assign modal. */}
                  {task.ai_confidence !== null && (
                    <Sparkles className="size-3 shrink-0 text-violet-500" />
                  )}
                </p>
                <p className="text-xs text-muted-foreground">{task.product_name}</p>
              </td>
              <td className="px-6 py-2.5 text-right tabular-nums">{task.quantity}</td>
              <td className="px-6 py-2.5 text-muted-foreground">{task.source_label ?? "—"}</td>
              <td className="px-6 py-2.5">
                <Badge variant={badge.variant}>{badge.label}</Badge>
              </td>
              <td className="px-6 py-2.5 text-muted-foreground">
                {task.suggested_location_code ?? "—"}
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
