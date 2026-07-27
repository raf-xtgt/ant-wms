"use client"

import { useEffect, useRef, useState } from "react"
import { grnImportJobService } from "@/lib/api/service"
import {
  GRN_CANONICAL_FIELDS,
  GRN_REQUIRED_CANONICAL_FIELDS,
  type GrnCanonicalField,
} from "@/lib/api/model"
import type {
  GrnColumnPreviewResponse,
  GrnValidationFindingsResponse,
} from "@/lib/api/model"
import { Button } from "@/components/ui/button"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

interface MapColumnsStepProps {
  preview: GrnColumnPreviewResponse
  mapping: Record<string, string | null>
  onMappingChange: (mapping: Record<string, string | null>) => void
  onBack: () => void
  onCancel: () => void
  onValidated: (findings: GrnValidationFindingsResponse) => void
}

const FIELD_LABELS: Record<GrnCanonicalField, string> = {
  sku: "SKU",
  product_name: "Product Name",
  batch_number: "Batch Number",
  expiration_date: "Expiration Date",
  quantity_received: "Qty Received",
  location_code: "Location Code",
}

const IGNORE_VALUE = "__ignore__"

export function MapColumnsStep({
  preview,
  mapping,
  onMappingChange,
  onBack,
  onCancel,
  onValidated,
}: MapColumnsStepProps) {
  const [validating, setValidating] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const hasAutoFilledRef = useRef(false)

  // Pre-fill headers whose name is already an exact canonical field, once per mount.
  // Deliberately mount-only: re-running would fight manual overrides.
  useEffect(() => {
    if (hasAutoFilledRef.current) return
    hasAutoFilledRef.current = true

    const claimed = new Set(Object.values(mapping).filter(Boolean))
    const autoFilled: Record<string, GrnCanonicalField> = {}

    for (const header of preview.headers) {
      if (header in mapping) continue
      const match = GRN_CANONICAL_FIELDS.find((field) => field === header.trim().toLowerCase())
      if (!match || claimed.has(match)) continue
      autoFilled[header] = match
      claimed.add(match)
    }

    if (Object.keys(autoFilled).length > 0) {
      onMappingChange({ ...autoFilled, ...mapping })
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const mappedFields = new Set(Object.values(mapping).filter(Boolean))
  const missingRequired = GRN_REQUIRED_CANONICAL_FIELDS.filter((field) => !mappedFields.has(field))

  const handleNext = async () => {
    setValidating(true)
    setError(null)
    try {
      onValidated(await grnImportJobService.validateMapping(preview.job_guid, mapping))
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to validate mapping")
    } finally {
      setValidating(false)
    }
  }

  return (
    <div className="flex min-w-0 flex-col gap-4">
      <div className="max-h-80 space-y-2 overflow-y-auto overflow-x-hidden">
        {preview.headers.map((header, index) => (
          <div
            key={header}
            className="grid grid-cols-[1fr_12rem] items-center gap-3 rounded-md border border-border p-2.5"
          >
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-medium text-foreground">&quot;{header}&quot;</p>
              <p className="truncate text-xs text-muted-foreground">
                {preview.sample_rows
                  .slice(0, 2)
                  .map((row) => row[index])
                  .filter(Boolean)
                  .join(", ") || "—"}
              </p>
            </div>
            <Select
              value={mapping[header] ?? IGNORE_VALUE}
              onValueChange={(value) =>
                onMappingChange({
                  ...mapping,
                  [header]: value === IGNORE_VALUE ? null : (value as GrnCanonicalField),
                })
              }
            >
              <SelectTrigger className="w-full">
                <SelectValue placeholder="Ignore" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={IGNORE_VALUE}>(Ignore)</SelectItem>
                {GRN_CANONICAL_FIELDS.map((field) => (
                  <SelectItem key={field} value={field}>
                    {FIELD_LABELS[field]}
                    {(GRN_REQUIRED_CANONICAL_FIELDS as string[]).includes(field) ? " *" : ""}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        ))}
      </div>

      <p className="text-xs text-muted-foreground">
        * required field. &quot;Product Name&quot; is only used if the SKU doesn&apos;t exist yet
        (see next step).
      </p>

      {error && (
        <div className="rounded-md border border-destructive/20 bg-destructive/10 p-3 text-sm text-destructive">
          {error}
        </div>
      )}

      <div className="flex justify-end gap-2 border-t border-border pt-4">
        <Button variant="outline" size="sm" onClick={onBack} disabled={validating}>
          Back
        </Button>
        <Button variant="outline" size="sm" onClick={onCancel} disabled={validating}>
          Cancel
        </Button>
        <Button size="sm" onClick={handleNext} disabled={validating || missingRequired.length > 0}>
          {validating ? "Validating..." : "Next"}
        </Button>
      </div>
    </div>
  )
}
