"use client"

import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { useRouter } from "next/navigation"
import {
  AlertTriangle,
  ArrowRight,
  Info,
  Search,
  Sparkles,
  TrendingDown,
  TrendingUp,
  X,
} from "lucide-react"
import { Button } from "@/components/ui/button"
import { LoadingState } from "@/components/ui/loading-state"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import {
  AgentActivityIndicator,
  useMinDuration,
} from "@/components/agents/AgentActivityIndicator"
import { AiRationaleHint } from "@/components/agents/AiRationaleHint"
import { agentsService, productService } from "@/lib/api/service"
import type {
  DemandClassification,
  MarketTrendCycleResponse,
  ProductResponse,
} from "@/lib/api/model"
import { cn } from "@/lib/utils"
import {
  datasetNameFromUrn,
  formatRelative,
  parseUtc,
} from "@/components/market-trends/format"

const ALL_CLASSIFICATIONS = "__all__"
const PAGE_SIZE = 25

// A trust gate plus two LLM calls is real work; the upload wizards' 1200ms floor
// would let a warm cycle flash past too fast to read as anything but a glitch.
const AGENT_MIN_DURATION_MS = 2200

const CLASSIFICATION_LABELS: Record<string, string> = {
  "trending-up": "trending-up",
  "stable-demand": "stable-demand",
  "declining-demand": "declining-demand",
}

/**
 * The classification cell.
 *
 * `demand_classification` is never null — the column defaults to
 * "stable-demand" — so a product the agent has never looked at is
 * indistinguishable from one it deliberately called stable unless you check
 * `last_analysis_date`. That check is what separates "○ not yet analyzed" from
 * a real verdict, and getting it wrong would attribute a default to an agent.
 */
function ClassificationTag({ product }: { product: ProductResponse }) {
  if (product.last_analysis_date === null) {
    return <span className="text-xs text-muted-foreground">○ not yet analyzed</span>
  }

  const value = product.demand_classification
  const label = CLASSIFICATION_LABELS[value] ?? value

  if (value === "trending-up") {
    return (
      <span className="inline-flex items-center gap-1 text-xs font-medium text-blue-600 dark:text-blue-400">
        <TrendingUp className="size-3.5" />
        {label}
      </span>
    )
  }
  if (value === "declining-demand") {
    return (
      <span className="inline-flex items-center gap-1 text-xs font-medium text-red-600 dark:text-red-400">
        <TrendingDown className="size-3.5" />
        {label}
      </span>
    )
  }
  return (
    <span className="inline-flex items-center gap-1 text-xs font-medium text-green-600 dark:text-green-400">
      <span aria-hidden>●</span>
      {label}
    </span>
  )
}

function DeclinedBanner({ result }: { result: MarketTrendCycleResponse }) {
  const router = useRouter()
  const gate = result.trust_gate
  const datasets = (gate?.datasets_checked ?? []).map(datasetNameFromUrn)
  const descriptions = (gate?.failing_assertions ?? [])
    .map((a) => a.description)
    .filter((d): d is string => Boolean(d))

  return (
    <div className="mx-6 mt-4 rounded-md border border-amber-500/30 bg-amber-500/10 p-4">
      <p className="flex items-center gap-2 text-sm font-medium text-amber-700 dark:text-amber-400">
        <AlertTriangle className="size-4 shrink-0" />
        Analysis declined this cycle
      </p>

      <p className="mt-2 text-sm text-amber-700/90 dark:text-amber-300/90">
        Market Trend Analyst Agent found no new sales recorded recently and has marked the
        current data as stale — rather than risk an out-of-date verdict, it declined to
        reclassify anything this cycle.
      </p>

      <p className="mt-2 text-xs text-amber-700/70 dark:text-amber-300/70">
        It checked{" "}
        <span className="font-medium">
          {datasets.length > 0 ? datasets.join(", ") : "its source datasets"}
        </span>{" "}
        in DataHub before deciding — the freshness assertion is currently failing:
      </p>

      {descriptions.length > 0 && (
        <ul className="mt-1 space-y-1 pl-4">
          {descriptions.map((description, i) => (
            <li key={i} className="text-xs text-amber-800/80 italic dark:text-amber-200/80">
              &ldquo;{description}&rdquo;
            </li>
          ))}
        </ul>
      )}

      <p className="mt-3 text-sm text-amber-700/90 dark:text-amber-300/90">
        A stale answer beats a missing one — classifications below are unchanged from the last
        trusted run.{" "}
        {/* The gate declines before velocity is ever queried, so eligible_count
            is genuinely 0 here — "0 of 0 eligible SKUs" would read as a bug. */}
        {result.eligible_count > 0
          ? `0 of ${result.eligible_count} eligible SKUs reclassified this cycle.`
          : "Nothing was reclassified this cycle."}
      </p>

      <p className="mt-3 text-sm text-amber-700/90 dark:text-amber-300/90">
        The freshness check reads the most recent order date — creating one clears it. Fastest
        way there:
      </p>
      <Button
        size="xs"
        variant="outline"
        className="mt-2 border-amber-500/40 text-amber-800 hover:bg-amber-500/10 dark:text-amber-200"
        onClick={() => router.push("/fulfillment?new=1")}
      >
        Create Fulfillment Sales Order
        <ArrowRight className="size-3.5" />
      </Button>
    </div>
  )
}

