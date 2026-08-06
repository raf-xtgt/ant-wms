"use client"

import { useEffect, useRef, useState } from "react"
import { Sparkles } from "lucide-react"
import { cn } from "@/lib/utils"

interface AgentActivityIndicatorProps {
  /** Whose work this is, e.g. "Data Engineer Agent". Never hardcoded in here. */
  agentName: string
  /** What it is doing right now, in the present participle: "Reading your columns…". */
  action: string
  className?: string
}

/**
 * The one visual for "an agent is working". Purely presentational — it owns no
 * timer and no request, so callers stay in charge of when it is on screen.
 * Pair it with `useMinDuration` to keep it up long enough to read.
 */
export function AgentActivityIndicator({
  agentName,
  action,
  className,
}: AgentActivityIndicatorProps) {
  return (
    <div
      className={cn(
        "flex items-center gap-2.5 rounded-md border border-violet-500/20 bg-violet-500/10 px-3 py-2",
        className
      )}
    >
      <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-violet-500/20">
        <Sparkles className="size-3.5 animate-pulse text-violet-600 dark:text-violet-400" />
      </span>
      <div className="min-w-0">
        <p className="truncate text-sm font-medium text-violet-700 dark:text-violet-300">
          {agentName}
        </p>
        <p className="truncate text-xs text-violet-700/70 dark:text-violet-400/70">{action}</p>
      </div>
    </div>
  )
}

/**
 * Holds a loading flag true for at least `minDurationMs`.
 *
 * A cached or unusually fast agent response otherwise flashes the indicator for
 * a few frames, which reads as a glitch rather than as work being done. Going
 * false is what gets delayed; going true is always immediate.
 */
export function useMinDuration(isLoading: boolean, minDurationMs = 1200): boolean {
  const [held, setHeld] = useState(isLoading)
  const startedAtRef = useRef<number | null>(isLoading ? Date.now() : null)

  useEffect(() => {
    if (isLoading) {
      startedAtRef.current = Date.now()
      setHeld(true)
      return
    }

    const elapsed = startedAtRef.current === null ? minDurationMs : Date.now() - startedAtRef.current
    const remaining = minDurationMs - elapsed
    if (remaining <= 0) {
      setHeld(false)
      return
    }

    const timer = setTimeout(() => setHeld(false), remaining)
    return () => clearTimeout(timer)
  }, [isLoading, minDurationMs])

  return held
}
