"use client"

import { useCallback, useEffect, useState } from "react"
import { Bot, Check, Cog, MoreHorizontal, TriangleAlert } from "lucide-react"
import { pickingStepService } from "@/lib/api/service"
import type {
  OrderResponse,
  PickingRouteResponse,
  PickingStepResponse,
  ProductResponse,
  WhLayoutNodeLocationResponse,
} from "@/lib/api/model"
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { fetchLocationMap, fetchProductMap } from "@/components/fulfillment/lookups"

interface PickingListSheetProps {
  order: OrderResponse
  route: PickingRouteResponse
  onClose: () => void
  /** Fired after any successful pick, so the detail sheet behind can re-read progress. */
  onChanged: () => void
  onViewDiscrepancy: () => void
}

export function PickingListSheet({
  order,
  route,
  onClose,
  onChanged,
  onViewDiscrepancy,
}: PickingListSheetProps) {
  const [steps, setSteps] = useState<PickingStepResponse[]>([])
  const [products, setProducts] = useState<Map<string, ProductResponse>>(new Map())
  const [locations, setLocations] = useState<Map<string, WhLayoutNodeLocationResponse>>(new Map())
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  // Which row has its inline quantity entry open, and what's typed in it.
  const [editingStep, setEditingStep] = useState<string | null>(null)
  const [draftQuantity, setDraftQuantity] = useState("")
  const [saving, setSaving] = useState(false)

  const fetchSteps = useCallback(async () => {
    setLoading(true)
    try {
      const result = await pickingStepService.list({ route_guid: route.guid, limit: 100 })
      setSteps(result)
      const [productMap, locationMap] = await Promise.all([
        fetchProductMap(result.map((s) => s.product_guid)),
        fetchLocationMap(result.map((s) => s.location_guid)),
      ])
      setProducts(productMap)
      setLocations(locationMap)
    } catch (err) {
      console.error(err)
    } finally {
      setLoading(false)
    }
  }, [route.guid])

  useEffect(() => {
    fetchSteps()
  }, [fetchSteps])

  const handleMarkPicked = async (step: PickingStepResponse) => {
    const quantity = Number(draftQuantity)
    if (!Number.isFinite(quantity) || quantity < 0) {
      setError("Enter a quantity of zero or more")
      return
    }
    setSaving(true)
    setError(null)
    try {
      await pickingStepService.markPicked(step.guid, { quantity_actually_picked: quantity })
      setEditingStep(null)
      await fetchSteps()
      onChanged()
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to mark step picked")
    } finally {
      setSaving(false)
    }
  }

  const completed = steps.filter((s) => s.status === "completed").length
  const allComplete = steps.length > 0 && completed === steps.length

  return (
    <Sheet open onOpenChange={(next) => !next && onClose()}>
      <SheetContent className="flex w-full flex-col sm:max-w-3xl">
        <SheetHeader>
          <SheetTitle className="flex items-center gap-2">
            Picking List — {order.order_number}
            <Badge variant="secondary" className="ml-auto">
              {route.generation_method === "agentic" ? (
                <Bot className="size-3" />
              ) : (
                <Cog className="size-3" />
              )}
              {route.generation_method === "agentic" ? "Agentic" : "Deterministic"}
            </Badge>
          </SheetTitle>
        </SheetHeader>

        <div className="flex-1 overflow-y-auto px-4">
          {loading ? (
            <p className="py-6 text-center text-sm text-muted-foreground">Loading steps...</p>
          ) : (
            <table className="w-full text-left text-sm">
              <thead className="sticky top-0 bg-background">
                <tr className="border-b border-border text-xs font-medium tracking-wide text-muted-foreground uppercase">
                  <th className="w-12 py-2">Seq</th>
                  <th className="py-2">Product</th>
                  <th className="py-2">Location</th>
                  <th className="w-24 py-2 text-right">Qty to Pick</th>
                  <th className="w-28 py-2 text-right">Picked</th>
                  <th className="w-28 py-2">Status</th>
                  <th className="w-10 py-2 sr-only">Actions</th>
                </tr>
              </thead>
              <tbody>
                {steps.map((step) => {
                  const product = products.get(step.product_guid)
                  const location = locations.get(step.location_guid)
                  const isDone = step.status === "completed"
                  // "Short" is never stored — it is this comparison, at display time.
                  const isShort = isDone && step.quantity_actually_picked < step.quantity_to_pick
                  const isEditing = editingStep === step.guid

                  return (
                    <tr key={step.guid} className="border-b border-border/60">
                      <td className="py-2 tabular-nums text-muted-foreground">
                        {step.step_sequence}
                      </td>
                      <td className="py-2">
                        <p className="font-medium text-foreground">{product?.sku ?? "—"}</p>
                        <p className="text-xs text-muted-foreground">{product?.name ?? ""}</p>
                      </td>
                      <td className="py-2 text-muted-foreground">
                        {location?.location_code ?? "—"}
                      </td>
                      <td className="py-2 text-right tabular-nums">{step.quantity_to_pick}</td>
                      <td className="py-2 text-right">
                        {isEditing ? (
                          <div className="flex items-center justify-end gap-1">
                            <Input
                              autoFocus
                              type="number"
                              min={0}
                              value={draftQuantity}
                              onChange={(e) => setDraftQuantity(e.target.value)}
                              onKeyDown={(e) => {
                                if (e.key === "Enter") handleMarkPicked(step)
                                if (e.key === "Escape") setEditingStep(null)
                              }}
                              className="h-7 w-16 text-right"
                            />
                            <Button
                              size="icon-xs"
                              aria-label="Confirm picked quantity"
                              disabled={saving}
                              onClick={() => handleMarkPicked(step)}
                            >
                              <Check className="size-3.5" />
                            </Button>
                          </div>
                        ) : (
                          <span className="tabular-nums">
                            {isDone ? step.quantity_actually_picked : "—"}
                          </span>
                        )}
                      </td>
                      <td className="py-2">
                        {isShort ? (
                          <Badge variant="outline" className="text-destructive">
                            <TriangleAlert className="size-3" />
                            Short
                          </Badge>
                        ) : isDone ? (
                          <Badge variant="default">Picked</Badge>
                        ) : (
                          <Badge variant="outline">Pending</Badge>
                        )}
                      </td>
                      <td className="py-2 text-right">
                        <DropdownMenu>
                          <DropdownMenuTrigger asChild>
                            <Button
                              size="icon-xs"
                              variant="ghost"
                              aria-label={`Actions for step ${step.step_sequence}`}
                            >
                              <MoreHorizontal className="size-4" />
                            </Button>
                          </DropdownMenuTrigger>
                          <DropdownMenuContent align="end">
                            <DropdownMenuItem
                              disabled={isDone}
                              title={isDone ? "This step is already completed." : undefined}
                              onSelect={() => {
                                setError(null)
                                setDraftQuantity(String(step.quantity_to_pick))
                                setEditingStep(step.guid)
                              }}
                            >
                              <Check className="size-4" />
                              Mark Picked
                            </DropdownMenuItem>
                          </DropdownMenuContent>
                        </DropdownMenu>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          )}

          {error && (
            <div className="mt-3 rounded-md border border-destructive/20 bg-destructive/10 p-3 text-sm text-destructive">
              {error}
            </div>
          )}

          <p className="mt-3 text-xs text-muted-foreground">
            Sequence and location are fixed — this list records what was actually picked, it
            can&apos;t reorder or reassign a step.
          </p>
        </div>

        <div className="flex items-center justify-between border-t border-border px-4 py-3">
          <span className="text-sm text-muted-foreground">
            {completed} of {steps.length} steps complete
          </span>
          <Button
            size="sm"
            variant="outline"
            disabled={!allComplete}
            title={allComplete ? undefined : "Available once every step has been marked picked."}
            onClick={onViewDiscrepancy}
          >
            View Discrepancy Report
          </Button>
        </div>
      </SheetContent>
    </Sheet>
  )
}
