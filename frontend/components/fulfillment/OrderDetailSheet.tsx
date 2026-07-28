"use client"

import { useCallback, useEffect, useMemo, useState } from "react"
import { Bot, Cog, TriangleAlert } from "lucide-react"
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
} from "@/lib/api/model"
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { fetchProductMap } from "@/components/fulfillment/lookups"
import { formatDate, orderStatusBadge } from "@/components/fulfillment/status"
import { GenerateRouteModal } from "@/components/fulfillment/GenerateRouteModal"
import { PickingListSheet } from "@/components/fulfillment/PickingListSheet"
import { DiscrepancyReportModal } from "@/components/fulfillment/DiscrepancyReportModal"
import { PackingListModal } from "@/components/fulfillment/PackingListModal"
import { MarkShippedDialog } from "@/components/fulfillment/MarkShippedDialog"

interface OrderDetailSheetProps {
  order: OrderResponse
  warehouses: WarehouseResponse[]
  onClose: () => void
  /** Fired whenever the order changed, so the list behind can refresh. */
  onChanged: () => void
}

type OpenPanel = "generate" | "picking" | "discrepancy" | "packing" | "shipped" | null

export function OrderDetailSheet({
  order: initialOrder,
  warehouses,
  onClose,
  onChanged,
}: OrderDetailSheetProps) {
  const [order, setOrder] = useState(initialOrder)
  const [items, setItems] = useState<OrderItemResponse[]>([])
  const [products, setProducts] = useState<Map<string, ProductResponse>>(new Map())
  const [route, setRoute] = useState<PickingRouteResponse | null>(null)
  const [steps, setSteps] = useState<PickingStepResponse[]>([])
  const [loading, setLoading] = useState(true)

  const [panel, setPanel] = useState<OpenPanel>(null)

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
      setProducts(await fetchProductMap(orderItems.map((item) => item.product_guid)))

      // One route per order in this phase; the list is newest-first.
      const currentRoute = routes[0] ?? null
      setRoute(currentRoute)
      setSteps(
        currentRoute
          ? await pickingStepService.list({ route_guid: currentRoute.guid, limit: 100 })
          : []
      )
    } catch (err) {
      console.error(err)
    } finally {
      setLoading(false)
    }
  }, [order.guid])

  useEffect(() => {
    load()
  }, [load])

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
  const routeCompleted = route?.status === "completed" || allStepsDone

  const unitCount = useMemo(
    () => items.reduce((sum, item) => sum + item.quantity_requested, 0),
    [items]
  )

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

  const badge = orderStatusBadge(order.status)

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
              <h3 className="mb-2 text-xs font-medium tracking-wide text-muted-foreground uppercase">
                Line Items
              </h3>
              {loading ? (
                <p className="py-4 text-sm text-muted-foreground">Loading...</p>
              ) : items.length === 0 ? (
                <p className="py-4 text-sm text-muted-foreground">
                  This order has no line items — picking route generation will refuse it.
                </p>
              ) : (
                <table className="w-full text-left text-sm">
                  <thead>
                    <tr className="border-b border-border text-xs font-medium tracking-wide text-muted-foreground uppercase">
                      <th className="py-2">Product</th>
                      <th className="w-28 py-2 text-right">Qty Requested</th>
                      <th className="w-28 py-2 text-right">Qty Picked</th>
                    </tr>
                  </thead>
                  <tbody>
                    {items.map((item) => {
                      const product = products.get(item.product_guid)
                      // Only a finished route makes a gap meaningful — mid-pick,
                      // an unpicked line is simply not reached yet.
                      const isShort =
                        routeCompleted && item.quantity_picked < item.quantity_requested

                      return (
                        <tr key={item.guid} className="border-b border-border/60">
                          <td className="py-2">
                            <p className="font-medium text-foreground">{product?.sku ?? "—"}</p>
                            <p className="text-xs text-muted-foreground">{product?.name ?? ""}</p>
                          </td>
                          <td className="py-2 text-right tabular-nums">
                            {item.quantity_requested}
                          </td>
                          <td className="py-2 text-right tabular-nums">
                            <span className="inline-flex items-center gap-1">
                              {item.quantity_picked}
                              {isShort && (
                                <TriangleAlert className="size-3.5 text-destructive" />
                              )}
                            </span>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              )}
            </section>

            <section>
              <h3 className="mb-2 flex items-center gap-2 text-xs font-medium tracking-wide text-muted-foreground uppercase">
                Picking Route
                {route && (
                  <Badge variant="secondary">
                    {route.generation_method === "agentic" ? (
                      <Bot className="size-3" />
                    ) : (
                      <Cog className="size-3" />
                    )}
                    {route.generation_method === "agentic" ? "Agentic" : "Deterministic"}
                  </Badge>
                )}
              </h3>
              {route ? (
                <p className="text-sm text-muted-foreground">
                  Generated {formatDate(route.created_date)} · {completedSteps} of {steps.length}{" "}
                  steps complete
                </p>
              ) : (
                <p className="text-sm text-muted-foreground">No route generated yet.</p>
              )}
            </section>
          </div>

          <div className="flex items-center justify-end gap-2 border-t border-border px-4 py-3">
            <Button variant="outline" size="sm" onClick={onClose}>
              Close
            </Button>

            {order.status === "pending" && (
              <Button size="sm" onClick={() => setPanel("generate")}>
                Generate Picking Route →
              </Button>
            )}

            {order.status === "picking" && !allStepsDone && (
              <Button size="sm" disabled={!route} onClick={() => setPanel("picking")}>
                View Picking List →
              </Button>
            )}

            {order.status === "picking" && allStepsDone && (
              <Button size="sm" onClick={() => setPanel("discrepancy")}>
                View Discrepancy Report →
              </Button>
            )}

            {order.status === "packed" && (
              <>
                <Button variant="outline" size="sm" onClick={() => setPanel("packing")}>
                  View Packing List
                </Button>
                <Button size="sm" onClick={() => setPanel("shipped")}>
                  Mark Shipped →
                </Button>
              </>
            )}
          </div>
        </SheetContent>
      </Sheet>

      {panel === "generate" && (
        <GenerateRouteModal
          order={order}
          lineCount={items.length}
          unitCount={unitCount}
          onClose={() => setPanel(null)}
          onGenerated={async () => {
            setPanel(null)
            await refreshAll()
          }}
        />
      )}

      {panel === "picking" && route && (
        <PickingListSheet
          order={order}
          route={route}
          onClose={() => setPanel(null)}
          onChanged={refreshAll}
          onViewDiscrepancy={() => setPanel("discrepancy")}
        />
      )}

      {panel === "discrepancy" && (
        <DiscrepancyReportModal
          order={order}
          onClose={() => setPanel(null)}
          // Proceeding is navigation, not a state change — packing confirmation
          // in the next modal is the actual gate.
          onProceed={() => setPanel("packing")}
        />
      )}

      {panel === "packing" && (
        <PackingListModal
          order={order}
          lines={packingLines}
          readOnly={order.status !== "picking"}
          onClose={() => setPanel(null)}
          onConfirmed={async () => {
            setPanel(null)
            await refreshAll()
          }}
        />
      )}

      {panel === "shipped" && (
        <MarkShippedDialog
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
