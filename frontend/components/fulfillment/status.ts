import type { OrderStatus } from "@/lib/api/model"

type BadgeVariant = "outline" | "secondary" | "default" | "destructive"

/** Order status → badge label + variant, shared by the list and the detail sheet. */
export const ORDER_STATUS_BADGE: Record<string, { label: string; variant: BadgeVariant }> = {
  pending: { label: "Pending", variant: "outline" },
  picking: { label: "Picking", variant: "secondary" },
  packed: { label: "Packed", variant: "default" },
  shipped: { label: "Shipped", variant: "default" },
  cancelled: { label: "Cancelled", variant: "outline" },
}

export function orderStatusBadge(status: string) {
  return ORDER_STATUS_BADGE[status] ?? { label: status, variant: "outline" as const }
}

export const ORDER_STATUS_FILTERS: { value: OrderStatus | ""; label: string }[] = [
  { value: "", label: "All" },
  { value: "pending", label: "Pending" },
  { value: "picking", label: "Picking" },
  { value: "packed", label: "Packed" },
  { value: "shipped", label: "Shipped" },
  { value: "cancelled", label: "Cancelled" },
]

/** The ROUTE column: the order's most recent generation_method, or "not generated". */
export function routeLabel(method: "deterministic" | "agentic" | null): string {
  if (method === "deterministic") return "Deterministic"
  if (method === "agentic") return "Agentic"
  return "— not generated"
}

export function formatDate(value: string): string {
  const parsed = new Date(value)
  return Number.isNaN(parsed.getTime()) ? "—" : parsed.toISOString().slice(0, 10)
}
