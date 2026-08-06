"use client"

import type React from "react"
import { Sparkles } from "lucide-react"
import { cn } from "@/lib/utils"

interface AiFilledFieldProps {
  /** True while the value is still the agent's. A human edit must flip this off. */
  active: boolean
  children: React.ReactNode
  className?: string
}

/**
 * Marks a form control whose value an agent filled in.
 *
 * Inactive is a true no-op — no wrapper element, no classes — so this composes
 * into a grid or table cell without disturbing the layout when there is nothing
 * to say.
 */
export function AiFilledField({ active, children, className }: AiFilledFieldProps) {
  if (!active) return <>{children}</>

  return (
    <div className={cn("relative rounded-sm border-l-2 border-l-violet-500 pl-1.5", className)}>
      {children}
      <Sparkles className="pointer-events-none absolute -top-1.5 -right-1.5 size-3 text-violet-500" />
    </div>
  )
}
