import { Badge } from "@/components/ui/badge"
import { cn } from "@/lib/utils"

interface NeedsReviewBadgeProps {
  className?: string
}

/**
 * The only confidence signal an agent gets to show. There is no "high
 * confidence" badge on purpose: the absence of this one is what means trusted,
 * so a clean screen stays clean.
 */
export function NeedsReviewBadge({ className }: NeedsReviewBadgeProps) {
  return (
    <Badge
      variant="outline"
      className={cn("border-amber-500/30 text-amber-600 dark:text-amber-400", className)}
    >
      Needs review
    </Badge>
  )
}