function CycleSummary({
  result,
  onDismiss,
}: {
  result: MarketTrendCycleResponse
  onDismiss: () => void
}) {
  // datahub_tag / datahub_doc carry a write STATUS ("ok" / "failed"), not a URN
  // — so the counts below are successes, not just the number of changes.
  const tagsWritten = result.changes.filter((c) => c.datahub_tag === "ok").length
  const docsWritten = result.changes.filter((c) => c.datahub_doc === "ok").length
  const preview = result.changes.slice(0, 2)

  return (
    <div className="mx-6 mt-4 rounded-md border border-violet-500/20 bg-violet-500/5 p-4">
      <div className="flex items-start justify-between gap-2">
        <p className="flex items-center gap-2 text-sm font-medium text-violet-700 dark:text-violet-300">
          <Sparkles className="size-4 shrink-0" />
          Market Trend Analyst — cycle complete
        </p>
        <Button size="icon-xs" variant="ghost" onClick={onDismiss} aria-label="Dismiss">
          <X className="size-3.5" />
        </Button>
      </div>

      <p className="mt-2 text-sm text-foreground">
        {result.eligible_count} SKUs eligible → {result.changes.length} reclassified,{" "}
        {Math.max(0, result.classified_count - result.changes.length)} unchanged
      </p>

      {preview.length > 0 && (
        <ul className="mt-3 space-y-1.5">
          {preview.map((change) => (
            <li key={change.sku} className="flex flex-wrap items-baseline gap-2 text-xs">
              <span className="font-medium text-foreground">{change.sku}</span>
              <span className="text-muted-foreground">
                {change.previous_classification ?? "unclassified"} → {change.new_classification}
              </span>
              <span className="truncate text-muted-foreground italic">
                &ldquo;{change.rationale}&rdquo;
              </span>
            </li>
          ))}
          {result.changes.length > preview.length && (
            <li className="text-xs text-muted-foreground">
              ⋯ {result.changes.length - preview.length} more (see table below)
            </li>
          )}
        </ul>
      )}

      <p className="mt-3 text-xs text-muted-foreground">
        Written to DataHub: {tagsWritten} tags replaced · {docsWritten} rationale docs
      </p>

      {result.errors.length > 0 && (
        <p className="mt-2 text-xs text-amber-600 dark:text-amber-400">
          {result.errors.length} write error{result.errors.length === 1 ? "" : "s"} —{" "}
          {result.errors[0]}
        </p>
      )}
    </div>
  )
}

