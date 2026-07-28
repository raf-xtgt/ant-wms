"use client"

import { Cog, Bot } from "lucide-react"
import type { OrderResponse, WarehouseResponse } from "@/lib/api/model"
import { Badge } from "@/components/ui/badge"
import { formatDate, orderStatusBadge, routeLabel } from "@/components/fulfillment/status"

interface OrdersTableProps {
  orders: OrderResponse[]
  warehouses: WarehouseResponse[]
  onOpen: (order: OrderResponse) => void
}

export function OrdersTable({ orders, warehouses, onOpen }: OrdersTableProps) {
  const warehouseNames = new Map(warehouses.map((w) => [w.guid, w.name]))

  return (
    <table className="w-full text-left text-sm">
      <thead className="sticky top-0 bg-background">
        <tr className="border-b border-border text-xs font-medium tracking-wide text-muted-foreground uppercase">
          <th className="px-6 py-2.5">Order #</th>
          <th className="px-6 py-2.5">Warehouse</th>
          <th className="px-6 py-2.5">Channel</th>
          <th className="px-6 py-2.5 text-right">Items</th>
          <th className="px-6 py-2.5">Status</th>
          <th className="px-6 py-2.5">Route</th>
          <th className="px-6 py-2.5">Created</th>
        </tr>
      </thead>
      <tbody>
        {orders.map((order) => {
          const badge = orderStatusBadge(order.status)
          const method = order.route_generation_method

          return (
            <tr
              key={order.guid}
              onClick={() => onOpen(order)}
              className="cursor-pointer border-b border-border/60 transition-colors hover:bg-accent/40"
            >
              <td className="px-6 py-2.5 font-medium text-foreground tabular-nums">
                {order.order_number}
              </td>
              <td className="px-6 py-2.5 text-muted-foreground">
                {warehouseNames.get(order.warehouse_guid) ?? "—"}
              </td>
              <td className="px-6 py-2.5 text-muted-foreground">{order.channel ?? "—"}</td>
              <td className="px-6 py-2.5 text-right tabular-nums">{order.item_count}</td>
              <td className="px-6 py-2.5">
                <Badge variant={badge.variant}>{badge.label}</Badge>
              </td>
              <td className="px-6 py-2.5 text-muted-foreground">
                <span className="flex items-center gap-1.5">
                  {method === "deterministic" && <Cog className="size-3.5 shrink-0" />}
                  {method === "agentic" && <Bot className="size-3.5 shrink-0" />}
                  {routeLabel(method)}
                </span>
              </td>
              <td className="px-6 py-2.5 text-muted-foreground tabular-nums">
                {formatDate(order.created_date)}
              </td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}
