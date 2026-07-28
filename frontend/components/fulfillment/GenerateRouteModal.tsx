"use client"

import { useState } from "react"
import { Bot, Cog, Lock } from "lucide-react"
import { orderService } from "@/lib/api/service"
import type { OrderResponse } from "@/lib/api/model"
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"

interface GenerateRouteModalProps {
  order: OrderResponse
  lineCount: number
  unitCount: number
  onClose: () => void
  onGenerated: () => void
}

const AGENTIC_TOOLTIP = "Requires a Warehouse Optimization agent — not yet available"

export function GenerateRouteModal({
  order,
  lineCount,
  unitCount,
  onClose,
  onGenerated,
}: GenerateRouteModalProps) {
  // Only one method is selectable today; the state exists so wiring in the agent
  // later is additive rather than a rewrite of this modal.
  const [method] = useState<"deterministic" | "agentic">("deterministic")
  const [generating, setGenerating] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const handleGenerate = async () => {
    setGenerating(true)
    setError(null)
    try {
      await orderService.generatePickingRoute(order.guid, { generation_method: method })
      onGenerated()
    } catch (err: unknown) {
      // The backend refuses to build a partial route and names the SKUs it
      // could not resolve — surface that verbatim, it is the actionable part.
      setError(err instanceof Error ? err.message : "Failed to generate picking route")
      setGenerating(false)
    }
  }

  return (
    <Dialog open onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>Generate Picking Route — {order.order_number}</DialogTitle>
        </DialogHeader>

        <div className="space-y-4">
          <p className="text-sm text-muted-foreground">
            {lineCount} line item{lineCount === 1 ? "" : "s"} · {unitCount} unit
            {unitCount === 1 ? "" : "s"} total
          </p>

          <div className="space-y-2">
            <p className="text-sm font-medium text-foreground">Generation Method</p>

            <label
              className={cn(
                "flex cursor-pointer gap-3 rounded-md border p-3 transition-colors",
                method === "deterministic"
                  ? "border-primary bg-accent/40"
                  : "border-border hover:bg-accent/20"
              )}
            >
              <input
                type="radio"
                name="generation-method"
                value="deterministic"
                checked={method === "deterministic"}
                readOnly
                className="mt-1 size-4 shrink-0 accent-primary"
              />
              <span className="space-y-1">
                <span className="flex items-center gap-1.5 text-sm font-medium text-foreground">
                  <Cog className="size-4" />
                  Deterministic
                </span>
                <span className="block text-xs text-muted-foreground">
                  Sorts picks by shelf location (row → aisle → shelf → bin) to minimize walking
                  distance.
                </span>
              </span>
            </label>

            <label
              title={AGENTIC_TOOLTIP}
              aria-disabled
              className="flex cursor-not-allowed gap-3 rounded-md border border-border p-3 opacity-60"
            >
              <input
                type="radio"
                name="generation-method"
                value="agentic"
                disabled
                checked={false}
                readOnly
                className="mt-1 size-4 shrink-0"
              />
              <span className="space-y-1">
                <span className="flex items-center gap-1.5 text-sm font-medium text-foreground">
                  <Bot className="size-4" />
                  Agentic (AI)
                  <span className="ml-1 inline-flex items-center gap-1 text-xs font-normal text-muted-foreground">
                    <Lock className="size-3" />
                    Not available yet
                  </span>
                </span>
                <span className="block text-xs text-muted-foreground">{AGENTIC_TOOLTIP}. See PRD §3.8.</span>
              </span>
            </label>
          </div>

          {error && (
            <div className="rounded-md border border-destructive/20 bg-destructive/10 p-3 text-sm text-destructive">
              {error}
            </div>
          )}
        </div>

        <DialogFooter>
          <Button variant="outline" size="sm" onClick={onClose} disabled={generating}>
            Cancel
          </Button>
          <Button size="sm" onClick={handleGenerate} disabled={generating}>
            {generating ? "Generating..." : "Generate Route"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
