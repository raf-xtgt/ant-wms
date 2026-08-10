"use client"

import { useState, type ComponentType } from "react"
import {
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  MapPin,
  PackageCheck,
  Shuffle,
  Sparkles,
  TrendingDown,
  TrendingUp,
  Truck,
  Upload,
} from "lucide-react"
import { cn } from "@/lib/utils"
import type { AuditTrailEvent } from "@/lib/api/model"
import { formatRelative } from "@/components/market-trends/format"

interface JourneyDiagramProps {
  events: AuditTrailEvent[]
}

const STAGE_ICON: Record<AuditTrailEvent["stage"], ComponentType<{ className?: string }>> = {
  onboarded: Upload,
  received: PackageCheck,
  putaway: MapPin,
  shipped: Truck,
  classified: TrendingUp,
  reslot: Shuffle,
}

const STAGE_TITLE: Record<AuditTrailEvent["stage"], string> = {
  onboarded: "Onboarded",
  received: "Received",
  putaway: "Putaway",
  shipped: "Shipped",
  classified: "Classified",
  reslot: "Reslot",
}

/** Plural card titles for a rolled-up group — falls back to the stage title. */
const GROUP_TITLE: Record<string, string> = {
  reslot_flagged: "Flagged for reslot",
  reslot_resolved: "Reslot resolved",
}

/** Reslot's second half (task completion) reuses the stage but needs its own icon. */
function iconFor(event: AuditTrailEvent) {
  if (event.group === "reslot_resolved") return CheckCircle2
  if (event.stage === "classified" && event.label.includes("declining")) return TrendingDown
  return STAGE_ICON[event.stage]
}

function AgentBadge({ agent }: { agent: string }) {
  return (
    <span className="flex items-center gap-1 self-center rounded-full bg-violet-500/10 px-2 py-0.5 text-[11px] font-medium text-violet-700 dark:text-violet-300">
      <Sparkles className="size-3 shrink-0" />
      {agent}
    </span>
  )
}

function CardShell({
  reached,
  children,
}: {
  reached: boolean
  children: React.ReactNode
}) {
  return (
    <div
      className={cn(
        "flex flex-col gap-1.5 rounded-lg border p-3",
        reached ? "border-border bg-card" : "border-dashed border-border/70 bg-muted/30 opacity-60",
      )}
    >
      {children}
    </div>
  )
}

function CardHeader({
  event,
  count,
}: {
  event: AuditTrailEvent
  count?: number
}) {
  const Icon = iconFor(event)
  const reached = event.timestamp !== null
  return (
    <div className="flex items-center gap-2">
      <span
        className={cn(
          "flex size-7 shrink-0 items-center justify-center rounded-full",
          reached ? "bg-primary/10 text-primary" : "bg-muted text-muted-foreground",
        )}
      >
        <Icon className="size-4" />
      </span>
      <span className="text-[10px] font-medium tracking-wide text-muted-foreground uppercase">
        {STAGE_TITLE[event.stage]}
        {count ? ` ×${count}` : ""}
      </span>
    </div>
  )
}

/** Stages whose detail is an AI agent's rationale — long enough to need expanding. */
const EXPANDABLE_STAGES: AuditTrailEvent["stage"][] = ["classified", "reslot"]

function SingleCard({ event }: { event: AuditTrailEvent }) {
  const [expanded, setExpanded] = useState(false)
  const reached = event.timestamp !== null
  const expandable = EXPANDABLE_STAGES.includes(event.stage) && Boolean(event.detail)

  return (
    <div className="flex w-52 shrink-0 flex-col gap-2">
      {event.agent && <AgentBadge agent={event.agent} />}
      <CardShell reached={reached}>
        {expandable ? (
          <button
            type="button"
            onClick={() => setExpanded((v) => !v)}
            className="flex items-start justify-between gap-2 text-left"
          >
            <div className="flex flex-col gap-1.5">
              <CardHeader event={event} />
              <p className="text-sm leading-snug font-medium text-foreground">{event.label}</p>
              <p
                className={cn(
                  "text-xs text-muted-foreground",
                  !expanded && "line-clamp-2",
                )}
              >
                {event.detail}
              </p>
              {!expanded && (
                <p className="text-[11px] text-muted-foreground">
                  {reached ? formatRelative(event.timestamp) : "Not reached yet"}
                </p>
              )}
            </div>
            <ChevronDown
              className={cn(
                "mt-1 size-3.5 shrink-0 text-muted-foreground transition-transform",
                expanded && "rotate-180",
              )}
            />
          </button>
        ) : (
          <>
            <CardHeader event={event} />
            <p className="text-sm leading-snug font-medium text-foreground">{event.label}</p>
            {event.detail && (
              <p className="line-clamp-2 text-xs text-muted-foreground">{event.detail}</p>
            )}
            <p className="text-[11px] text-muted-foreground">
              {reached ? formatRelative(event.timestamp) : "Not reached yet"}
            </p>
          </>
        )}

        {expandable && expanded && (
          <p className="border-t border-border pt-2 text-[11px] text-muted-foreground">
            {reached ? formatRelative(event.timestamp) : "Not reached yet"}
          </p>
        )}
      </CardShell>
    </div>
  )
}

