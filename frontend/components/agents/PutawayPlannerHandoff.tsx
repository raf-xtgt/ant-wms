"use client"

import { useEffect, useRef, useState } from "react"
import { putawayTaskService } from "@/lib/api/service"
import type { SuggestPendingLocationsResponse } from "@/lib/api/model"
import {
  AgentActivityIndicator,
  useMinDuration,
} from "@/components/agents/AgentActivityIndicator"

interface PutawayPlannerHandoffProps {
  /**
   * Flip to true once the import has committed. The run fires once, on the first
   * true — it never re-fires, so a re-render or a StrictMode double-invoke can't
   * spend a second round of LLM calls.
   */
  active: boolean
}

/**
 * The Data Engineer Agent → Putaway Planner Agent handoff, as seen from an
 * upload wizard's success screen: plans locations for everything the import just
 * created, so nobody has to open the Assign Location modal task by task.
 *
 * A bonus step riding on an already-successful import, so a failure here is
 * logged and swallowed — it must never turn a successful import into an error,
 * and it never gates the wizard's `Done` button.
 */
export function PutawayPlannerHandoff({ active }: PutawayPlannerHandoffProps) {
  const [planning, setPlanning] = useState(false)
  const [result, setResult] = useState<SuggestPendingLocationsResponse | null>(null)
  const hasRunRef = useRef(false)
  // Tracks real mount state, not a single effect run's — a per-run `cancelled`
  // closure gets poisoned by React StrictMode's synthetic double-invoke cleanup
  // in dev, permanently stranding the indicator on "thinking" even though the
  // one real request in flight (guarded by hasRunRef) succeeded.
  const mountedRef = useRef(true)
  // Never let the indicator flash past too fast to read.
  const thinking = useMinDuration(planning)

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
    }
  }, [])

  useEffect(() => {
    if (!active || hasRunRef.current) return
    hasRunRef.current = true

    setPlanning(true)
    putawayTaskService
      .suggestPending()
      .then((res) => {
        if (res.failed.length > 0) {
          console.error("Putaway Planner could not plan every task", res.failed)
        }
        if (mountedRef.current) setResult(res)
      })
      .catch((err: unknown) => {
        console.error("Putaway Planner batch run failed", err)
      })
      .finally(() => {
        if (mountedRef.current) setPlanning(false)
      })
  }, [active])

  if (thinking) {
    return (
      <AgentActivityIndicator
        agentName="Putaway Planner Agent"
        action="Suggesting potential locations for pending goods…"
      />
    )
  }

  // Nothing was pending, or the call failed — either way there's nothing worth
  // saying on a success screen.
  if (!result || result.processed === 0) return null

  const suggested = result.suggested.length
  const failed = result.failed.length

  const summary =
    suggested === 0
      ? `${failed} task${failed === 1 ? "" : "s"} could not be planned`
      : `${suggested} location${suggested === 1 ? "" : "s"} suggested` +
        (failed > 0 ? `, ${failed} could not be planned` : "")

  return <p className="text-sm text-muted-foreground">{summary} — review on the Putaway tab.</p>
}
