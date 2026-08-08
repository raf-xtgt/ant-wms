"use client"

import { useState } from "react"
import { AlertTriangle, CheckCircle2 } from "lucide-react"
import { grnImportJobService } from "@/lib/api/service"
import type {
  GrnColumnPreviewResponse,
  GrnCommitResponse,
  GrnUnknownSkuResolutions,
  GrnValidationFindingsResponse,
} from "@/lib/api/model"
import { Button } from "@/components/ui/button"
import { PutawayPlannerHandoff } from "@/components/agents/PutawayPlannerHandoff"

interface ConfirmStepProps {
  preview: GrnColumnPreviewResponse
  findings: GrnValidationFindingsResponse | null
  resolutions: GrnUnknownSkuResolutions
  /** Set when the upload named a PO — the lines get matched against it on commit. */
  poNumber: string | null
  commitResult: GrnCommitResponse | null
  onBack: () => void
  onCancel: () => void
  onCommitted: (result: GrnCommitResponse) => void
  onDone: () => void
}

export function ConfirmStep({
  preview,
  findings,
  resolutions,
  poNumber,
  commitResult,
  onBack,
  onCancel,
  onCommitted,
  onDone,
}: ConfirmStepProps) {
  const [committing, setCommitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const unknownSkus = findings?.unknown_skus ?? []
  // Step 3 defaults every unknown SKU to "create" off-PO and "skip" PO-linked, so
  // an unanswered row follows the same default here — matching what the commit
  // call will actually send.
  const defaultAction = poNumber ? "skip" : "create"
  const toCreate = unknownSkus.filter(
    (u) => (resolutions[u.row] ?? defaultAction) === "create"
  )
  const toSkip = unknownSkus.length - toCreate.length
  const itemsToCreate = (findings?.valid_rows ?? 0) - toSkip
  const skippedRows = (findings?.invalid_rows ?? 0) + toSkip

  const handleImport = async () => {
    setCommitting(true)
    setError(null)
    try {
      // Send an explicit answer for every unknown row, including the untouched
      // defaults — the backend skips anything it has no resolution for.
      const payload: GrnUnknownSkuResolutions = {}
      for (const unknown of unknownSkus) {
        payload[unknown.row] = resolutions[unknown.row] ?? defaultAction
      }
      const result = await grnImportJobService.commit(preview.job_guid, payload)
      // Demo hook, not UI: `openLastDataHubEntity()` in the browser console
      // jumps straight to the raw upload this import created in DataHub.
      if (typeof window !== "undefined" && result.datahub?.raw_dataset_urn) {
        window.__lastImportDataHubUrn = result.datahub.raw_dataset_urn
      }
      onCommitted(result)
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to import")
    } finally {
      setCommitting(false)
    }
  }

  if (commitResult) {
    return (
      <div className="flex flex-col gap-4">
        <div className="flex items-start gap-2 rounded-md border border-emerald-500/20 bg-emerald-500/10 p-3 text-sm text-emerald-700 dark:text-emerald-400">
          <CheckCircle2 className="mt-0.5 size-4 shrink-0" />
          <div>
            <p className="font-medium">{commitResult.grn_number} imported and finalized</p>
            <p className="mt-1 text-emerald-700/80 dark:text-emerald-400/80">
              {commitResult.items_created} line item
              {commitResult.items_created === 1 ? "" : "s"}, {commitResult.products_created} new
              product{commitResult.products_created === 1 ? "" : "s"},{" "}
              {commitResult.skipped_count} row{commitResult.skipped_count === 1 ? "" : "s"} skipped.
            </p>
            {commitResult.match_summary && (
              <p className="mt-1 text-emerald-700/80 dark:text-emerald-400/80">
                Matched against the linked PO: {commitResult.match_summary.matched_count} matched,{" "}
                {commitResult.match_summary.variance_count} quantity variance,{" "}
                {commitResult.match_summary.exception_count} receiving exception
                {commitResult.match_summary.exception_count === 1 ? "" : "s"} held back.
              </p>
            )}
          </div>
        </div>

        {/* Hands straight off to the Putaway Planner Agent for the tasks this
            GRN just created. Never gates the Done button below. */}
        <PutawayPlannerHandoff active />

        <div className="flex justify-end border-t border-border pt-4">
          <Button size="sm" onClick={onDone}>
            Done
          </Button>
        </div>
      </div>
    )
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="space-y-1 text-sm">
        <p>
          <span className="font-medium text-foreground">{itemsToCreate}</span> GRN line item
          {itemsToCreate === 1 ? "" : "s"} will be created.
        </p>
        {toCreate.length > 0 && (
          <p className="text-muted-foreground">
            {toCreate.length} new product{toCreate.length === 1 ? "" : "s"} will be created (
            {toCreate.map((u) => u.sku).join(", ")}).
          </p>
        )}
        {skippedRows > 0 && (
          <p className="text-muted-foreground">
            {skippedRows} row{skippedRows === 1 ? "" : "s"} will be skipped (see previous step).
          </p>
        )}
      </div>

      <div className="flex items-start gap-2 rounded-md border border-amber-500/20 bg-amber-500/10 p-3 text-sm text-amber-700 dark:text-amber-400">
        <AlertTriangle className="mt-0.5 size-4 shrink-0" />
        <span>
          This GRN is set FINAL immediately on import — it cannot be edited afterward, and
          inventory + putaway tasks are created right away.
        </span>
      </div>

      {poNumber && (
        <p className="text-sm text-muted-foreground">
          Line items will then be matched against {poNumber} — matched and quantity-variance lines
          create inventory and putaway tasks; receiving-exception lines are held back until you
          resolve them.
        </p>
      )}

      {error && (
        <div className="rounded-md border border-destructive/20 bg-destructive/10 p-3 text-sm text-destructive">
          {error}
        </div>
      )}

      <div className="flex justify-end gap-2 border-t border-border pt-4">
        <Button variant="outline" size="sm" onClick={onBack} disabled={committing}>
          Back
        </Button>
        <Button variant="outline" size="sm" onClick={onCancel} disabled={committing}>
          Cancel
        </Button>
        <Button size="sm" onClick={handleImport} disabled={committing}>
          {committing ? "Importing..." : "Import"}
        </Button>
      </div>
    </div>
  )
}
