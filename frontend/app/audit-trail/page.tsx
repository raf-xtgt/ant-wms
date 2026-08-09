import { AuditTrailView } from "@/components/audit-trail/AuditTrailView"

export default function AuditTrailPage() {
  return (
    <>
      <header className="flex h-14 shrink-0 items-center border-b border-border bg-background px-6">
        <h1 className="text-sm font-semibold text-foreground">Audit Trail</h1>
      </header>
      <AuditTrailView />
    </>
  )
}
