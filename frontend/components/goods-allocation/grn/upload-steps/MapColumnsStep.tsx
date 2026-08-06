"use client"

import { useEffect, useRef, useState } from "react"
import { Sparkles } from "lucide-react"
import { grnImportJobService } from "@/lib/api/service"
import {
  GRN_CANONICAL_FIELDS,
  GRN_REQUIRED_CANONICAL_FIELDS,
  type GrnCanonicalField,
} from "@/lib/api/model"
import type {
  GrnColumnPreviewResponse,
  GrnProposedColumnMapping,
  GrnValidationFindingsResponse,
  UnknownSkuProposal,
} from "@/lib/api/model"
import { Button } from "@/components/ui/button"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import {
  AgentActivityIndicator,
  useMinDuration,
} from "@/components/agents/AgentActivityIndicator"
import { recognitionNote } from "@/components/agents/agent-note"
import { AiFilledField } from "@/components/agents/AiFilledField"
import { AiRationaleHint } from "@/components/agents/AiRationaleHint"
import { NeedsReviewBadge } from "@/components/agents/NeedsReviewBadge"

interface MapColumnsStepProps {
  preview: GrnColumnPreviewResponse
  mapping: Record<string, string | null>
  onMappingChange: (mapping: Record<string, string | null>) => void
  onBack: () => void
  onCancel: () => void
  onValidated: (findings: GrnValidationFindingsResponse) => void
  /**
   * Handed up so step 3 can pre-select the agent's create/skip call. Fires once
   * the proposal lands, with `[]` for a PO-linked job — an empty answer is still
   * an answer, and step 3 needs to know the agent ran.
   */
  onSkuProposals?: (proposals: UnknownSkuProposal[]) => void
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

/** Below this, the agent's own answer is not good enough to hand over unread. */
const REVIEW_CONFIDENCE = 0.7

export function MapColumnsStep({
  preview,
  mapping,
  onMappingChange,
  onBack,
  onCancel,
  onValidated,
  onSkuProposals,
}: MapColumnsStepProps) {
  const [validating, setValidating] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [proposing, setProposing] = useState(true)
  const [aiMapping, setAiMapping] = useState<Record<string, string | null> | null>(null)
  const [aiColumns, setAiColumns] = useState<Record<string, GrnProposedColumnMapping>>({})
  const [aiUnmatched, setAiUnmatched] = useState<Record<string, string>>({})
  const [priorMappingNote, setPriorMappingNote] = useState<string | null>(null)
  // Headers the human has touched. An agent suggestion stops being the agent's
  // the moment someone overrides it, so the styling has to come straight off.
  const [editedHeaders, setEditedHeaders] = useState<Set<string>>(new Set())
  const hasProposedRef = useRef(false)

  // Never let the indicator flash past too fast to read.
  const thinking = useMinDuration(proposing)

  // Ask the Data Engineer Agent to read the columns, once per mount.
  // Deliberately mount-only: re-running would fight manual overrides.
  useEffect(() => {
    if (hasProposedRef.current) return
    hasProposedRef.current = true

    // What this file did before the agent existed: fill in headers that are
    // already spelled exactly like a canonical field. Kept as the fallback, so
    // an agent or DataHub outage costs the polish and nothing else.
    const applyNaiveAutoFill = () => {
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
    }

    const propose = async () => {
      try {
        const proposal = await grnImportJobService.proposeMapping(preview.job_guid)
        setAiMapping(proposal.mapping)
        setAiColumns(
          Object.fromEntries(proposal.mappings.map((item) => [item.raw_column, item]))
        )
        setAiUnmatched(
          Object.fromEntries(proposal.unmatched_columns.map((item) => [item.raw_column, item.reason]))
        )
        setPriorMappingNote(recognitionNote(proposal.prior_mapping_note))
        onSkuProposals?.(proposal.unknown_sku_proposals)
        // Anything already chosen wins — this step remounts on a trip back to
        // step 1, and the proposal must not undo choices made since.
        onMappingChange({ ...proposal.mapping, ...mapping })
      } catch {
        // Swallowed on purpose. The agent is an accelerator, not a gate: a
        // failure here must not surface an error or block the wizard.
        applyNaiveAutoFill()
      } finally {
        setProposing(false)
      }
    }

    void propose()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const mappedFields = new Set(Object.values(mapping).filter(Boolean))
  const missingRequired = GRN_REQUIRED_CANONICAL_FIELDS.filter((field) => !mappedFields.has(field))

  const handleFieldChange = (header: string, value: string) => {
    setEditedHeaders((previous) => new Set(previous).add(header))
    onMappingChange({
      ...mapping,
      [header]: value === IGNORE_VALUE ? null : (value as GrnCanonicalField),
    })
  }

  const isAiFilled = (header: string) =>
    aiMapping !== null && Boolean(aiMapping[header]) && !editedHeaders.has(header)

  const rationaleFor = (header: string) => aiColumns[header]?.rationale || aiUnmatched[header] || ""

  const needsReview = (header: string) => {
    // Without a proposal there is no agent judgement to second-guess, and the
    // fallback path is supposed to look exactly like it always has.
    if (aiMapping === null || editedHeaders.has(header)) return false
    if (header in aiUnmatched) return true
    const proposed = aiColumns[header]
    if (proposed && proposed.confidence < REVIEW_CONFIDENCE) return true
    // An unmapped column while a required field is still missing is the one the
    // human most likely has to fix before Next unlocks.
    return !mapping[header] && missingRequired.length > 0
  }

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
      {thinking && (
        <AgentActivityIndicator
          agentName="Data Engineer Agent"
          action="Reading your GRN columns…"
        />
      )}

      {!thinking && priorMappingNote && (
        <p className="flex items-start gap-2 rounded-md border border-violet-500/20 bg-violet-500/10 px-3 py-2 text-xs text-violet-700 dark:text-violet-300">
          <Sparkles className="mt-0.5 size-3.5 shrink-0" />
          <span>{priorMappingNote}</span>
        </p>
      )}

      <div className="max-h-80 space-y-2 overflow-y-auto overflow-x-hidden">
        {preview.headers.map((header, index) => (
          <div
            key={header}
            className="grid grid-cols-[1fr_12rem] items-center gap-3 rounded-md border border-border p-2.5"
          >
            <div className="min-w-0 flex-1">
              <div className="flex min-w-0 items-center gap-1.5">
                <p className="truncate text-sm font-medium text-foreground">&quot;{header}&quot;</p>
                {rationaleFor(header) && (
                  <AiRationaleHint rationale={rationaleFor(header)}>
                    <span className="inline-flex shrink-0 cursor-help text-violet-500">
                      <Sparkles className="size-3.5" />
                    </span>
                  </AiRationaleHint>
                )}
                {needsReview(header) && <NeedsReviewBadge className="shrink-0" />}
              </div>
              <p className="truncate text-xs text-muted-foreground">
                {preview.sample_rows
                  .slice(0, 2)
                  .map((row) => row[index])
                  .filter(Boolean)
                  .join(", ") || "—"}
              </p>
            </div>
            <AiFilledField active={isAiFilled(header)}>
              <Select
                value={mapping[header] ?? IGNORE_VALUE}
                onValueChange={(value) => handleFieldChange(header, value)}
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
            </AiFilledField>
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
