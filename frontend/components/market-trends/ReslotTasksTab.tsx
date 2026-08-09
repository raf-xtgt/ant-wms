"use client"

import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { AlertTriangle, ArrowRight, Info, MoreHorizontal, Sparkles, X } from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { LoadingState } from "@/components/ui/loading-state"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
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
import { agentsService, shuffleTaskService } from "@/lib/api/service"
import type {
  ShuffleStatusCounts,
  ShuffleTaskBoardItem,
  StaleSkippedSkuResponse,
  WarehouseOptimizationCycleResponse,
} from "@/lib/api/model"
import { formatRelativeMs } from "@/components/market-trends/format"

const ALL_STATUSES = "__all__"
const ALL_PRIORITIES = "__all__"
const AGENT_MIN_DURATION_MS = 2200

const EMPTY_COUNTS: ShuffleStatusCounts = { total: 0, open: 0, completed: 0, cancelled: 0 }

const STATUS_BADGE: Record<string, { label: string; variant: "default" | "secondary" | "outline" | "destructive" }> = {
  pending: { label: "◐ reslot-candidate", variant: "outline" },
  "in-progress": { label: "◐ in progress", variant: "outline" },
  completed: { label: "✓ completed", variant: "secondary" },
  cancelled: { label: "cancelled", variant: "destructive" },
}

/**
 * One skipped SKU, in a sentence a warehouse manager can act on.
 *
 * The backend's own `reason` is real and per-SKU, but phrased for a log —
 * "Assertion failure at 1786017370315ms is after classification at
 * 1786017368287ms". The same two numbers arrive as their own fields, so prefer
 * rebuilding the sentence from those and keep `reason` for the case they're
 * both null (a missing lineage edge, where there was nothing to compare).
 */
function describeStaleSkip(skip: StaleSkippedSkuResponse): string {
  const classified = formatRelativeMs(skip.lineage_timestamp_ms)
  const failed = formatRelativeMs(skip.assertion_failure_after_ms)

  if (classified && failed) {
    return `${skip.sku} skipped: its demand tag was written ${classified}, but the source data failed a freshness assertion ${failed} — after the fact, so the tag can no longer be trusted.`
  }
  return `${skip.sku} skipped: ${skip.reason ?? "no lineage edge to compare against."}`
}

function CycleSummary({
  result,
  onDismiss,
}: {
  result: WarehouseOptimizationCycleResponse
  onDismiss: () => void
}) {
  // The count alone is an assertion; the per-SKU reasons are what make it
  // checkable, which is the whole reason stale_skipped exists alongside it.
  const staleTooltip =
    result.stale_skipped.length > 0
      ? // Joined inline rather than with newlines: AiRationaleHint renders the
        // string straight into TooltipContent, where HTML would collapse them.
        result.stale_skipped.map(describeStaleSkip).join(" — ")
      : null

  return (
    <div className="mx-6 mt-4 rounded-md border border-violet-500/20 bg-violet-500/5 p-4">
      <div className="flex items-start justify-between gap-2">
        <p className="flex items-center gap-2 text-sm font-medium text-violet-700 dark:text-violet-300">
          <Sparkles className="size-4 shrink-0" />
          Warehouse Optimization — cycle complete
        </p>
        <Button size="icon-xs" variant="ghost" onClick={onDismiss} aria-label="Dismiss">
          <X className="size-3.5" />
        </Button>
      </div>

      <p className="mt-2 text-sm text-foreground">
        {result.eligible_count} demand-tagged SKUs eligible
      </p>
      <ul className="mt-1 space-y-1 pl-4 text-sm text-muted-foreground">
        <li>→ {result.tasks_created} new shuffle tasks created</li>
        <li>→ {result.already_tagged_count} skipped — already have an open reslot-candidate task</li>
        <li className="flex items-center gap-1.5">
          <span>
            → {result.stale_skipped_count} skipped — source data went stale AFTER classification
          </span>
          {staleTooltip && (
            <AiRationaleHint rationale={staleTooltip}>
              <span className="inline-flex cursor-help items-center gap-1 text-amber-600 dark:text-amber-400">
                <AlertTriangle className="size-3.5" />
                <Info className="size-3.5" />
              </span>
            </AiRationaleHint>
          )}
        </li>
        <li>→ {result.well_placed_count} well-slotted already, no action needed</li>
      </ul>

      {result.tasks.length > 0 && (
        <ul className="mt-3 space-y-1.5">
          {result.tasks.map((task) => (
            <li key={task.task_guid} className="flex flex-wrap items-center gap-2 text-xs">
              <span className="font-medium text-foreground">{task.sku}</span>
              <span className="text-muted-foreground">
                {task.from_location} → {task.to_location}
              </span>
              <span className="text-muted-foreground">{task.priority}</span>
              <AiRationaleHint rationale={task.reason}>
                <span className="inline-flex cursor-help items-center gap-1 text-violet-600 dark:text-violet-400">
                  <Sparkles className="size-3" />
                  view rationale
                </span>
              </AiRationaleHint>
            </li>
          ))}
        </ul>
      )}

      {result.errors.length > 0 && (
        <p className="mt-2 text-xs text-amber-600 dark:text-amber-400">
          {result.errors.length} write error{result.errors.length === 1 ? "" : "s"} —{" "}
          {result.errors[0]}
        </p>
      )}
    </div>
  )
}

