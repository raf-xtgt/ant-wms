"use client"

import { Plus, Search } from "lucide-react"
import type { EntityHdrResponse, PurchaseOrderDocStatus } from "@/lib/api/model"
import { Input } from "@/components/ui/input"
import { Button } from "@/components/ui/button"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

interface PurchaseOrderToolbarProps {
  search: string
  status: string
  docStatus: PurchaseOrderDocStatus | ""
  supplierGuid: string
  suppliers: EntityHdrResponse[]
  onSearchChange: (value: string) => void
  onStatusChange: (value: string) => void
  onDocStatusChange: (value: PurchaseOrderDocStatus | "") => void
  onSupplierChange: (value: string) => void
  onNewClick: () => void
}

const ALL_VALUE = "__all__"

/**
 * Deliberately no upload affordance — POs are not part of the bulk-upload wizard
 * family; `po_number` is server-generated, never parsed from a file.
 */
export function PurchaseOrderToolbar({
  search,
  status,
  docStatus,
  supplierGuid,
  suppliers,
  onSearchChange,
  onStatusChange,
  onDocStatusChange,
  onSupplierChange,
  onNewClick,
}: PurchaseOrderToolbarProps) {
  return (
    <div className="flex flex-wrap items-center gap-3 border-b border-border px-6 py-3">
      <div className="relative w-64">
        <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
        <Input
          value={search}
          onChange={(e) => onSearchChange(e.target.value)}
          placeholder="Search PO number..."
          className="pl-8"
        />
      </div>

      <Select
        value={status || ALL_VALUE}
        onValueChange={(value) => onStatusChange(value === ALL_VALUE ? "" : value)}
      >
        <SelectTrigger className="w-44">
          <SelectValue placeholder="Status" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value={ALL_VALUE}>All Statuses</SelectItem>
          <SelectItem value="open">Open</SelectItem>
          <SelectItem value="partially_received">Partially Received</SelectItem>
          <SelectItem value="closed">Closed</SelectItem>
        </SelectContent>
      </Select>

      <Select
        value={docStatus || ALL_VALUE}
        onValueChange={(value) =>
          onDocStatusChange(value === ALL_VALUE ? "" : (value as PurchaseOrderDocStatus))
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
        value={supplierGuid || ALL_VALUE}
        onValueChange={(value) => onSupplierChange(value === ALL_VALUE ? "" : value)}
      >
        <SelectTrigger className="w-44">
          <SelectValue placeholder="Supplier" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value={ALL_VALUE}>All Suppliers</SelectItem>
          {suppliers.map((supplier) => (
            <SelectItem key={supplier.guid} value={supplier.guid}>
              {supplier.name}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>

      <div className="ml-auto">
        <Button size="sm" onClick={onNewClick}>
          <Plus className="size-4" />
          New PO
        </Button>
      </div>
    </div>
  )
}
