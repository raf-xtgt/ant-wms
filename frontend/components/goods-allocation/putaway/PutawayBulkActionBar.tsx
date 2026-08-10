"use client"

import { Sparkles } from "lucide-react"
import { Button } from "@/components/ui/button"
import type { PutawayTaskBoardItem } from "@/lib/api/model"

export interface BulkAssignPreview {
  eligible: PutawayTaskBoardItem[]
  skippedLowConfidence: PutawayTaskBoardItem[]
  skippedNoSuggestion: PutawayTaskBoardItem[]
}

function skipReasonLabel(preview: BulkAssignPreview): string {
  const hasLowConfidence = preview.skippedLowConfidence.length > 0
  const hasNoSuggestion = preview.skippedNoSuggestion.length > 0
  if (hasLowConfidence && hasNoSuggestion) return "needs review"
  if (hasLowConfidence) return "low confidence"
  return "no AI suggestion yet"
}

interface PutawayBulkActionBarProps {
  selectedCount: number
  preview: BulkAssignPreview | null
  processing: boolean
  onPreview: () => void
  onCancelPreview: () => void
  onConfirm: () => void
  onClearSelection: () => void
}

export function PutawayBulkActionBar({
  selectedCount,
  preview,
  processing,
  onPreview,
  onCancelPreview,
  onConfirm,
  onClearSelection,
}: PutawayBulkActionBarProps) {
  if (selectedCount === 0) return null

  const skippedCount = preview
    ? preview.skippedLowConfidence.length + preview.skippedNoSuggestion.length
    : 0

  return (
    <div className="flex items-center justify-between gap-3 border-b border-violet-500/20 bg-violet-500/5 px-6 py-2.5">
      {preview ? (
        <>
          <p className="text-sm text-foreground">
            Assign <span className="font-medium">{preview.eligible.length}</span> at AI-suggested
            location
            {skippedCount > 0 && (
              <>
                {" "}
                · Skip <span className="font-medium">{skippedCount}</span> ({skipReasonLabel(preview)})
              </>
            )}
          </p>
          <div className="flex items-center gap-2">
            <Button size="xs" variant="outline" onClick={onCancelPreview} disabled={processing}>
              Cancel
            </Button>
            <Button
              size="xs"
              onClick={onConfirm}
              disabled={processing || preview.eligible.length === 0}
            >
              {processing ? "Assigning..." : "Confirm"}
            </Button>
          </div>
        </>
      ) : (
        <>
          <p className="text-sm text-foreground">
            <span className="font-medium">{selectedCount}</span> selected
          </p>
          <div className="flex items-center gap-2">
            <Button size="xs" variant="ghost" onClick={onClearSelection}>
              Clear
            </Button>
            <Button size="xs" onClick={onPreview}>
              <Sparkles className="size-3.5" />
              Assign &amp; Confirm at Suggested Location
            </Button>
          </div>
        </>
      )}
    </div>
  )
}
