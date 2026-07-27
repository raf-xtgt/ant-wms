"use client"

import { Plus, Search, Upload } from "lucide-react"
import type { GrnDocStatus, WarehouseResponse } from "@/lib/api/model"
import { Input } from "@/components/ui/input"
import { Button } from "@/components/ui/button"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

interface GrnToolbarProps {
  search: string
  docStatus: GrnDocStatus | ""
  warehouseGuid: string
  warehouses: WarehouseResponse[]
  onSearchChange: (value: string) => void
  onDocStatusChange: (value: GrnDocStatus | "") => void
  onWarehouseChange: (value: string) => void
  onUploadClick: () => void
  onNewClick: () => void
}

const ALL_VALUE = "__all__"

export function GrnToolbar({
  search,
  docStatus,
  warehouseGuid,
  warehouses,
  onSearchChange,
  onDocStatusChange,
  onWarehouseChange,
  onUploadClick,
  onNewClick,
}: GrnToolbarProps) {
  return (
    <div className="flex flex-wrap items-center gap-3 border-b border-border px-6 py-3">
      <div className="relative w-64">
        <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
        <Input
          value={search}
          onChange={(e) => onSearchChange(e.target.value)}
          placeholder="Search GRN number..."
          className="pl-8"
        />
      </div>

      <Select
        value={docStatus || ALL_VALUE}
        onValueChange={(value) =>
          onDocStatusChange(value === ALL_VALUE ? "" : (value as GrnDocStatus))
        }
      >
        <SelectTrigger className="w-40">
          <SelectValue placeholder="Doc Status" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value={ALL_VALUE}>All Doc Statuses</SelectItem>
          <SelectItem value="DRAFT">Draft</SelectItem>
          <SelectItem value="FINAL">Final</SelectItem>
        </SelectContent>
      </Select>

      <Select
        value={warehouseGuid || ALL_VALUE}
        onValueChange={(value) => onWarehouseChange(value === ALL_VALUE ? "" : value)}
      >
        <SelectTrigger className="w-44">
          <SelectValue placeholder="Warehouse" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value={ALL_VALUE}>All Warehouses</SelectItem>
          {warehouses.map((warehouse) => (
            <SelectItem key={warehouse.guid} value={warehouse.guid}>
              {warehouse.name}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>

      <div className="ml-auto flex items-center gap-2">
        <Button variant="outline" size="sm" onClick={onUploadClick}>
          <Upload className="size-4" />
          Upload GRN
        </Button>
        <Button size="sm" onClick={onNewClick}>
          <Plus className="size-4" />
          New GRN
        </Button>
      </div>
    </div>
  )
}
