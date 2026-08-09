"use client"

import { useEffect, useState } from "react"
import { Route, Search } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { LoadingState } from "@/components/ui/loading-state"
import { auditTrailService, productService } from "@/lib/api/service"
import type { AuditTrailResponse, ProductResponse } from "@/lib/api/model"
import { JourneyDiagram, JourneyLegend } from "@/components/audit-trail/JourneyDiagram"

interface FocusSku {
  sku: string
  name: string
  isTopSeller: boolean
}

export function AuditTrailView() {
  const [focusSku, setFocusSku] = useState<FocusSku | null>(null)
  const [searching, setSearching] = useState(false)
  const [search, setSearch] = useState("")
  const [results, setResults] = useState<ProductResponse[]>([])

  const [journey, setJourney] = useState<AuditTrailResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Defaults to the top seller so the page has something to show on first
  // load, same as the old bar did.
  useEffect(() => {
    productService
      .getTopSelling()
      .then((product) => setFocusSku({ sku: product.sku, name: product.name, isTopSeller: true }))
      .catch(() => {
        // A fresh tenant with nothing shipped yet — the empty state below covers it.
      })
  }, [])

  useEffect(() => {
    if (!searching || !search.trim()) {
      setResults([])
      return
    }
    const timeout = setTimeout(() => {
      productService
        .list({ search: search.trim(), limit: 8 })
        .then(setResults)
        .catch((err) => console.error(err))
    }, 250)
    return () => clearTimeout(timeout)
  }, [search, searching])

  useEffect(() => {
    if (!focusSku) return
    setLoading(true)
    setError(null)
    auditTrailService
      .get(focusSku.sku)
      .then(setJourney)
      .catch((err: unknown) => setError(err instanceof Error ? err.message : "Failed to load audit trail"))
      .finally(() => setLoading(false))
  }, [focusSku])

  const handleSelect = (product: ProductResponse) => {
    setFocusSku({ sku: product.sku, name: product.name, isTopSeller: false })
    setSearching(false)
    setSearch("")
    setResults([])
  }

  return (
    <div className="flex flex-1 flex-col overflow-auto p-6">
      <div className="relative mb-4 flex flex-wrap items-center gap-3">
        <span className="text-sm font-medium text-foreground">SKU:</span>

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

        {searching && results.length > 0 && (
          <ul className="absolute top-full left-0 z-20 mt-1 w-72 overflow-hidden rounded-md border border-border bg-popover shadow-md">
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

      {!focusSku ? (
        <div className="flex flex-1 items-center justify-center">
          <div className="flex max-w-sm flex-col items-center gap-2 text-center">
            <Route className="size-8 text-muted-foreground" aria-hidden />
            <p className="text-sm font-medium text-foreground">No SKU selected</p>
            <p className="text-sm text-muted-foreground">
              Search for a SKU above to see its end-to-end journey through the warehouse.
            </p>
          </div>
        </div>
      ) : loading ? (
        <LoadingState label="Loading journey..." />
      ) : error ? (
        <p className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive">
          {error}
        </p>
      ) : journey ? (
        <div className="flex flex-1 flex-col gap-4">
          <JourneyLegend />
          <JourneyDiagram events={journey.events} />
        </div>
      ) : null}
    </div>
  )
}
