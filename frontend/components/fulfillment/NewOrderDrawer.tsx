"use client"

import { useEffect, useState } from "react"
import { Info, Plus, Search, X } from "lucide-react"
import { orderItemService, orderService, productService } from "@/lib/api/service"
import type { OrderResponse, ProductResponse, WarehouseResponse } from "@/lib/api/model"
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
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

interface NewOrderDrawerProps {
  warehouses: WarehouseResponse[]
  onClose: () => void
  onCreated: (order: OrderResponse) => void
}

interface LineDraft {
  /** Local-only key — line items get their real guid once the order is created. */
  key: string
  productGuid: string
  quantity: string
}

let lineCounter = 0
const newLine = (): LineDraft => ({ key: `line-${lineCounter++}`, productGuid: "", quantity: "" })

export function NewOrderDrawer({ warehouses, onClose, onCreated }: NewOrderDrawerProps) {
  const [warehouseGuid, setWarehouseGuid] = useState("")
  const [channel, setChannel] = useState("")

  const [productSearch, setProductSearch] = useState("")
  const [products, setProducts] = useState<ProductResponse[]>([])
  const [lines, setLines] = useState<LineDraft[]>([newLine()])

  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // One debounced search feeding every row's picker — shadcn's Select has no
  // built-in filter, and a search box per row would be four identical widgets.
  useEffect(() => {
    const timeout = setTimeout(() => {
      productService
        .list({ search: productSearch || undefined, limit: 50 })
        .then(setProducts)
        .catch((err) => console.error(err))
    }, 250)
    return () => clearTimeout(timeout)
  }, [productSearch])

  const updateLine = (key: string, patch: Partial<LineDraft>) =>
    setLines((current) =>
      current.map((line) => (line.key === key ? { ...line, ...patch } : line))
    )

  const removeLine = (key: string) =>
    setLines((current) => current.filter((line) => line.key !== key))

  const validLines = lines.filter(
    (line) => line.productGuid && Number(line.quantity) > 0
  )

  const handleCreate = async () => {
    if (!warehouseGuid) {
      setError("Please select a warehouse")
      return
    }
    if (validLines.length === 0) {
      setError("Add at least one line item with a product and a quantity above zero")
      return
    }
    const duplicate = validLines.length !== new Set(validLines.map((l) => l.productGuid)).size
    if (duplicate) {
      // Route generation creates one step per line and matches a step back to its
      // line by product, so two lines for the same product would collide.
      setError("Each product can only appear once — merge the duplicate rows")
      return
    }

    setSaving(true)
    setError(null)
    try {
      const order = await orderService.create({
        warehouse_guid: warehouseGuid,
        channel: channel.trim() || null,
      })
      // Lines are created one call at a time — there is no bulk order-item endpoint.
      for (const line of validLines) {
        await orderItemService.create({
          order_guid: order.guid,
          product_guid: line.productGuid,
          quantity_requested: Number(line.quantity),
        })
      }
      onCreated(order)
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to create order")
      setSaving(false)
    }
  }

  return (
    <Dialog open onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="flex max-h-[85vh] max-w-2xl flex-col">
        <DialogHeader>
          <DialogTitle>New Order</DialogTitle>
        </DialogHeader>

        <div className="flex-1 space-y-4 overflow-y-auto">
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="new-order-warehouse">Warehouse *</Label>
              <Select value={warehouseGuid} onValueChange={setWarehouseGuid}>
                <SelectTrigger id="new-order-warehouse" className="w-full">
                  <SelectValue placeholder="Select a warehouse" />
                </SelectTrigger>
                <SelectContent>
                  {warehouses.map((warehouse) => (
                    <SelectItem key={warehouse.guid} value={warehouse.guid}>
                      {warehouse.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="new-order-channel">Channel</Label>
              <Input
                id="new-order-channel"
                value={channel}
                onChange={(e) => setChannel(e.target.value)}
                placeholder="e.g. Shopify"
              />
            </div>
          </div>

          <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
            <Info className="mt-0.5 size-3.5 shrink-0" />
            <span>
              Order number is generated automatically (a bare number from 10000). The warehouse
              scopes which locations picking-route generation can resolve later.
            </span>
          </p>

          <div className="space-y-2 rounded-md border border-border p-3">
            <div className="flex items-center gap-2">
              <span className="text-sm font-medium text-foreground">Line Items</span>
              <div className="relative ml-auto w-52">
                <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
                <Input
                  value={productSearch}
                  onChange={(e) => setProductSearch(e.target.value)}
                  placeholder="Search products..."
                  className="h-8 pl-8 text-xs"
                />
              </div>
              <Button size="xs" variant="outline" onClick={() => setLines((c) => [...c, newLine()])}>
                <Plus className="size-3.5" />
                Add Row
              </Button>
            </div>

            <table className="w-full text-left text-sm">
              <thead>
                <tr className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
                  <th className="py-1.5">Product</th>
                  <th className="w-32 py-1.5">Qty Requested</th>
                  <th className="w-10 py-1.5 sr-only">Remove</th>
                </tr>
              </thead>
              <tbody>
                {lines.map((line) => (
                  <tr key={line.key}>
                    <td className="py-1 pr-2">
                      <Select
                        value={line.productGuid}
                        onValueChange={(value) => updateLine(line.key, { productGuid: value })}
                      >
                        <SelectTrigger className="w-full">
                          <SelectValue placeholder="Select a product" />
                        </SelectTrigger>
                        <SelectContent>
                          {products.map((product) => (
                            <SelectItem key={product.guid} value={product.guid}>
                              {product.sku} — {product.name}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </td>
                    <td className="py-1 pr-2">
                      <Input
                        type="number"
                        min={1}
                        value={line.quantity}
                        onChange={(e) => updateLine(line.key, { quantity: e.target.value })}
                        placeholder="0"
                      />
                    </td>
                    <td className="py-1 text-right">
                      <Button
                        size="icon-xs"
                        variant="ghost"
                        aria-label="Remove row"
                        disabled={lines.length === 1}
                        onClick={() => removeLine(line.key)}
                      >
                        <X className="size-4" />
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>

            <p className="text-xs text-muted-foreground">
              At least one line item is required. Stock is not checked here — a shortfall shows up
              later as a short pick, not as a blocked order.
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
          <Button size="sm" onClick={handleCreate} disabled={saving}>
            {saving ? "Creating..." : "Create"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
