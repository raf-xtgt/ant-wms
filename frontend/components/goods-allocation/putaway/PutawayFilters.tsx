"use client"

import { useEffect, useState } from "react"
import { Search } from "lucide-react"
import { warehouseService } from "@/lib/api/service"
import type { WarehouseResponse } from "@/lib/api/model"
import { Input } from "@/components/ui/input"
import { cn } from "@/lib/utils"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

type StatusFilter = "all" | "pending" | "allocated" | "stored"

interface PutawayFiltersProps {
  statusFilter: StatusFilter
  onStatusFilterChange: (status: StatusFilter) => void
  warehouseFilter: string
  onWarehouseFilterChange: (guid: string) => void
  sourceFilter: string
  onSourceFilterChange: (source: string) => void
  searchTerm: string
  onSearchTermChange: (term: string) => void
}

const STATUS_CHIPS: { key: StatusFilter; label: string }[] = [
  { key: "all", label: "All" },
  { key: "pending", label: "Unallocated" },
  { key: "allocated", label: "Pending Placement" },
  { key: "stored", label: "Placed" },
]

const ALL_WAREHOUSES_VALUE = "__all__"
const ALL_SOURCES_VALUE = "__all__"

export function PutawayFilters({
  statusFilter,
  onStatusFilterChange,
  warehouseFilter,
  onWarehouseFilterChange,
  sourceFilter,
  onSourceFilterChange,
  searchTerm,
  onSearchTermChange,
}: PutawayFiltersProps) {
  const [warehouses, setWarehouses] = useState<WarehouseResponse[]>([])

  useEffect(() => {
    warehouseService
      .list()
      .then(setWarehouses)
      .catch((err) => console.error(err))
  }, [])

  return (
    <div className="flex flex-col gap-3 border-b border-border px-6 py-3">
      <div className="flex flex-wrap items-center gap-2">
        {STATUS_CHIPS.map((chip) => (
          <button
            key={chip.key}
            type="button"
            onClick={() => onStatusFilterChange(chip.key)}
            className={cn(
              "rounded-full px-3 py-1 text-xs font-medium transition-colors",
              statusFilter === chip.key
                ? "bg-accent text-accent-foreground"
                : "text-muted-foreground hover:bg-accent/60 hover:text-foreground"
            )}
          >
            {chip.label}
          </button>
        ))}
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <div className="relative w-64">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={searchTerm}
            onChange={(e) => onSearchTermChange(e.target.value)}
            placeholder="Search SKU or name..."
            className="pl-8"
          />
        </div>

        <Select
          value={warehouseFilter || ALL_WAREHOUSES_VALUE}
          onValueChange={(value) =>
            onWarehouseFilterChange(value === ALL_WAREHOUSES_VALUE ? "" : value)
          }
        >
          <SelectTrigger className="w-48">
            <SelectValue placeholder="Warehouse" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL_WAREHOUSES_VALUE}>All Warehouses</SelectItem>
            {warehouses.map((warehouse) => (
              <SelectItem key={warehouse.guid} value={warehouse.guid}>
                {warehouse.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        <Select
          value={sourceFilter || ALL_SOURCES_VALUE}
          onValueChange={(value) => onSourceFilterChange(value === ALL_SOURCES_VALUE ? "" : value)}
        >
          <SelectTrigger className="w-44">
            <SelectValue placeholder="Source" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL_SOURCES_VALUE}>All Sources</SelectItem>
            <SelectItem value="inventory_upload">Inventory Upload</SelectItem>
            <SelectItem value="grn_item">GRN</SelectItem>
          </SelectContent>
        </Select>
      </div>
    </div>
  )
}
