"use client"

import { cn } from "@/lib/utils"

type StatusFilter = "all" | "pending" | "allocated" | "stored"

interface PutawaySummaryTilesProps {
  total: number
  unallocated: number
  pendingPlacement: number
  placed: number
  activeStatus: StatusFilter
  onSelectStatus: (status: StatusFilter) => void
}

export function PutawaySummaryTiles({
  total,
  unallocated,
  pendingPlacement,
  placed,
  activeStatus,
  onSelectStatus,
}: PutawaySummaryTilesProps) {
  const tiles: { key: StatusFilter; label: string; value: number }[] = [
    { key: "all", label: "Total Tasks", value: total },
    { key: "pending", label: "Unallocated", value: unallocated },
    { key: "allocated", label: "Pending Placement", value: pendingPlacement },
    { key: "stored", label: "Placed", value: placed },
  ]

  return (
    <div className="grid grid-cols-2 gap-3 border-b border-border px-6 py-4 sm:grid-cols-4">
      {tiles.map((tile) => (
        <button
          key={tile.key}
          type="button"
          onClick={() => onSelectStatus(tile.key)}
          className={cn(
            "rounded-lg border p-3 text-left transition-colors",
            activeStatus === tile.key
              ? "border-primary bg-primary/5"
              : "border-border hover:bg-accent/40"
          )}
        >
          <p className="text-xs font-medium text-muted-foreground">{tile.label}</p>
          <p className="mt-1 text-xl font-semibold text-foreground">{tile.value}</p>
        </button>
      ))}
    </div>
  )
}
