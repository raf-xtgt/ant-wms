"use client"

import { useState } from "react"
import type {
  GrnColumnPreviewResponse,
  GrnCommitResponse,
  GrnUnknownSkuResolutions,
  GrnValidationFindingsResponse,
  UnknownSkuProposal,
} from "@/lib/api/model"
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { UploadStep } from "@/components/goods-allocation/grn/upload-steps/UploadStep"
import { MapColumnsStep } from "@/components/goods-allocation/grn/upload-steps/MapColumnsStep"
import { ValidationStep } from "@/components/goods-allocation/grn/upload-steps/ValidationStep"
import { ConfirmStep } from "@/components/goods-allocation/grn/upload-steps/ConfirmStep"

interface GrnUploadWizardProps {
  onClose: () => void
  onImported: (result: GrnCommitResponse) => void
}

type WizardStep = 1 | 2 | 3 | 4

const STEP_LABELS: Record<WizardStep, string> = {
  1: "Upload File",
  2: "Map Columns",
  3: "Review Issues",
  4: "Confirm",
}

export function GrnUploadWizard({ onClose, onImported }: GrnUploadWizardProps) {
  const [step, setStep] = useState<WizardStep>(1)
  const [warehouseGuid, setWarehouseGuid] = useState("")
  // Kept on the wizard rather than the step so it survives a trip back to step 1.
  // The backend resolves it to a po_guid and refuses the upload outright if it
  // names no existing PO, so `preview.po_guid` is the authority from here on.
  const [poNumber, setPoNumber] = useState("")
  const [preview, setPreview] = useState<GrnColumnPreviewResponse | null>(null)
  const [mapping, setMapping] = useState<Record<string, string | null>>({})
  const [findings, setFindings] = useState<GrnValidationFindingsResponse | null>(null)
  const [resolutions, setResolutions] = useState<GrnUnknownSkuResolutions>({})
  // The agent's create/skip call per unknown SKU, raised from step 2 so step 3
  // can pre-select it. Keyed by SKU, not row, so it survives the human changing
  // the column mapping between the proposal and validation.
  const [skuProposals, setSkuProposals] = useState<UnknownSkuProposal[]>([])
  const [commitResult, setCommitResult] = useState<GrnCommitResponse | null>(null)

  return (
    <Dialog open onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>Upload GRN</DialogTitle>
        </DialogHeader>

        <p className="text-xs font-medium text-muted-foreground">
          Step {step} of 4 — {STEP_LABELS[step]}
          {preview?.po_guid && poNumber && ` · Linked to ${poNumber}`}
        </p>

        {step === 1 && (
          <UploadStep
            warehouseGuid={warehouseGuid}
            poNumber={poNumber}
            onWarehouseChange={setWarehouseGuid}
            onPoNumberChange={setPoNumber}
            onUploaded={(result) => {
              setPreview(result)
              setStep(2)
            }}
            onCancel={onClose}
          />
        )}

        {step === 2 && preview && (
          <MapColumnsStep
            preview={preview}
            mapping={mapping}
            onMappingChange={setMapping}
            onBack={() => setStep(1)}
            onCancel={onClose}
            onSkuProposals={setSkuProposals}
            onValidated={(result) => {
              setFindings(result)
              // Off-PO, each unknown SKU starts on whatever the agent recommended
              // (falling back to "Create new product" when it had no opinion), and
              // the user can switch individual rows in step 3. PO-linked, there is
              // no choice to make: a SKU with no product row has nothing to attach
              // to, so it is skipped either way and the agent is not consulted.
              setResolutions(
                Object.fromEntries(
                  result.unknown_skus.map((u) => [
                    u.row,
                    preview.po_guid
                      ? ("skip" as const)
                      : (skuProposals.find((p) => p.sku === u.sku)?.action ?? ("create" as const)),
                  ])
                )
              )
              setStep(3)
            }}
          />
        )}

        {step === 3 && findings && (
          <ValidationStep
            findings={findings}
            resolutions={resolutions}
            poNumber={preview?.po_guid ? poNumber : null}
            skuProposals={skuProposals}
            onResolutionsChange={setResolutions}
            onBack={() => setStep(2)}
            onCancel={onClose}
            onNext={() => setStep(4)}
          />
        )}

        {step === 4 && preview && (
          <ConfirmStep
            preview={preview}
            findings={findings}
            resolutions={resolutions}
            poNumber={preview.po_guid ? poNumber : null}
            commitResult={commitResult}
            onBack={() => setStep(3)}
            onCancel={onClose}
            onCommitted={setCommitResult}
            onDone={() => commitResult && onImported(commitResult)}
          />
        )}
      </DialogContent>
    </Dialog>
  )
}