export function DemandReportTab({ onAnalyzed }: { onAnalyzed: () => void }) {
  const [products, setProducts] = useState<ProductResponse[]>([])
  const [loading, setLoading] = useState(true)
  const [page, setPage] = useState(0)

  const [classification, setClassification] = useState("")
  const [search, setSearch] = useState("")

  const [running, setRunning] = useState(false)
  const [result, setResult] = useState<MarketTrendCycleResponse | null>(null)
  const [dismissed, setDismissed] = useState(false)
  const [runError, setRunError] = useState<string | null>(null)

  // Which SKUs the most recent cycle touched. Session-local on purpose: the ✦
  // means "changed just now", so it should not survive a reload.
  const [changedSkus, setChangedSkus] = useState<Set<string>>(new Set())

  const thinking = useMinDuration(running, AGENT_MIN_DURATION_MS)
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  const fetchProducts = useCallback(
    async (currentClassification: string, currentSearch: string, currentPage: number) => {
      setLoading(true)
      try {
        const rows = await productService.list({
          classification: (currentClassification || undefined) as DemandClassification | undefined,
          search: currentSearch || undefined,
          sort: "last_analysis_date",
          // Unanalyzed SKUs read as "the agent hasn't done its job" — hide them
          // by default and only surface them when the manager is deliberately
          // searching for a specific SKU that may not have been classified yet.
          analyzedOnly: !currentSearch,
          skip: currentPage * PAGE_SIZE,
          limit: PAGE_SIZE,
        })
        setProducts(rows)
      } catch (err) {
        console.error(err)
      } finally {
        setLoading(false)
      }
    },
    [],
  )

  useEffect(() => {
    if (debounceRef.current) clearTimeout(debounceRef.current)
    debounceRef.current = setTimeout(() => {
      fetchProducts(classification, search, page)
    }, 300)
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current)
    }
  }, [classification, search, page, fetchProducts])

  // Any filter change invalidates the current page offset.
  useEffect(() => {
    setPage(0)
  }, [classification, search])

  const handleRun = async () => {
    setRunning(true)
    setRunError(null)
    try {
      const cycle = await agentsService.runMarketTrendAnalyst()
      setResult(cycle)
      setDismissed(false)

      if (cycle.status === "classified") {
        setChangedSkus(new Set(cycle.changes.map((c) => c.sku)))
        // The table is backed by GET /products, not the run response, so it has
        // to be re-read to see what the cycle just wrote.
        await fetchProducts(classification, search, page)
        onAnalyzed()
      }
    } catch (err) {
      setRunError(err instanceof Error ? err.message : "Analysis failed")
    } finally {
      setRunning(false)
    }
  }

  const lastAnalyzed = useMemo(() => {
    const stamps = products
      .map((p) => p.last_analysis_date)
      .filter((d): d is string => d !== null)
      .map((d) => parseUtc(d).getTime())
      .filter((t) => !Number.isNaN(t))
    if (stamps.length === 0) return null
    return new Date(Math.max(...stamps)).toISOString()
  }, [products])

  const hasFilters = Boolean(classification) || search.trim().length > 0
  const showEmptyState = !loading && products.length === 0 && !hasFilters && page === 0
  const showNoResults = !loading && products.length === 0 && !showEmptyState
  const hasNextPage = products.length === PAGE_SIZE

  const runButton = (
    <Button size="xs" onClick={handleRun} disabled={running}>
      <Sparkles className="size-3.5" />
      {running ? "Running Analysis..." : "Run Analysis"}
    </Button>
  )

  return (
    <div className="flex flex-1 flex-col overflow-auto">
      <div className="flex items-center justify-between gap-3 px-6 pt-4">
        <h2 className="text-sm font-semibold text-foreground">Demand Report</h2>
        <div className="flex items-center gap-3">
          <span className="text-xs text-muted-foreground">
            Last analyzed: {formatRelative(lastAnalyzed)}
          </span>
          {runButton}
        </div>
      </div>

      {thinking && (
        <div className="mx-6 mt-4">
          <AgentActivityIndicator
            agentName="Market Trend Analyst"
            action="Checking data freshness, then scoring sales velocity…"
          />
        </div>
      )}

      {runError && (
        <p className="mx-6 mt-4 rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive">
          {runError}
        </p>
      )}

      {/* The declined banner sits where the cycle-complete panel would — never
          both at once, and neither one touches the table below. */}
      {!thinking && !dismissed && result?.status === "declined" && (
        <DeclinedBanner result={result} />
      )}
      {!thinking && !dismissed && result?.status === "classified" && (
        <CycleSummary result={result} onDismiss={() => setDismissed(true)} />
      )}

      <div className="flex flex-wrap items-center gap-3 px-6 py-4">
        <Select
          value={classification || ALL_CLASSIFICATIONS}
          onValueChange={(value) =>
            setClassification(value === ALL_CLASSIFICATIONS ? "" : value)
          }
        >
          <SelectTrigger className="w-52">
            <SelectValue placeholder="All classifications" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL_CLASSIFICATIONS}>All classifications</SelectItem>
            <SelectItem value="trending-up">trending-up</SelectItem>
            <SelectItem value="stable-demand">stable-demand</SelectItem>
            <SelectItem value="declining-demand">declining-demand</SelectItem>
          </SelectContent>
        </Select>

        <div className="relative w-64">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search SKU or name..."
            className="pl-8"
          />
        </div>
      </div>

      {loading ? (
        <LoadingState />
      ) : showEmptyState ? (
        <div className="flex flex-1 items-center justify-center p-6">
          <div className="flex max-w-sm flex-col items-center gap-2 text-center">
            <span className="text-2xl" aria-hidden>
              📈
            </span>
            <p className="text-sm font-medium text-foreground">No demand classifications yet</p>
            <p className="text-sm text-muted-foreground">
              Run the Market Trend Analyst to classify every SKU&apos;s demand trend.
            </p>
            <div className="mt-2">{runButton}</div>
          </div>
        </div>
      ) : showNoResults ? (
        <p className="px-6 py-8 text-center text-sm text-muted-foreground">
          No products match these filters.
        </p>
      ) : (
        <>
          <table className="w-full text-left text-sm">
            <thead className="sticky top-0 bg-background">
              <tr className="border-b border-border text-xs font-medium tracking-wide text-muted-foreground uppercase">
                <th className="px-6 py-2.5">SKU</th>
                <th className="px-6 py-2.5">Name</th>
                <th className="px-6 py-2.5">Classification</th>
                <th className="px-6 py-2.5">Last Analyzed</th>
                <th className="px-6 py-2.5">Rationale</th>
              </tr>
            </thead>
            <tbody>
              {products.map((product) => (
                <tr key={product.guid} className="border-b border-border/60">
                  <td className="px-6 py-2.5 font-medium text-foreground">{product.sku}</td>
                  <td className="px-6 py-2.5 text-muted-foreground">{product.name}</td>
                  <td className="px-6 py-2.5">
                    <span className="flex items-center gap-1.5">
                      <ClassificationTag product={product} />
                      {changedSkus.has(product.sku) && (
                        <Sparkles
                          className="size-3 shrink-0 text-violet-500"
                          aria-label="Reclassified in the most recent cycle"
                        />
                      )}
                    </span>
                  </td>
                  <td className="px-6 py-2.5 text-xs text-muted-foreground">
                    {product.last_analysis_date === null
                      ? "—"
                      : formatRelative(product.last_analysis_date)}
                  </td>
                  <td className="px-6 py-2.5">
                    {/* No rationale means the agent hasn't spoken — an empty
                        tooltip trigger would promise something that isn't there. */}
                    {product.demand_rationale ? (
                      <AiRationaleHint rationale={product.demand_rationale}>
                        <Info className="size-3.5 cursor-help text-muted-foreground" />
                      </AiRationaleHint>
                    ) : (
                      <span className="text-muted-foreground">—</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>

          {(page > 0 || hasNextPage) && (
            <div className={cn(
              "mt-auto flex items-center justify-between border-t border-border px-6 py-2",
              "text-xs text-muted-foreground",
            )}>
              <span>
                Showing {page * PAGE_SIZE + 1}–{page * PAGE_SIZE + products.length}
              </span>
              <div className="flex gap-1.5">
                <Button
                  size="xs"
                  variant="outline"
                  disabled={page === 0}
                  onClick={() => setPage((p) => Math.max(0, p - 1))}
                >
                  Prev
                </Button>
                <Button
                  size="xs"
                  variant="outline"
                  disabled={!hasNextPage}
                  onClick={() => setPage((p) => p + 1)}
                >
                  Next
                </Button>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  )
}
