"use client"

import { useCallback, useEffect, useRef, useState } from "react"
import { PackageSearch, Plus, Upload } from "lucide-react"
import { productService } from "@/lib/api/service"
import type { ProductResponse } from "@/lib/api/model"
import { Button } from "@/components/ui/button"
import { LoadingState } from "@/components/ui/loading-state"
import { ProductToolbar } from "@/components/goods-allocation/inventory/ProductToolbar"
import { ProductTable } from "@/components/goods-allocation/inventory/ProductTable"
import { ProductFormDrawer } from "@/components/goods-allocation/inventory/ProductFormDrawer"
import { InventoryUploadWizard } from "@/components/goods-allocation/inventory/InventoryUploadWizard"

export function InventoryTab() {
  const [products, setProducts] = useState<ProductResponse[]>([])
  const [categoryOptions, setCategoryOptions] = useState<string[]>([])
  const [loading, setLoading] = useState(true)
  const [search, setSearch] = useState("")
  const [category, setCategory] = useState("")
  const [editingProduct, setEditingProduct] = useState<ProductResponse | null>(null)
  const [isAddingNew, setIsAddingNew] = useState(false)
  const [uploadWizardOpen, setUploadWizardOpen] = useState(false)

  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  const fetchProducts = useCallback(async (currentSearch: string, currentCategory: string) => {
    setLoading(true)
    try {
      const result = await productService.list({
        search: currentSearch || undefined,
        category: currentCategory || undefined,
        skip: 0,
        limit: 100,
      })
      setProducts(result)
      // Only refresh the category dropdown from an unfiltered fetch, so it stays
      // stable (doesn't collapse to just the selected category) while filtering.
      if (!currentSearch && !currentCategory) {
        const unique = Array.from(
          new Set(result.map((p) => p.category).filter((c): c is string => Boolean(c)))
        ).sort()
        setCategoryOptions(unique)
      }
    } catch (err) {
      console.error(err)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    if (debounceRef.current) clearTimeout(debounceRef.current)
    debounceRef.current = setTimeout(() => {
      fetchProducts(search, category)
    }, 300)
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current)
    }
  }, [search, category, fetchProducts])

  const refresh = useCallback(
    () => fetchProducts(search, category),
    [fetchProducts, search, category]
  )

  const hasActiveFilters = search.trim().length > 0 || category.trim().length > 0
  const showEmptyState = !loading && products.length === 0 && !hasActiveFilters
  const showNoResults = !loading && products.length === 0 && hasActiveFilters

  return (
    <div className="flex flex-1 flex-col overflow-hidden">
      <ProductToolbar
        search={search}
        category={category}
        categories={categoryOptions}
        onSearchChange={setSearch}
        onCategoryChange={setCategory}
        onUploadClick={() => setUploadWizardOpen(true)}
        onAddClick={() => setIsAddingNew(true)}
      />

      <div className="flex flex-1 flex-col overflow-y-auto">
        {loading ? (
          <LoadingState />
        ) : showEmptyState ? (
          <div className="flex flex-1 items-center justify-center p-6">
            <div className="flex max-w-sm flex-col items-center gap-3 rounded-lg border border-dashed border-border p-8 text-center">
              <PackageSearch className="size-8 text-muted-foreground" />
              <div>
                <p className="text-sm font-medium text-foreground">No products yet</p>
                <p className="mt-1 text-sm text-muted-foreground">
                  Upload an inventory file, or add your first product manually.
                </p>
              </div>
              <div className="flex gap-2">
                <Button size="sm" onClick={() => setUploadWizardOpen(true)}>
                  <Upload className="size-4" />
                  Upload Inventory
                </Button>
                <Button size="sm" variant="outline" onClick={() => setIsAddingNew(true)}>
                  <Plus className="size-4" />
                  Add Item
                </Button>
              </div>
            </div>
          </div>
        ) : showNoResults ? (
          <div className="flex flex-1 items-center justify-center p-6">
            <p className="text-sm text-muted-foreground">No products match your filters.</p>
          </div>
        ) : (
          <ProductTable products={products} onEditProduct={setEditingProduct} />
        )}
      </div>

      {(editingProduct || isAddingNew) && (
        <ProductFormDrawer
          product={editingProduct}
          onClose={() => {
            setEditingProduct(null)
            setIsAddingNew(false)
          }}
          onSaved={() => {
            setEditingProduct(null)
            setIsAddingNew(false)
            refresh()
          }}
        />
      )}

      {uploadWizardOpen && (
        <InventoryUploadWizard
          onClose={() => setUploadWizardOpen(false)}
          onImported={() => {
            setUploadWizardOpen(false)
            refresh()
          }}
        />
      )}
    </div>
  )
}
