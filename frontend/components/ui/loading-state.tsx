import { Loader2 } from "lucide-react"

/**
 * The one "waiting on the API" visual for a listing page — sits where the
 * empty state or table would go, so a slow request never reads as a blank
 * page. Pair with a `loading` boolean the same way every list tab already
 * gates its empty/no-results states.
 */
export function LoadingState({ label = "Loading data..." }: { label?: string }) {
  return (
    <div className="flex flex-1 items-center justify-center p-6">
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <Loader2 className="size-4 animate-spin" />
        {label}
      </div>
    </div>
  )
}
