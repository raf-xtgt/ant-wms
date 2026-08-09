"use client"

import { useCallback, useEffect, useMemo, useState } from "react"
import { Check, Cog, TriangleAlert } from "lucide-react"
import {
  orderItemService,
  orderService,
  pickingRouteService,
  pickingStepService,
} from "@/lib/api/service"
import type {
  OrderItemResponse,
  OrderResponse,
  PickingRouteResponse,
  PickingStepResponse,
  ProductResponse,
  WarehouseResponse,
  WhLayoutNodeLocationResponse,
} from "@/lib/api/model"
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { fetchLocationMap, fetchProductMap } from "@/components/fulfillment/lookups"
import { formatDate, orderStatusBadge } from "@/components/fulfillment/status"
import { DiscrepancyReportModal } from "@/components/fulfillment/DiscrepancyReportModal"
import { PackingListModal } from "@/components/fulfillment/PackingListModal"
import { FinalizeShippedDialog } from "@/components/fulfillment/FinalizeShippedDialog"

interface OrderDetailSheetProps {
  order: OrderResponse
  warehouses: WarehouseResponse[]
  onClose: () => void
  /** Fired whenever the order changed, so the list behind can refresh. */
  onChanged: () => void
}

type OpenPanel = "discrepancy" | "packing" | "finalize" | null

