"use client"

import { useCallback, useState } from "react"
import { cn } from "@/lib/utils"
import { InventoryTab } from "@/components/goods-allocation/inventory/InventoryTab"
import { PurchaseOrderTab } from "@/components/goods-allocation/purchase-order/PurchaseOrderTab"
import { GrnTab } from "@/components/goods-allocation/grn/GrnTab"
import { PutawayTab } from "@/components/goods-allocation/putaway/PutawayTab"

type GoodsAllocationTab = "inventory" | "purchase-order" | "grn" | "putaway"

// Workflow order: everything downstream of Inventory depends on products already
// existing, and a PO is the expectation a GRN optionally reconciles against — so
// it sits before GRN, never after.
const TABS: { id: GoodsAllocationTab; label: string }[] = [
  { id: "inventory", label: "Inventory" },
  { id: "purchase-order", label: "Purchase Order" },
  { id: "grn", label: "GRN" },
  { id: "putaway", label: "Putaway" },
]

export function GoodsAllocationTabs() {
  const [activeTab, setActiveTab] = useState<GoodsAllocationTab>("inventory")
  // The GRN tab's LINKED PO column hands a guid up here; the PO tab picks it up
  // and opens that PO's detail panel once it mounts.
  const [focusPoGuid, setFocusPoGuid] = useState<string | null>(null)

  const handleOpenPurchaseOrder = useCallback((poGuid: string) => {
    setFocusPoGuid(poGuid)
    setActiveTab("purchase-order")
  }, [])

  const handleFocusHandled = useCallback(() => setFocusPoGuid(null), [])

  return (
    <>
      <header className="flex h-14 shrink-0 items-center border-b border-border bg-background px-6">
        <h1 className="text-sm font-semibold text-foreground">Goods Allocation</h1>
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

      <div className="flex flex-1 flex-col overflow-hidden">
        {activeTab === "inventory" && <InventoryTab />}
        {activeTab === "purchase-order" && (
          <PurchaseOrderTab focusPoGuid={focusPoGuid} onFocusHandled={handleFocusHandled} />
        )}
        {activeTab === "grn" && <GrnTab onOpenPurchaseOrder={handleOpenPurchaseOrder} />}
        {activeTab === "putaway" && <PutawayTab />}
      </div>
    </>
  )
}
