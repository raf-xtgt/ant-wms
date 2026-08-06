"use client"

import { useEffect, useState } from "react"
import { Info, Plus } from "lucide-react"
import {
  grnItemService,
  productService,
  whLayoutNodeLocationService,
} from "@/lib/api/service"
import type {
  GrnItemListResponse,
  ProductResponse,
  WhLayoutNodeLocationResponse,
} from "@/lib/api/model"
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

interface GrnItemFormDrawerProps {
  grnGuid: string
  warehouseGuid: string | null
  /**
   * False on a PO-linked GRN: the picker still selects an existing product, but
   * the "create new product" shortcut is withheld, because the deterministic
   * match — not a human guess made line-by-line while typing — is what judges
   * whether a SKU belongs on this receipt (§4.4).
   */
  allowProductCreate?: boolean
  /** Present when editing — the product picker locks and only the other fields move. */
  item: GrnItemListResponse | null
  onClose: () => void
  onSaved: () => void
}

const NO_LOCATION_VALUE = "__none__"

export function GrnItemFormDrawer({
  grnGuid,
  warehouseGuid,
  allowProductCreate = true,
  item,
  onClose,
  onSaved,
}: GrnItemFormDrawerProps) {
  const isEditing = item !== null

  // -- Product picker -------------------------------------------------------
  const [productSearch, setProductSearch] = useState("")
  const [products, setProducts] = useState<ProductResponse[]>([])
  const [searchingProducts, setSearchingProducts] = useState(false)
  const [productGuid, setProductGuid] = useState(item?.product_guid ?? "")
  const [creatingProduct, setCreatingProduct] = useState(false)
  const [newSku, setNewSku] = useState("")
  const [newName, setNewName] = useState("")

  // -- Line fields ----------------------------------------------------------
  const [batchNumber, setBatchNumber] = useState(item?.batch_number ?? "")
  const [expirationDate, setExpirationDate] = useState(item?.expiration_date?.slice(0, 10) ?? "")
  const [quantity, setQuantity] = useState(item ? String(item.quantity_received) : "")

  // -- Location picker ------------------------------------------------------
  const [locationSearch, setLocationSearch] = useState("")
  const [locations, setLocations] = useState<WhLayoutNodeLocationResponse[]>([])
  const [loadingLocations, setLoadingLocations] = useState(false)
  const [locationGuid, setLocationGuid] = useState(item?.target_location_guid ?? "")

  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Debounced product search — skipped entirely while editing, where the
  // product is locked and the list would just be dead weight.
  useEffect(() => {
    if (isEditing) return
    setSearchingProducts(true)
    const timeout = setTimeout(() => {
      productService
        .list({ search: productSearch || undefined, limit: 25 })
        .then(setProducts)
        .catch((err) => console.error(err))
        .finally(() => setSearchingProducts(false))
    }, 250)
    return () => clearTimeout(timeout)
  }, [productSearch, isEditing])

  useEffect(() => {
    if (!warehouseGuid) {
      setLocations([])
      return
    }
    setLoadingLocations(true)
    const timeout = setTimeout(() => {
      whLayoutNodeLocationService
        .list({
          warehouse_guid: warehouseGuid,
          search: locationSearch || undefined,
          status: "active",
          limit: 100,
        })
        .then(setLocations)
        .catch((err) => console.error(err))
        .finally(() => setLoadingLocations(false))
    }, 250)
    return () => clearTimeout(timeout)
  }, [warehouseGuid, locationSearch])

  const trimmedSearch = productSearch.trim()
  const showNoMatch =
    !isEditing && !creatingProduct && trimmedSearch.length > 0 && !searchingProducts && products.length === 0

  const startCreatingProduct = () => {
    setCreatingProduct(true)
    setNewSku(trimmedSearch)
    setNewName("")
    setProductGuid("")
  }

  const handleSubmit = async () => {
    const parsedQuantity = Number(quantity)
    if (!Number.isInteger(parsedQuantity) || parsedQuantity <= 0) {
      setError("Quantity received must be a whole number greater than zero")
      return
    }

    setSaving(true)
    setError(null)
    try {
      if (isEditing) {
        await grnItemService.update(item.guid, {
          quantity_received: parsedQuantity,
          batch_number: batchNumber.trim() || null,
          expiration_date: expirationDate || null,
          target_location_guid: locationGuid || null,
        })
        onSaved()
        return
      }

      // A brand-new SKU has to exist before the line item can reference it.
      let resolvedProductGuid = productGuid
      if (creatingProduct) {
        if (!newSku.trim() || !newName.trim()) {
          setError("New products need both a SKU and a name")
          setSaving(false)
          return
        }
        const created = await productService.create({
          sku: newSku.trim(),
          name: newName.trim(),
        })
        resolvedProductGuid = created.guid
      }

      if (!resolvedProductGuid) {
        setError("Please select or create a product")
        setSaving(false)
        return
      }

      await grnItemService.create({
        grn_guid: grnGuid,
        product_guid: resolvedProductGuid,
        quantity_received: parsedQuantity,
        batch_number: batchNumber.trim() || null,
        expiration_date: expirationDate || null,
        target_location_guid: locationGuid || null,
      })
      onSaved()
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to save line item")
      setSaving(false)
    }
  }

  return (
    <Dialog open onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="flex max-h-[85vh] max-w-md flex-col">
        <DialogHeader>
          <DialogTitle>{isEditing ? "Edit GRN Item" : "Add GRN Item"}</DialogTitle>
        </DialogHeader>

        <div className="flex-1 space-y-4 overflow-y-auto">
          <div className="space-y-1.5">
            <Label htmlFor="grn-item-product">Product *</Label>
            {isEditing ? (
              <div className="rounded-md border border-border bg-muted/40 px-3 py-2 text-sm">
                <p className="font-medium text-foreground">{item.product_sku}</p>
                <p className="text-xs text-muted-foreground">{item.product_name}</p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Product can&apos;t be changed — delete this line and re-add it instead.
                </p>
              </div>
            ) : (
              <>
                <Input
                  id="grn-item-product"
                  value={productSearch}
                  onChange={(e) => {
                    setProductSearch(e.target.value)
                    setCreatingProduct(false)
                  }}
                  placeholder="Search SKU or name..."
                />
                {!creatingProduct && (
                  <Select value={productGuid} onValueChange={setProductGuid}>
                    <SelectTrigger className="w-full">
                      <SelectValue
                        placeholder={searchingProducts ? "Searching..." : "Select a product"}
                      />
                    </SelectTrigger>
                    <SelectContent>
                      {products.map((product) => (
                        <SelectItem key={product.guid} value={product.guid}>
                          {product.sku} — {product.name}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                )}

                {showNoMatch && (
                  <div className="space-y-2 rounded-md border border-dashed border-border p-3">
                    <p className="text-sm text-muted-foreground">
                      No match for &quot;{trimmedSearch}&quot;
                    </p>
                    {allowProductCreate ? (
                      <Button size="xs" variant="outline" onClick={startCreatingProduct}>
                        <Plus className="size-3" />
                        Create new product &quot;{trimmedSearch}&quot;
                      </Button>
                    ) : (
                      <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
                        <Info className="mt-0.5 size-3.5 shrink-0" />
                        <span>
                          This GRN is linked to a purchase order, so a new product can&apos;t be
                          created from here — whether a SKU belongs on this receipt is decided by
                          matching against the PO when the GRN is finalized.
                        </span>
                      </p>
                    )}
                  </div>
                )}
              </>
            )}
          </div>

          {creatingProduct && !isEditing && (
            <div className="space-y-3 rounded-md border border-border p-3">
              <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
                New product (minimal)
              </p>
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1.5">
                  <Label htmlFor="new-product-sku">SKU *</Label>
                  <Input
                    id="new-product-sku"
                    value={newSku}
                    onChange={(e) => setNewSku(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="new-product-name">Name *</Label>
                  <Input
                    id="new-product-name"
                    value={newName}
                    onChange={(e) => setNewName(e.target.value)}
                  />
                </div>
              </div>
              <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
                <Info className="mt-0.5 size-3.5 shrink-0" />
                <span>
                  Full details (category, cost, reorder point) can be filled in later on the
                  Inventory tab.
                </span>
              </p>
              <Button size="xs" variant="ghost" onClick={() => setCreatingProduct(false)}>
                Cancel new product
              </Button>
            </div>
          )}

          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="grn-item-batch">Batch Number</Label>
              <Input
                id="grn-item-batch"
                value={batchNumber}
                onChange={(e) => setBatchNumber(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="grn-item-expiry">Expiration Date</Label>
              <Input
                id="grn-item-expiry"
                type="date"
                value={expirationDate}
                onChange={(e) => setExpirationDate(e.target.value)}
              />
            </div>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="grn-item-qty">Quantity Received *</Label>
            <Input
              id="grn-item-qty"
              type="number"
              min={1}
              value={quantity}
              onChange={(e) => setQuantity(e.target.value)}
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="grn-item-location">Target Location (optional)</Label>
            <Input
              id="grn-item-location"
              value={locationSearch}
              onChange={(e) => setLocationSearch(e.target.value)}
              placeholder="Search by location code..."
              disabled={!warehouseGuid}
            />
            <Select
              value={locationGuid || NO_LOCATION_VALUE}
              onValueChange={(value) => setLocationGuid(value === NO_LOCATION_VALUE ? "" : value)}
              disabled={!warehouseGuid}
            >
              <SelectTrigger className="w-full">
                <SelectValue placeholder={loadingLocations ? "Loading..." : "No target location"} />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={NO_LOCATION_VALUE}>No target location</SelectItem>
                {locations.map((location) => (
                  <SelectItem key={location.guid} value={location.guid}>
                    {location.display_label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
              <Info className="mt-0.5 size-3.5 shrink-0" />
              <span>
                If set, this item skips &quot;Unallocated&quot; and starts the Putaway tab as
                &quot;Pending Placement&quot; once the GRN is finalized.
              </span>
            </p>
          </div>

          {error && (
            <div className="rounded-md border border-destructive/20 bg-destructive/10 p-3 text-sm text-destructive">
              {error}
            </div>
          )}
        </div>

        <DialogFooter>
          <Button variant="outline" size="sm" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button size="sm" onClick={handleSubmit} disabled={saving}>
            {saving ? "Saving..." : isEditing ? "Save Changes" : "Add Item"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
