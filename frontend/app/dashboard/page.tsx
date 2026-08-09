import { DashboardView } from "@/components/dashboard/DashboardView"

export default function DashboardPage() {
  return (
    <>
      <header className="flex h-14 shrink-0 items-center border-b border-border bg-background px-6">
        <h1 className="text-sm font-semibold text-foreground">Dashboard</h1>
      </header>
      <DashboardView />
    </>
  )
}
