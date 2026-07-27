"use client"

import { useState } from "react"
import { Info } from "lucide-react"
import { grnService } from "@/lib/api/service"
import type { GrnResponse, WarehouseResponse } from "@/lib/api/model"
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Button } from "@/components/ui/button"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

interface NewGrnDrawerProps {
  warehouses: WarehouseResponse[]
  onClose: () => void
  onCreated: (grn: GrnResponse) => void
}

export function NewGrnDrawer({ warehouses, onClose, onCreated }: NewGrnDrawerProps) {
  const [warehouseGuid, setWarehouseGuid] = useState("")
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const handleCreate = async () => {
    if (!warehouseGuid) {
      setError("Please select a warehouse")
      return
    }
    setSaving(true)
    setError(null)
    try {
      const grn = await grnService.create({ warehouse_guid: warehouseGuid })
      onCreated(grn)
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to create GRN")
      setSaving(false)
    }
  }

  return (
    <Dialog open onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="max-w-sm">
        <DialogHeader>
          <DialogTitle>New GRN</DialogTitle>
        </DialogHeader>

        <div className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="new-grn-warehouse">Warehouse *</Label>
            <Select value={warehouseGuid} onValueChange={setWarehouseGuid}>
              <SelectTrigger id="new-grn-warehouse" className="w-full">
                <SelectValue placeholder="Select a warehouse" />
              </SelectTrigger>
              <SelectContent>
                {warehouses.map((warehouse) => (
                  <SelectItem key={warehouse.guid} value={warehouse.guid}>
                    {warehouse.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
            <Info className="mt-0.5 size-3.5 shrink-0" />
            <span>
              GRN number is generated automatically (e.g. GRN-10001). You&apos;ll add line items
              next.
            </span>
          </p>

          {error && (
            <div className="rounded-md border border-destructive/20 bg-destructive/10 p-3 text-sm text-destructive">
              {error}
            </div>
          )}
        </div>

        <DialogFooter>
          <Button variant="outline" size="sm" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button size="sm" onClick={handleCreate} disabled={saving}>
            {saving ? "Creating..." : "Create"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
