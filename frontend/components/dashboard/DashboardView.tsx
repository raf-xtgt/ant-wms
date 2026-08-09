"use client"

import { useEffect, useState } from "react"
import Link from "next/link"
import type { Route } from "next"
import {
  Boxes,
  Database,
  PackageOpen,
  Shuffle,
  Sparkles,
  TrendingUp,
  Truck,
  Wallet,
} from "lucide-react"
import { LoadingState } from "@/components/ui/loading-state"
import { formatRelative } from "@/components/market-trends/format"
import { dashboardService } from "@/lib/api/service"
import type {
  AgentKey,
  DashboardAgentSnapshot,
  DashboardOrderFunnel,
  DashboardSummaryResponse,
} from "@/lib/api/model"

const currencyFormatter = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
})

const FUNNEL_STAGES: { key: keyof DashboardOrderFunnel; label: string }[] = [
  { key: "pending", label: "Pending" },
  { key: "picking", label: "Picking" },
  { key: "packed", label: "Packed" },
  { key: "shipped", label: "Shipped" },
]

/**
 * Keyed off the API's stable `key`, never the display name — the backend owns
 * the wording of `name` and is free to reword it.
 */
const AGENT_DETAILS: Record<
  AgentKey,
  { icon: React.ComponentType<{ className?: string }>; href: Route }
> = {
  data_engineer: { icon: Database, href: "/goods-allocation" },
  putaway_planner: { icon: Boxes, href: "/goods-allocation" },
  market_trend_analyst: { icon: TrendingUp, href: "/market-trends" },
  warehouse_optimization: { icon: Shuffle, href: "/market-trends" },
}

export function DashboardView() {
  const [summary, setSummary] = useState<DashboardSummaryResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    dashboardService
      .getSummary()
      .then(setSummary)
      .catch((err: unknown) =>
        setError(err instanceof Error ? err.message : "Failed to load dashboard")
      )
      .finally(() => setLoading(false))
  }, [])

  if (loading) return <LoadingState label="Loading dashboard..." />

  if (error) {
    return (
      <div className="flex flex-1 flex-col p-6">
        <p className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive">
          {error}
        </p>
      </div>
    )
  }

  if (!summary) return null

  const { inventory_health, order_funnel, agents, inventory_value } = summary

  return (
    <div className="flex flex-1 flex-col overflow-auto p-6">
      <div className="grid gap-4 md:grid-cols-3">
        <Tile href="/goods-allocation" icon={PackageOpen} label="Inventory Health">
          <p className="mt-2 text-2xl font-semibold text-foreground">
            {inventory_health.total_skus}
          </p>
          <p className="text-xs text-muted-foreground">
            {inventory_health.total_skus === 1 ? "SKU" : "SKUs"} tracked
          </p>
          <p className="mt-2 text-sm text-muted-foreground">
            <span className="font-medium text-foreground">
              {inventory_health.low_stock_count}
            </span>{" "}
            below reorder point
          </p>
        </Tile>

        <Tile href="/fulfillment" icon={Truck} label="Order Funnel">
          <dl className="mt-2 space-y-1">
            {FUNNEL_STAGES.map((stage) => (
              <div key={stage.key} className="flex items-baseline justify-between">
                <dt className="text-sm text-muted-foreground">{stage.label}</dt>
                <dd className="text-sm font-medium text-foreground">
                  {order_funnel[stage.key]}
                </dd>
              </div>
            ))}
          </dl>
        </Tile>

        <Tile href="/goods-allocation" icon={Wallet} label="Inventory Value">
          <p className="mt-2 text-2xl font-semibold text-foreground">
            {currencyFormatter.format(inventory_value)}
          </p>
          <p className="text-xs text-muted-foreground">on-hand quantity × unit cost</p>
        </Tile>

        <AgentActivityTile agents={agents} />
      </div>
    </div>
  )
}

function Tile({
  href,
  icon: Icon,
  label,
  children,
}: {
  href: Route
  icon: React.ComponentType<{ className?: string }>
  label: string
  children: React.ReactNode
}) {
  return (
    <Link
      href={href}
      className="rounded-lg border border-border p-4 transition-colors hover:bg-accent/40"
    >
      <div className="flex items-center gap-2">
        <Icon className="size-4 text-muted-foreground" />
        <span className="text-xs font-medium text-muted-foreground">{label}</span>
      </div>
      {children}
    </Link>
  )
}

/**
 * The agent tile carries the app's "an AI agent did this" language — violet
 * accent plus Sparkles, same as AgentActivityIndicator and the journey
 * diagram's badges. The other three tiles stay deliberately plain so the
 * colour keeps meaning something.
 *
 * The tile itself is not a link: each agent row is one, and nesting anchors is
 * invalid HTML.
 */
function AgentActivityTile({ agents }: { agents: DashboardAgentSnapshot[] }) {
  return (
    <div className="rounded-lg border border-border p-4 md:col-span-3">
      <div className="flex items-center gap-2">
        <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-violet-500/20">
          <Sparkles className="size-3.5 text-violet-600 dark:text-violet-400" />
        </span>
        <span className="text-xs font-medium text-violet-700 dark:text-violet-300">
          Agent Activity
        </span>
      </div>

      <div className="mt-3 grid gap-2 sm:grid-cols-2">
        {agents.map((agent) => (
          <AgentRow key={agent.key} agent={agent} />
        ))}
      </div>
    </div>
  )
}

function AgentRow({ agent }: { agent: DashboardAgentSnapshot }) {
  // Falls back rather than crashing if the backend ever grows a fifth agent
  // before this map catches up.
  const details = AGENT_DETAILS[agent.key] ?? { icon: Sparkles, href: "/dashboard" as Route }
  const Icon = details.icon

  return (
    <Link
      href={details.href}
      className="flex items-center gap-3 rounded-md border border-violet-500/20 bg-violet-500/5 px-3 py-2 transition-colors hover:bg-violet-500/10"
    >
      <Icon className="size-4 shrink-0 text-violet-600 dark:text-violet-400" />
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-medium text-foreground">{agent.name}</p>
        <p className="truncate text-xs text-muted-foreground">{agent.headline}</p>
      </div>
      <span className="shrink-0 text-xs text-muted-foreground">
        {formatRelative(agent.last_active)}
      </span>
    </Link>
  )
}
