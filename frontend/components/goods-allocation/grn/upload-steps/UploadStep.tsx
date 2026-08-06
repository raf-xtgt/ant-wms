"use client"

import { useEffect, useRef, useState } from "react"
import { Info, UploadCloud } from "lucide-react"
import { grnImportJobService, warehouseService } from "@/lib/api/service"
import type { GrnColumnPreviewResponse, WarehouseResponse } from "@/lib/api/model"
import { cn } from "@/lib/utils"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

interface UploadStepProps {
  warehouseGuid: string
  poNumber: string
  onWarehouseChange: (guid: string) => void
  onPoNumberChange: (poNumber: string) => void
  onUploaded: (preview: GrnColumnPreviewResponse) => void
  onCancel: () => void
}

const ACCEPTED_EXTENSIONS = [".csv", ".xlsx"]

function isAcceptedFile(candidate: File): boolean {
  const lower = candidate.name.toLowerCase()
  return ACCEPTED_EXTENSIONS.some((ext) => lower.endsWith(ext))
}

export function UploadStep({
  warehouseGuid,
  poNumber,
  onWarehouseChange,
  onPoNumberChange,
  onUploaded,
  onCancel,
}: UploadStepProps) {
  const [warehouses, setWarehouses] = useState<WarehouseResponse[]>([])
  const [file, setFile] = useState<File | null>(null)
  const [dragActive, setDragActive] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    warehouseService
      .list()
      .then(setWarehouses)
      .catch((err) => console.error(err))
  }, [])

  const handleFileSelected = (candidate: File | null) => {
    if (!candidate) return
    if (!isAcceptedFile(candidate)) {
      setError("Only .csv and .xlsx files are supported")
      return
    }
    setError(null)
    setFile(candidate)
  }

  const handleNext = async () => {
    if (!file) {
      setError("Please choose a file to upload")
      return
    }
    if (!warehouseGuid) {
      setError("Please select a warehouse")
      return
    }
    setUploading(true)
    setError(null)
    try {
      onUploaded(
        await grnImportJobService.upload(file, warehouseGuid, poNumber.trim() || undefined)
      )
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to upload file")
    } finally {
      setUploading(false)
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="space-y-1.5">
        <Label htmlFor="grn-upload-warehouse">Warehouse *</Label>
        <Select value={warehouseGuid} onValueChange={onWarehouseChange}>
          <SelectTrigger id="grn-upload-warehouse" className="w-full">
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
        <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
          <Info className="mt-0.5 size-3.5 shrink-0" />
          GRN number is generated automatically.
        </p>
      </div>

      <div className="space-y-1.5">
        <Label htmlFor="grn-upload-po">PO Number (optional)</Label>
        <Input
          id="grn-upload-po"
          value={poNumber}
          onChange={(e) => onPoNumberChange(e.target.value)}
          placeholder="PO-10004"
        />
        <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
          <Info className="mt-0.5 size-3.5 shrink-0" />
          <span>
            Must match an existing Final PO for this tenant, or the upload is refused outright
            rather than silently importing unmatched.
          </span>
        </p>
      </div>

      <div
        onDragOver={(e) => {
          e.preventDefault()
          setDragActive(true)
        }}
        onDragLeave={() => setDragActive(false)}
        onDrop={(e) => {
          e.preventDefault()
          setDragActive(false)
          handleFileSelected(e.dataTransfer.files?.[0] ?? null)
        }}
        onClick={() => fileInputRef.current?.click()}
        className={cn(
          "flex cursor-pointer flex-col items-center justify-center gap-2 rounded-lg border-2 border-dashed p-10 text-center transition-colors",
          dragActive ? "border-primary bg-primary/5" : "border-border"
        )}
      >
        <UploadCloud className="size-6 text-muted-foreground" />
        {file ? (
          <p className="text-sm font-medium text-foreground">{file.name}</p>
        ) : (
          <p className="text-sm text-muted-foreground">
            Drag &amp; drop your .csv / .xlsx file, or click to browse
          </p>
        )}
        <input
          ref={fileInputRef}
          type="file"
          accept=".csv,.xlsx"
          className="hidden"
          onChange={(e) => handleFileSelected(e.target.files?.[0] ?? null)}
        />
      </div>

      {error && (
        <div className="rounded-md border border-destructive/20 bg-destructive/10 p-3 text-sm text-destructive">
          {error}
        </div>
      )}

      <div className="flex justify-end gap-2 border-t border-border pt-4">
        <Button variant="outline" size="sm" onClick={onCancel} disabled={uploading}>
          Cancel
        </Button>
        <Button size="sm" onClick={handleNext} disabled={uploading}>
          {uploading ? "Uploading..." : "Next"}
        </Button>
      </div>
    </div>
  )
}
