"use client"

import type { ComponentType } from "react"
import {
  ArrowRight,
  CheckCircle2,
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

/** Reslot's second half (task completion) reuses the stage but needs its own icon. */
function iconFor(event: AuditTrailEvent) {
  if (event.stage === "reslot" && event.label === "Reslot resolved") return CheckCircle2
  if (event.stage === "classified" && event.label.includes("declining")) return TrendingDown
  return STAGE_ICON[event.stage]
}

function JourneyCard({ event }: { event: AuditTrailEvent }) {
  const Icon = iconFor(event)
  const reached = event.timestamp !== null

  return (
    <div className="flex w-52 shrink-0 flex-col gap-2">
      {event.agent && (
        <span className="flex items-center gap-1 self-center rounded-full bg-violet-500/10 px-2 py-0.5 text-[11px] font-medium text-violet-700 dark:text-violet-300">
          <Sparkles className="size-3 shrink-0" />
          {event.agent}
        </span>
      )}
      <div
        className={cn(
          "flex flex-col gap-1.5 rounded-lg border p-3",
          reached
            ? "border-border bg-card"
            : "border-dashed border-border/70 bg-muted/30 opacity-60",
        )}
      >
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
          </span>
        </div>
        <p className="text-sm leading-snug font-medium text-foreground">{event.label}</p>
        {event.detail && (
          <p className="line-clamp-2 text-xs text-muted-foreground">{event.detail}</p>
        )}
        <p className="text-[11px] text-muted-foreground">
          {reached ? formatRelative(event.timestamp) : "Not reached yet"}
        </p>
      </div>
    </div>
  )
}

export function JourneyDiagram({ events }: JourneyDiagramProps) {
  return (
    <div className="flex items-start gap-1 overflow-x-auto pb-2">
      {events.map((event, i) => (
        <div key={i} className="flex items-center gap-1">
          {i > 0 && (
            <ArrowRight className="mt-8 size-4 shrink-0 text-muted-foreground/50" />
          )}
          <JourneyCard event={event} />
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
