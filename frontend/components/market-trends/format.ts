/**
 * Parses a backend timestamp as UTC.
 *
 * The API serialises naive `TIMESTAMP` columns with no zone suffix — the values
 * are written as `datetime.now(timezone.utc).replace(tzinfo=None)`, so they ARE
 * UTC, they just don't say so. `new Date("2026-08-06T10:00:00")` would read that
 * as local time and skew every "N hours ago" by the viewer's offset, so pin the
 * zone on before parsing.
 */
export function parseUtc(value: string): Date {
  const hasZone = /(Z|[+-]\d{2}:?\d{2})$/.test(value)
  return new Date(hasZone ? value : `${value}Z`)
}

/**
 * The table name out of a dataset URN.
 *
 * `trust_gate.datasets_checked` comes back as full URNs like
 * `urn:li:dataset:(urn:li:dataPlatform:postgres,app_nwms_order,PROD)`. Dropped
 * into a sentence verbatim they're 60 unreadable characters; the middle segment
 * is the table a human recognises. Falls back to the whole string if the shape
 * ever changes, so an unexpected URN degrades to ugly rather than empty.
 */
export function datasetNameFromUrn(urn: string): string {
  return urn.split(",")[1]?.trim() || urn
}

/** "2 hours ago" / "3 days ago", with "never" reserved for a null timestamp. */
export function formatRelative(value: string | null): string {
  if (!value) return "never"

  const parsed = parseUtc(value)
  if (Number.isNaN(parsed.getTime())) return "—"

  return formatRelativeMs(parsed.getTime()) ?? "—"
}

/** The same relative phrasing for an epoch-millis timestamp. */
export function formatRelativeMs(ms: number | null): string | null {
  if (ms === null || Number.isNaN(ms)) return null

  const seconds = Math.round((Date.now() - ms) / 1000)
  if (seconds < 60) return "just now"

  const units: [number, Intl.RelativeTimeFormatUnit][] = [
    [60, "minute"],
    [24, "hour"],
    [30, "day"],
    [12, "month"],
  ]

  let amount = seconds
  let unit: Intl.RelativeTimeFormatUnit = "second"
  for (const [step, nextUnit] of units) {
    if (Math.abs(amount) < step) break
    amount = Math.round(amount / step)
    unit = nextUnit
  }

  return new Intl.RelativeTimeFormat("en", { numeric: "auto" }).format(-amount, unit)
}