export function OrderDetailSheet({
  order: initialOrder,
  warehouses,
  onClose,
  onChanged,
}: OrderDetailSheetProps) {
  const [order, setOrder] = useState(initialOrder)
  const [items, setItems] = useState<OrderItemResponse[]>([])
  const [products, setProducts] = useState<Map<string, ProductResponse>>(new Map())
  const [locations, setLocations] = useState<Map<string, WhLayoutNodeLocationResponse>>(new Map())
  const [route, setRoute] = useState<PickingRouteResponse | null>(null)
  const [steps, setSteps] = useState<PickingStepResponse[]>([])
  const [loading, setLoading] = useState(true)

  const [panel, setPanel] = useState<OpenPanel>(null)
  const [generatingRoute, setGeneratingRoute] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Picked-quantity drafts, keyed by step guid — pre-populated with quantity_to_pick
  // so the common case (fully picked) is a single click, not a typed value.
  const [draftQuantities, setDraftQuantities] = useState<Map<string, string>>(new Map())
  const [markingStep, setMarkingStep] = useState<string | null>(null)

  const warehouseName =
    warehouses.find((w) => w.guid === order.warehouse_guid)?.name ?? "—"

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const [orderItems, routes] = await Promise.all([
        orderItemService.list({ order_guid: order.guid, limit: 100 }),
        pickingRouteService.list({ order_guid: order.guid, limit: 100 }),
      ])
      setItems(orderItems)

      // One route per order in this phase; the list is newest-first.
      const currentRoute = routes[0] ?? null
      setRoute(currentRoute)
      const routeSteps = currentRoute
        ? await pickingStepService.list({ route_guid: currentRoute.guid, limit: 100 })
        : []
      setSteps(routeSteps)

      const [productMap, locationMap] = await Promise.all([
        fetchProductMap([
          ...orderItems.map((item) => item.product_guid),
          ...routeSteps.map((step) => step.product_guid),
        ]),
        fetchLocationMap(routeSteps.map((step) => step.location_guid)),
      ])
      setProducts(productMap)
      setLocations(locationMap)
    } catch (err) {
      console.error(err)
    } finally {
      setLoading(false)
    }
  }, [order.guid])

  useEffect(() => {
    load()
  }, [load])

  // Any pending step without a draft yet starts pre-populated at its full qty-to-pick.
  useEffect(() => {
    setDraftQuantities((prev) => {
      const next = new Map(prev)
      for (const step of steps) {
        if (step.status !== "completed" && !next.has(step.guid)) {
          next.set(step.guid, String(step.quantity_to_pick))
        }
      }
      return next
    })
  }, [steps])

  // Re-reads the order header plus its lines and route, and lets the list behind know.
  const refreshAll = useCallback(async () => {
    try {
      setOrder(await orderService.get(order.guid))
    } catch (err) {
      console.error(err)
    }
    await load()
    onChanged()
  }, [order.guid, load, onChanged])

  const completedSteps = steps.filter((s) => s.status === "completed").length
  const allStepsDone = steps.length > 0 && completedSteps === steps.length

  const packingLines = useMemo(
    () =>
      items.map((item) => ({
        guid: item.guid,
        product_sku: products.get(item.product_guid)?.sku ?? "—",
        product_name: products.get(item.product_guid)?.name ?? "",
        quantity_picked: item.quantity_picked,
      })),
    [items, products]
  )

  const handleGenerateRoute = async () => {
    setGeneratingRoute(true)
    setError(null)
    try {
      await orderService.generatePickingRoute(order.guid)
      await refreshAll()
    } catch (err: unknown) {
      // The backend refuses to build a partial route and names the SKUs it
      // could not resolve — surface that verbatim, it is the actionable part.
      setError(err instanceof Error ? err.message : "Failed to generate picking route")
    } finally {
      setGeneratingRoute(false)
    }
  }

  const handleMarkStepPicked = async (step: PickingStepResponse) => {
    const raw = draftQuantities.get(step.guid) ?? String(step.quantity_to_pick)
    const quantity = Number(raw)
    if (!Number.isFinite(quantity) || quantity < 0) {
      setError("Enter a quantity of zero or more")
      return
    }
    setMarkingStep(step.guid)
    setError(null)
    try {
      await pickingStepService.markPicked(step.guid, { quantity_actually_picked: quantity })
      await refreshAll()
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to mark step picked")
    } finally {
      setMarkingStep(null)
    }
  }

  const badge = orderStatusBadge(order.status)
  const hasRoute = route !== null

  return (
    <>
      <Sheet open onOpenChange={(next) => !next && onClose()}>
        <SheetContent className="flex w-full flex-col sm:max-w-2xl">
          <SheetHeader>
            <SheetTitle className="flex items-center gap-2 tabular-nums">
              {order.order_number}
              <Badge variant={badge.variant}>{badge.label}</Badge>
            </SheetTitle>
            <p className="text-sm text-muted-foreground">
              {warehouseName} · {order.channel ?? "No channel"} · Created{" "}
              {formatDate(order.created_date)}
            </p>
          </SheetHeader>

          <div className="flex-1 space-y-5 overflow-y-auto px-4">
            <section>
              <h3 className="mb-2 flex items-center gap-2 text-xs font-medium tracking-wide text-muted-foreground uppercase">
                Line Items
                {hasRoute && (
                  <Badge variant="secondary" className="normal-case">
                    <Cog className="size-3" />
                    Deterministic
                  </Badge>
                )}
                {hasRoute && (
                  <span className="normal-case font-normal text-muted-foreground">
                    {completedSteps} of {steps.length} picked
                  </span>
                )}
              </h3>

              {loading ? (
                <p className="py-4 text-sm text-muted-foreground">Loading...</p>
              ) : items.length === 0 ? (
                <p className="py-4 text-sm text-muted-foreground">
                  This order has no line items — picking route generation will refuse it.
                </p>
              ) : !hasRoute ? (
                <table className="w-full text-left text-sm">
                  <thead>
                    <tr className="border-b border-border text-xs font-medium tracking-wide text-muted-foreground uppercase">
                      <th className="py-2">Product</th>
                      <th className="w-28 py-2 text-right">Qty Requested</th>
                    </tr>
                  </thead>
                  <tbody>
                    {items.map((item) => {
                      const product = products.get(item.product_guid)
                      return (
                        <tr key={item.guid} className="border-b border-border/60">
                          <td className="py-2">
                            <p className="font-medium text-foreground">{product?.sku ?? "—"}</p>
                            <p className="text-xs text-muted-foreground">{product?.name ?? ""}</p>
                          </td>
                          <td className="py-2 text-right tabular-nums">
                            {item.quantity_requested}
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              ) : (
                <table className="w-full text-left text-sm">
                  <thead>
                    <tr className="border-b border-border text-xs font-medium tracking-wide text-muted-foreground uppercase">
                      <th className="w-10 py-2">Seq</th>
                      <th className="py-2">Product</th>
                      <th className="py-2">Location</th>
                      <th className="w-24 py-2 text-right">Qty to Pick</th>
                      <th className="w-32 py-2 text-right">Picked</th>
                      <th className="w-24 py-2">Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {steps.map((step) => {
                      const product = products.get(step.product_guid)
                      const location = locations.get(step.location_guid)
                      const isDone = step.status === "completed"
                      const isShort = isDone && step.quantity_actually_picked < step.quantity_to_pick
                      const canEdit = order.status === "picking" && !isDone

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
                            {canEdit ? (
                              <div className="flex items-center justify-end gap-1">
                                <Input
                                  type="number"
                                  min={0}
                                  value={draftQuantities.get(step.guid) ?? String(step.quantity_to_pick)}
                                  onChange={(e) =>
                                    setDraftQuantities((prev) =>
                                      new Map(prev).set(step.guid, e.target.value)
                                    )
                                  }
                                  onKeyDown={(e) => {
                                    if (e.key === "Enter") handleMarkStepPicked(step)
                                  }}
                                  className="h-7 w-16 text-right"
                                />
                                <Button
                                  size="icon-xs"
                                  aria-label={`Mark step ${step.step_sequence} picked`}
                                  disabled={markingStep === step.guid}
                                  onClick={() => handleMarkStepPicked(step)}
                                >
                                  <Check className="size-3.5" />
                                </Button>
                              </div>
                            ) : (
                              <span className="inline-flex items-center gap-1 tabular-nums">
                                {isDone ? step.quantity_actually_picked : "—"}
                                {isShort && (
                                  <TriangleAlert className="size-3.5 text-destructive" />
                                )}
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
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              )}
            </section>

            {error && (
              <div className="rounded-md border border-destructive/20 bg-destructive/10 p-3 text-sm text-destructive">
                {error}
              </div>
            )}
          </div>

          <div className="flex items-center justify-end gap-2 border-t border-border px-4 py-3">
            <Button variant="outline" size="sm" onClick={onClose}>
              Close
            </Button>

            {order.status === "pending" && (
              <Button size="sm" onClick={handleGenerateRoute} disabled={generatingRoute}>
                {generatingRoute ? "Generating..." : "Generate Picking Route →"}
              </Button>
            )}

            {order.status === "picking" && (
              <>
                <Button variant="outline" size="sm" onClick={() => setPanel("discrepancy")}>
                  View Discrepancy Report
                </Button>
                <Button
                  size="sm"
                  disabled={!allStepsDone}
                  title={
                    allStepsDone ? undefined : "Available once every step has been marked picked."
                  }
                  onClick={() => setPanel("finalize")}
                >
                  Finalize &amp; Mark Shipped →
                </Button>
              </>
            )}

            {order.status === "packed" && (
              <>
                <Button variant="outline" size="sm" onClick={() => setPanel("packing")}>
                  View Packing List
                </Button>
                <Button size="sm" onClick={() => setPanel("finalize")}>
                  Finalize &amp; Mark Shipped →
                </Button>
              </>
            )}

            {order.status === "shipped" && (
              <Button variant="outline" size="sm" onClick={() => setPanel("packing")}>
                View Packing List
              </Button>
            )}
          </div>
        </SheetContent>
      </Sheet>

      {panel === "discrepancy" && (
        <DiscrepancyReportModal order={order} onClose={() => setPanel(null)} />
      )}

      {panel === "packing" && (
        <PackingListModal order={order} lines={packingLines} onClose={() => setPanel(null)} />
      )}

      {panel === "finalize" && (
        <FinalizeShippedDialog
          order={order}
          onClose={() => setPanel(null)}
          onShipped={async () => {
            setPanel(null)
            await refreshAll()
          }}
        />
      )}
    </>
  )
}
