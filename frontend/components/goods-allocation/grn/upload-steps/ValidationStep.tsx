"use client"

import { AlertTriangle, CheckCircle2, Info } from "lucide-react"
import type {
  GrnUnknownSkuAction,
  GrnUnknownSkuResolutions,
  GrnValidationFindingsResponse,
} from "@/lib/api/model"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

interface ValidationStepProps {
  findings: GrnValidationFindingsResponse
  resolutions: GrnUnknownSkuResolutions
  /** Set when the upload named a PO — the per-row create/skip choice goes away. */
  poNumber: string | null
  onResolutionsChange: (next: GrnUnknownSkuResolutions) => void
  onBack: () => void
  onCancel: () => void
  onNext: () => void
}

export function ValidationStep({
  findings,
  resolutions,
  poNumber,
  onResolutionsChange,
  onBack,
  onCancel,
  onNext,
}: ValidationStepProps) {
  const unknownSkus = findings.unknown_skus
  // Unknown SKUs are reported separately from real errors, so the "ready" count
  // must not double-count them as problems.
  const readyRows = findings.valid_rows - unknownSkus.length

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center gap-2 text-sm">
        <CheckCircle2 className="size-4 text-emerald-500" />
        <span>{readyRows} rows ready to import</span>
      </div>

      {unknownSkus.length > 0 && (
        <div className="space-y-2">
          <div className="flex items-center gap-2 text-sm">
            {poNumber ? (
              <Info className="size-4 text-muted-foreground" />
            ) : (
              <AlertTriangle className="size-4 text-amber-500" />
            )}
            <span>
              {unknownSkus.length} row{unknownSkus.length === 1 ? "" : "s"} reference{" "}
              {poNumber ? "a SKU not yet in your catalog:" : "an unknown SKU:"}
            </span>
          </div>
          <div className="max-h-48 overflow-y-auto rounded-md border border-border">
            <table className="w-full text-left text-sm">
              <thead className="sticky top-0 bg-muted/50">
                <tr className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
                  <th className="px-3 py-2">Row</th>
                  <th className="px-3 py-2">SKU</th>
                  {!poNumber && <th className="px-3 py-2">Action</th>}
                </tr>
              </thead>
              <tbody>
                {unknownSkus.map((unknown) => (
                  <tr key={unknown.row} className="border-t border-border/60">
                    <td className="px-3 py-2 tabular-nums text-muted-foreground">{unknown.row}</td>
                    <td className="px-3 py-2 font-medium">{unknown.sku}</td>
                    {poNumber ? (
                      <td className="px-3 py-2 text-muted-foreground">will be skipped</td>
                    ) : (
                      <td className="px-3 py-2">
                        <Select
                          value={resolutions[unknown.row] ?? "create"}
                          onValueChange={(value) =>
                            onResolutionsChange({
                              ...resolutions,
                              [unknown.row]: value as GrnUnknownSkuAction,
                            })
                          }
                        >
                          <SelectTrigger className="w-48">
                            <SelectValue />
                          </SelectTrigger>
                          <SelectContent>
                            <SelectItem value="create">Create new product</SelectItem>
                            <SelectItem value="skip">Skip this row</SelectItem>
                          </SelectContent>
                        </Select>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {poNumber && (
            <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
              <Info className="mt-0.5 size-3.5 shrink-0" />
              <span>
                This upload is linked to {poNumber}. Whether a known SKU belongs on this receipt is
                decided deterministically by matching against that PO after import — not by a
                create/skip choice made here. A completely unrecognized SKU still can&apos;t be
                imported without a product to attach to, so those rows are skipped either way.
              </span>
            </p>
          )}
        </div>
      )}

      {findings.issues.length > 0 && (
        <div className="space-y-2">
          <div className="flex items-center gap-2 text-sm">
            <AlertTriangle className="size-4 text-amber-500" />
            <span>
              {findings.invalid_rows} row{findings.invalid_rows === 1 ? "" : "s"} have other issues:
            </span>
          </div>
          <div className="max-h-48 overflow-y-auto rounded-md border border-border">
            <table className="w-full text-left text-sm">
              <thead className="sticky top-0 bg-muted/50">
                <tr className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
                  <th className="px-3 py-2">Row</th>
                  <th className="px-3 py-2">Issue</th>
                </tr>
              </thead>
              <tbody>
                {findings.issues.map((issue, index) => (
                  <tr key={index} className="border-t border-border/60">
                    <td className="px-3 py-2 tabular-nums text-muted-foreground">{issue.row}</td>
                    <td className="px-3 py-2">
                      <span className="flex items-center gap-2">
                        <Badge variant={issue.severity === "error" ? "destructive" : "outline"}>
                          {issue.severity}
                        </Badge>
                        {issue.issue}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {findings.issues_truncated && (
        <p className="text-xs text-muted-foreground">
          Showing the first {findings.issues.length} issues — more exist but aren&apos;t listed here.
        </p>
      )}

      <p className="text-xs text-muted-foreground">
        Rows with errors will be skipped on import.
      </p>

      <div className="flex justify-end gap-2 border-t border-border pt-4">
        <Button variant="outline" size="sm" onClick={onBack}>
          Back
        </Button>
        <Button variant="outline" size="sm" onClick={onCancel}>
          Cancel
        </Button>
        <Button size="sm" onClick={onNext}>
          Next
        </Button>
      </div>
    </div>
  )
}
