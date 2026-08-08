"use client"

import { useState } from "react"
import { CheckCircle2 } from "lucide-react"
import { dataImportJobService } from "@/lib/api/service"
import type {
  ColumnPreviewResponse,
  ValidationFindingsResponse,
  CommitResponse,
} from "@/lib/api/model"
import { Button } from "@/components/ui/button"
import { PutawayPlannerHandoff } from "@/components/agents/PutawayPlannerHandoff"

interface ConfirmStepProps {
  preview: ColumnPreviewResponse
  findings: ValidationFindingsResponse | null
  commitResult: CommitResponse | null
  onBack: () => void
  onCancel: () => void
  onCommitted: (result: CommitResponse) => void
  onDone: () => void
}

export function ConfirmStep({
  preview,
  findings,
  commitResult,
  onBack,
  onCancel,
  onCommitted,
  onDone,
}: ConfirmStepProps) {
  const [committing, setCommitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const handleImport = async () => {
    setCommitting(true)
    setError(null)
    try {
      const result = await dataImportJobService.commit(preview.job_guid)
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
            <p className="font-medium">Import complete</p>
            <p className="mt-1 text-emerald-700/80 dark:text-emerald-400/80">
              {commitResult.imported} products imported ({commitResult.products_created} new,{" "}
              {commitResult.products_updated} updated), {commitResult.skipped} rows skipped,{" "}
              {commitResult.putaway_tasks_created} awaiting putaway.
            </p>
          </div>
        </div>

        {/* Hands straight off to the Putaway Planner Agent for the tasks this
            import just created. Never gates the Done button below. */}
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
          <span className="font-medium text-foreground">{findings?.valid_rows ?? 0}</span> products
          will be created or updated.
        </p>
        {findings && findings.invalid_rows > 0 && (
          <p className="text-muted-foreground">
            {findings.invalid_rows} row{findings.invalid_rows === 1 ? "" : "s"} will be skipped (see
            previous step).
          </p>
        )}
        <p className="text-muted-foreground">
          Existing SKUs already in the system will have their fields updated; new SKUs will be
          created.
        </p>
      </div>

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
