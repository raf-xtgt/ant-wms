"use client"

import { useState } from "react"
import type {
  ColumnPreviewResponse,
  ValidationFindingsResponse,
  CommitResponse,
} from "@/lib/api/model"
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { UploadStep } from "@/components/goods-allocation/inventory/upload-steps/UploadStep"
import { MapColumnsStep } from "@/components/goods-allocation/inventory/upload-steps/MapColumnsStep"
import { ValidationStep } from "@/components/goods-allocation/inventory/upload-steps/ValidationStep"
import { ConfirmStep } from "@/components/goods-allocation/inventory/upload-steps/ConfirmStep"

interface InventoryUploadWizardProps {
  onClose: () => void
  onImported: () => void
}

type WizardStep = 1 | 2 | 3 | 4

const STEP_LABELS: Record<WizardStep, string> = {
  1: "Upload File",
  2: "Map Columns",
  3: "Review Issues",
  4: "Confirm",
}

export function InventoryUploadWizard({ onClose, onImported }: InventoryUploadWizardProps) {
  const [step, setStep] = useState<WizardStep>(1)
  const [warehouseGuid, setWarehouseGuid] = useState("")
  const [preview, setPreview] = useState<ColumnPreviewResponse | null>(null)
  const [mapping, setMapping] = useState<Record<string, string | null>>({})
  const [findings, setFindings] = useState<ValidationFindingsResponse | null>(null)
  const [commitResult, setCommitResult] = useState<CommitResponse | null>(null)

  return (
    <Dialog open onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>Upload Inventory</DialogTitle>
        </DialogHeader>

        <p className="text-xs font-medium text-muted-foreground">
          Step {step} of 4 — {STEP_LABELS[step]}
        </p>

        {step === 1 && (
          <UploadStep
            warehouseGuid={warehouseGuid}
            onWarehouseChange={setWarehouseGuid}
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
            onValidated={(result) => {
              setFindings(result)
              setStep(3)
            }}
          />
        )}

        {step === 3 && findings && (
          <ValidationStep
            findings={findings}
            onBack={() => setStep(2)}
            onCancel={onClose}
            onNext={() => setStep(4)}
          />
        )}

        {step === 4 && preview && (
          <ConfirmStep
            preview={preview}
            findings={findings}
            commitResult={commitResult}
            onBack={() => setStep(3)}
            onCancel={onClose}
            onCommitted={setCommitResult}
            onDone={onImported}
          />
        )}
      </DialogContent>
    </Dialog>
  )
}
