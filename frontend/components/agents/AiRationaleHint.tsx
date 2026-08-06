"use client"

import type React from "react"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"

interface AiRationaleHintProps {
  /** The agent's one-line reason for what it did. */
  rationale: string
  /** The hover target — typically a small icon. */
  children: React.ReactNode
}

/**
 * Puts an agent's reasoning one hover away from the thing it decided.
 * `TooltipProvider` already wraps the app in `app/layout.tsx`.
 */
export function AiRationaleHint({ rationale, children }: AiRationaleHintProps) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>{children}</TooltipTrigger>
      <TooltipContent className="max-w-xs">{rationale}</TooltipContent>
    </Tooltip>
  )
}