/** A rolled-up group of 2+ events sharing a `group` key — one card, expandable in place. */
function GroupCard({ events }: { events: AuditTrailEvent[] }) {
  const [expanded, setExpanded] = useState(false)
  const first = events[0]
  const latestTimestamp = events.reduce<string | null>((latest, e) => {
    if (!e.timestamp) return latest
    if (!latest || e.timestamp > latest) return e.timestamp
    return latest
  }, null)
  const agent = events.find((e) => e.agent)?.agent ?? null
  const title = GROUP_TITLE[first.group] ?? STAGE_TITLE[first.stage]

  return (
    <div className="flex w-52 shrink-0 flex-col gap-2">
      {agent && <AgentBadge agent={agent} />}
      <CardShell reached>
        <button
          type="button"
          onClick={() => setExpanded((v) => !v)}
          className="flex items-start justify-between gap-2 text-left"
        >
          <div className="flex flex-col gap-1.5">
            <CardHeader event={first} count={events.length} />
            <p className="text-sm leading-snug font-medium text-foreground">
              {title} ×{events.length}
            </p>
            <p className="text-[11px] text-muted-foreground">
              Latest: {formatRelative(latestTimestamp)}
            </p>
          </div>
          <ChevronDown
            className={cn(
              "mt-1 size-3.5 shrink-0 text-muted-foreground transition-transform",
              expanded && "rotate-180",
            )}
          />
        </button>

        {expanded && (
          <ul className="mt-1 space-y-2 border-t border-border pt-2">
            {events.map((event, i) => (
              <li key={i} className="text-xs">
                <p className="font-medium text-foreground">{event.label}</p>
                {event.detail && <p className="text-muted-foreground">{event.detail}</p>}
                <p className="text-muted-foreground">{formatRelative(event.timestamp)}</p>
              </li>
            ))}
          </ul>
        )}
      </CardShell>
    </div>
  )
}

/**
 * Groups events by `group` (not just `stage`) so repeats collapse into one
 * card — a SKU shipped four times becomes one "Shipped ×4" card instead of
 * four, which is both tidier and stops the row from scrolling the AI-agent
 * cards (Classified, Reslot) out of view. First-occurrence order is preserved
 * per group, so interleaved reslot flag/resolve cycles still cluster as two
 * cards ("Flagged ×N" then "Resolved ×N") in their natural reading order.
 */
function groupEvents(events: AuditTrailEvent[]): AuditTrailEvent[][] {
  const order: string[] = []
  const buckets = new Map<string, AuditTrailEvent[]>()
  for (const event of events) {
    if (!buckets.has(event.group)) {
      buckets.set(event.group, [])
      order.push(event.group)
    }
    buckets.get(event.group)!.push(event)
  }
  return order.map((key) => buckets.get(key)!)
}

export function JourneyDiagram({ events }: JourneyDiagramProps) {
  const groups = groupEvents(events)

  return (
    <div className="flex items-start gap-1 overflow-x-auto pb-2">
      {groups.map((group, i) => (
        <div key={i} className="flex items-center gap-1">
          {i > 0 && <ArrowRight className="mt-8 size-4 shrink-0 text-muted-foreground/50" />}
          {group.length === 1 ? (
            <SingleCard event={group[0]} />
          ) : (
            <GroupCard events={group} />
          )}
        </div>
      ))}
    </div>
  )
}

export function JourneyLegend() {
  const items: { icon: ComponentType<{ className?: string }>; label: string }[] = [
    { icon: Upload, label: "Onboarded — first appearance in inventory" },
    { icon: PackageCheck, label: "Received — goods received via a GRN" },
    { icon: MapPin, label: "Putaway — stored at a floor location" },
    { icon: Truck, label: "Shipped — picked and shipped in an order" },
    { icon: TrendingUp, label: "Classified — demand trend assigned" },
    { icon: Shuffle, label: "Reslot — flagged as mis-slotted" },
    { icon: CheckCircle2, label: "Reslot resolved — relocation completed" },
  ]

  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-2 rounded-md border border-border bg-muted/20 px-4 py-3 text-xs text-muted-foreground">
      {items.map(({ icon: Icon, label }) => (
        <span key={label} className="flex items-center gap-1.5">
          <Icon className="size-3.5 shrink-0" />
          {label}
        </span>
      ))}
      <span className="flex items-center gap-1.5">
        <Sparkles className="size-3.5 shrink-0 text-violet-600 dark:text-violet-400" />
        Action taken by an AI agent
      </span>
      <span className="flex items-center gap-1.5">
        <span className="size-3.5 shrink-0 rounded border border-dashed border-muted-foreground/60" />
        Not reached yet
      </span>
    </div>
  )
}
