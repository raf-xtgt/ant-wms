"use client"

import { useEffect, useState } from "react"
import { ExternalLink, Search } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { useAuth } from "@/components/providers/auth-provider"
import { productService } from "@/lib/api/service"
import type { ProductResponse } from "@/lib/api/model"
import { getSkuEntityUrl } from "@/lib/datahub"
import type { FocusSku } from "@/components/market-trends/MarketTrendsTabs"

interface AuditTrailBarProps {
  focusSku: FocusSku | null
  onFocusSku: (sku: FocusSku) => void
}

/**
 * Deep-links one SKU into DataHub's own entity page — its tags, every agent's
 * rationale documents, and the lineage between them, rendered by DataHub rather
 * than re-created here.
 *
 * Deliberately carries none of the agent visual language: nothing on this bar
 * was written by an agent, it's a navigation control.
 */
export function AuditTrailBar({ focusSku, onFocusSku }: AuditTrailBarProps) {
  const { user } = useAuth()
  const [tenantGuid, setTenantGuid] = useState<string | null>(null)

  const [searching, setSearching] = useState(false)
  const [search, setSearch] = useState("")
  const [results, setResults] = useState<ProductResponse[]>([])

  // Read in an effect, not inline: AppShell renders its children without
  // waiting on auth, so `user` is null on first paint, and localStorage doesn't
  // exist during SSR at all.
  useEffect(() => {
    setTenantGuid(
      user?.active_tenant_guid ??
        (typeof window === "undefined" ? null : localStorage.getItem("ant_wms_tenant_guid")),
    )
  }, [user])

  useEffect(() => {
    if (!searching || !search.trim()) {
      setResults([])
      return
    }
    // One debounced search feeding a plain list. components/ui/ has no command
    // or combobox primitive and it's copy-pasted shadcn, so this is the same
    // resolution NewOrderDrawer's product picker landed on.
    const timeout = setTimeout(() => {
      productService
        .list({ search: search.trim(), limit: 8 })
        .then(setResults)
        .catch((err) => console.error(err))
    }, 250)
    return () => clearTimeout(timeout)
  }, [search, searching])

  const canOpen = focusSku !== null && tenantGuid !== null

  const handleSelect = (product: ProductResponse) => {
    onFocusSku({ sku: product.sku, name: product.name, isTopSeller: false })
    setSearching(false)
    setSearch("")
    setResults([])
  }

  const handleOpen = () => {
    if (!focusSku || !tenantGuid) return
    window.open(getSkuEntityUrl(tenantGuid, focusSku.sku), "_blank")
  }

  return (
    <div className="relative shrink-0 border-b border-border bg-background px-6 py-2.5">
      <div className="flex flex-wrap items-center gap-3">
        <span className="text-sm font-medium text-foreground">Audit Trail:</span>

        {searching || !focusSku ? (
          <div className="relative w-72">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
            <Input
              autoFocus={searching}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search SKU or name..."
              className="h-8 pl-8 text-xs"
            />
          </div>
        ) : (
          <>
            <span className="text-sm text-foreground">
              <span className="font-medium">{focusSku.sku}</span>
              <span className="text-muted-foreground"> — {focusSku.name}</span>
              {focusSku.isTopSeller && (
                <span className="ml-1.5 text-xs text-muted-foreground">(top seller)</span>
              )}
            </span>
            <Button size="xs" variant="ghost" onClick={() => setSearching(true)}>
              <Search className="size-3.5" />
              change SKU
            </Button>
          </>
        )}

        <Button
          size="xs"
          variant="outline"
          className="ml-auto"
          disabled={!canOpen}
          onClick={handleOpen}
          title={
            focusSku === null
              ? "Pick a SKU to open its audit trail"
              : "Opens this SKU's entity page in DataHub"
          }
        >
          View Audit Trail in DataHub
          <ExternalLink className="size-3.5" />
        </Button>
      </div>

      {searching && results.length > 0 && (
        <ul className="absolute top-full left-6 z-20 mt-1 w-72 overflow-hidden rounded-md border border-border bg-popover shadow-md">
          {results.map((product) => (
            <li key={product.guid}>
              <button
                type="button"
                onClick={() => handleSelect(product)}
                className="w-full px-3 py-1.5 text-left text-xs transition-colors hover:bg-accent"
              >
                <span className="font-medium text-foreground">{product.sku}</span>
                <span className="text-muted-foreground"> — {product.name}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
