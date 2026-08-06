"use client"

import { useCallback, useEffect, useState } from "react"
import { cn } from "@/lib/utils"
import { productService } from "@/lib/api/service"
import { AuditTrailBar } from "@/components/market-trends/AuditTrailBar"
import { DemandReportTab } from "@/components/market-trends/DemandReportTab"
import { ReslotTasksTab } from "@/components/market-trends/ReslotTasksTab"

/** The SKU the audit-trail bar currently points at. */
export interface FocusSku {
  sku: string
  name: string
  /** True only for the auto-picked default, so the bar can label it as such. */
  isTopSeller: boolean
}

type MarketTrendsTab = "demand-report" | "reslot-tasks"

// Reading order, not workflow order: the demand classification is what the
// reslot pass reads, so it comes first.
const TABS: { id: MarketTrendsTab; label: string }[] = [
  { id: "demand-report", label: "Demand Report" },
  { id: "reslot-tasks", label: "Reslot Tasks" },
]

export function MarketTrendsTabs() {
  const [activeTab, setActiveTab] = useState<MarketTrendsTab>("demand-report")

  // Lifted so switching tabs doesn't lose the SKU you were looking at.
  const [focusSku, setFocusSku] = useState<FocusSku | null>(null)

  // Has any SKU ever been classified? Drives the Reslot tab's empty state,
  // which needs to distinguish "ran it, found nothing" from "nothing to run on
  // yet". Null until the first fetch resolves.
  const [hasAnalyzedProducts, setHasAnalyzedProducts] = useState<boolean | null>(null)

  const refreshAnalyzedFlag = useCallback(async () => {
    try {
      const products = await productService.list({ limit: 100 })
      setHasAnalyzedProducts(products.some((p) => p.last_analysis_date !== null))
    } catch (err) {
      console.error(err)
    }
  }, [])

  useEffect(() => {
    // Fired here rather than inside AuditTrailBar so it runs once for the page
    // rather than once per tab switch — the bar unmounts with nothing, the tabs
    // do not.
    productService
      .getTopSelling()
      .then((product) =>
        setFocusSku({ sku: product.sku, name: product.name, isTopSeller: true })
      )
      .catch(() => {
        // A 404 here is the expected shape of a fresh tenant with nothing
        // shipped, not a failure. The bar renders its own empty state.
      })

    refreshAnalyzedFlag()
  }, [refreshAnalyzedFlag])

  return (
    <>
      <header className="flex h-14 shrink-0 items-center border-b border-border bg-background px-6">
        <h1 className="text-sm font-semibold text-foreground">Market Trends</h1>
      </header>

      <div className="flex items-center gap-1 border-b border-border bg-background px-6 py-2">
        {TABS.map((tab) => (
          <button
            key={tab.id}
            type="button"
            onClick={() => setActiveTab(tab.id)}
            aria-current={activeTab === tab.id ? "page" : undefined}
            className={cn(
              "rounded-md px-3 py-1.5 text-sm font-medium transition-colors",
              activeTab === tab.id
                ? "bg-accent text-accent-foreground"
                : "text-muted-foreground hover:bg-accent/60 hover:text-foreground",
            )}
          >
            {tab.label}
          </button>
        ))}
      </div>

      <AuditTrailBar focusSku={focusSku} onFocusSku={setFocusSku} />

      <div className="flex flex-1 flex-col overflow-hidden">
        {activeTab === "demand-report" && <DemandReportTab onAnalyzed={refreshAnalyzedFlag} />}
        {activeTab === "reslot-tasks" && (
          <ReslotTasksTab hasAnalyzedProducts={hasAnalyzedProducts} />
        )}
      </div>
    </>
  )
}
