"use client"

import { AlertTriangle, CheckCircle2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import type { ValidationFindingsResponse } from "@/lib/api/model"

interface ValidationStepProps {
  findings: ValidationFindingsResponse
  onBack: () => void
  onCancel: () => void
  onNext: () => void
}

export function ValidationStep({ findings, onBack, onCancel, onNext }: ValidationStepProps) {
  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center gap-2 text-sm">
        <CheckCircle2 className="size-4 text-emerald-500" />
        <span>{findings.valid_rows} rows ready to import</span>
      </div>

      {findings.invalid_rows > 0 && (
        <div className="flex items-center gap-2 text-sm">
          <AlertTriangle className="size-4 text-amber-500" />
          <span>
            {findings.invalid_rows} row{findings.invalid_rows === 1 ? "" : "s"} have issues
          </span>
        </div>
      )}

      {findings.issues.length > 0 && (
        <div className="max-h-64 overflow-y-auto rounded-md border border-border">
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
      )}

      {findings.issues_truncated && (
        <p className="text-xs text-muted-foreground">
          Showing the first {findings.issues.length} issues — more exist but aren&apos;t listed here.
        </p>
      )}

      <p className="text-xs text-muted-foreground">
        Rows with errors will be skipped on import. Rows with only warnings will still be imported.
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