export function ReslotTasksTab({
  hasAnalyzedProducts,
}: {
  hasAnalyzedProducts: boolean | null
}) {
  const [tasks, setTasks] = useState<ShuffleTaskBoardItem[]>([])
  const [counts, setCounts] = useState<ShuffleStatusCounts>(EMPTY_COUNTS)
  const [loading, setLoading] = useState(true)

  const [statusFilter, setStatusFilter] = useState("")
  const [priorityFilter, setPriorityFilter] = useState("")

  const [running, setRunning] = useState(false)
  const [result, setResult] = useState<WarehouseOptimizationCycleResponse | null>(null)
  const [dismissed, setDismissed] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)
  const [createdSkus, setCreatedSkus] = useState<Set<string>>(new Set())

  const thinking = useMinDuration(running, AGENT_MIN_DURATION_MS)
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  const fetchTasks = useCallback(async (currentStatus: string) => {
    setLoading(true)
    try {
      const board = await shuffleTaskService.getBoard({
        status: currentStatus || undefined,
        limit: 100,
      })
      setTasks(board.items)
      setCounts(board.counts)
    } catch (err) {
      console.error(err)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    if (debounceRef.current) clearTimeout(debounceRef.current)
    debounceRef.current = setTimeout(() => {
      fetchTasks(statusFilter)
    }, 300)
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current)
    }
  }, [statusFilter, fetchTasks])

  const handleRun = async () => {
    setRunning(true)
    setActionError(null)
    try {
      const cycle = await agentsService.runWarehouseOptimization()
      setResult(cycle)
      setDismissed(false)
      setCreatedSkus(new Set(cycle.tasks.map((t) => t.sku)))
      await fetchTasks(statusFilter)
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Optimization failed")
    } finally {
      setRunning(false)
    }
  }

  const handleComplete = async (task: ShuffleTaskBoardItem) => {
    setActionError(null)
    try {
      // Not a status PATCH: only this endpoint clears the SKU's
      // reslot-candidate tag in DataHub.
      await shuffleTaskService.complete(task.guid)
      await fetchTasks(statusFilter)
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not complete task")
    }
  }

  // The board endpoint has no priority param, so this one narrows the fetched
  // page only — same client-side treatment PutawayTab gives its status chips.
  const visibleTasks = useMemo(
    () => (priorityFilter ? tasks.filter((t) => t.priority === priorityFilter) : tasks),
    [tasks, priorityFilter],
  )

  const hasFilters = Boolean(statusFilter) || Boolean(priorityFilter)
  const showEmptyState = !loading && tasks.length === 0 && !hasFilters
  const showNoResults = !loading && visibleTasks.length === 0 && !showEmptyState

  const runButton = (
    <Button size="xs" onClick={handleRun} disabled={running}>
      <Sparkles className="size-3.5" />
      {running ? "Running Optimization..." : "Run Optimization"}
    </Button>
  )

  return (
    <div className="flex flex-1 flex-col overflow-auto">
      <div className="flex items-center justify-between gap-3 px-6 pt-4">
        <h2 className="text-sm font-semibold text-foreground">Reslot Tasks</h2>
        {runButton}
      </div>

      {thinking && (
        <div className="mx-6 mt-4">
          <AgentActivityIndicator
            agentName="Warehouse Optimization Agent"
            action="Checking tag freshness, then scoring mis-slotted stock…"
          />
        </div>
      )}

      {actionError && (
        <p className="mx-6 mt-4 rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive">
          {actionError}
        </p>
      )}

      {!thinking && !dismissed && result && (
        <CycleSummary result={result} onDismiss={() => setDismissed(true)} />
      )}

      {!showEmptyState && (
        <div className="flex flex-wrap items-center gap-3 px-6 py-4">
          <Select
            value={statusFilter || ALL_STATUSES}
            onValueChange={(value) => setStatusFilter(value === ALL_STATUSES ? "" : value)}
          >
            <SelectTrigger className="w-44">
              <SelectValue placeholder="Status" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL_STATUSES}>All statuses ({counts.total})</SelectItem>
              <SelectItem value="pending">pending</SelectItem>
              <SelectItem value="in-progress">in-progress</SelectItem>
              <SelectItem value="completed">completed ({counts.completed})</SelectItem>
              <SelectItem value="cancelled">cancelled ({counts.cancelled})</SelectItem>
            </SelectContent>
          </Select>

          <Select
            value={priorityFilter || ALL_PRIORITIES}
            onValueChange={(value) => setPriorityFilter(value === ALL_PRIORITIES ? "" : value)}
          >
            <SelectTrigger className="w-40">
              <SelectValue placeholder="Priority" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL_PRIORITIES}>All priorities</SelectItem>
              <SelectItem value="critical">critical</SelectItem>
              <SelectItem value="high">high</SelectItem>
              <SelectItem value="medium">medium</SelectItem>
              <SelectItem value="low">low</SelectItem>
            </SelectContent>
          </Select>
        </div>
      )}

      {loading ? (
        <LoadingState />
      ) : showEmptyState ? (
        <div className="flex flex-1 items-center justify-center p-6">
          <div className="flex max-w-sm flex-col items-center gap-2 text-center">
            <span className="text-2xl" aria-hidden>
              🔀
            </span>
            {hasAnalyzedProducts === false ? (
              <>
                <p className="text-sm font-medium text-foreground">Nothing to optimize yet</p>
                <p className="text-sm text-muted-foreground">
                  No SKU has been demand-classified. Run Demand Report first.
                </p>
              </>
            ) : (
              <>
                <p className="text-sm font-medium text-foreground">No reslot tasks yet</p>
                <p className="text-sm text-muted-foreground">
                  Run Warehouse Optimization to find demand-tagged stock in the wrong zone.
                </p>
                <div className="mt-2">{runButton}</div>
              </>
            )}
          </div>
        </div>
      ) : showNoResults ? (
        <p className="px-6 py-8 text-center text-sm text-muted-foreground">
          No tasks match these filters.
        </p>
      ) : (
        <table className="w-full text-left text-sm">
          <thead className="sticky top-0 bg-background">
            <tr className="border-b border-border text-xs font-medium tracking-wide text-muted-foreground uppercase">
              <th className="px-6 py-2.5">SKU</th>
              <th className="px-6 py-2.5">From → To</th>
              <th className="px-6 py-2.5 text-right">Qty</th>
              <th className="px-6 py-2.5">Priority</th>
              <th className="px-6 py-2.5">Status</th>
              <th className="px-6 py-2.5 text-right" />
            </tr>
          </thead>
          <tbody>
            {visibleTasks.map((task) => {
              const badge = STATUS_BADGE[task.status] ?? {
                label: task.status,
                variant: "outline" as const,
              }
              return (
                <tr key={task.guid} className="border-b border-border/60 hover:bg-accent/40">
                  <td className="px-6 py-2.5">
                    <span className="flex items-center gap-1.5 font-medium text-foreground">
                      {task.product_sku}
                      {createdSkus.has(task.product_sku) && (
                        <Sparkles
                          className="size-3 shrink-0 text-violet-500"
                          aria-label="Created in the most recent cycle"
                        />
                      )}
                      {task.reason && (
                        <AiRationaleHint rationale={task.reason}>
                          <Info className="size-3.5 cursor-help text-muted-foreground" />
                        </AiRationaleHint>
                      )}
                    </span>
                    <p className="text-xs text-muted-foreground">{task.product_name}</p>
                  </td>
                  <td className="px-6 py-2.5">
                    <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
                      {task.from_location_code}
                      <ArrowRight className="size-3" />
                      {task.to_location_code}
                    </span>
                  </td>
                  <td className="px-6 py-2.5 text-right tabular-nums">{task.quantity}</td>
                  <td className="px-6 py-2.5 text-xs text-muted-foreground">{task.priority}</td>
                  <td className="px-6 py-2.5">
                    <Badge variant={badge.variant}>{badge.label}</Badge>
                  </td>
                  <td className="px-6 py-2.5 text-right">
                    {/* The complete endpoint 409s on anything but a pending
                        task, so there's nothing to offer on the other statuses. */}
                    {task.status === "pending" && (
                      <DropdownMenu>
                        <DropdownMenuTrigger asChild>
                          <Button size="icon-xs" variant="ghost" aria-label="Task actions">
                            <MoreHorizontal className="size-3.5" />
                          </Button>
                        </DropdownMenuTrigger>
                        <DropdownMenuContent align="end">
                          <DropdownMenuItem onClick={() => handleComplete(task)}>
                            Mark Complete
                          </DropdownMenuItem>
                        </DropdownMenuContent>
                      </DropdownMenu>
                    )}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      )}
    </div>
  )
}
