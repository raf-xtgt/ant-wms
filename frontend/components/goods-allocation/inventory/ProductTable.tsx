"use client"

import { AlertTriangle } from "lucide-react"
import { cn } from "@/lib/utils"
import type { ProductResponse } from "@/lib/api/model"

interface ProductTableProps {
  products: ProductResponse[]
  onEditProduct: (product: ProductResponse) => void
}

const currencyFormatter = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
})

export function ProductTable({ products, onEditProduct }: ProductTableProps) {
  const belowReorderCount = products.filter(
    (product) => product.quantity_on_hand <= product.reorder_point
  ).length

  return (
    <div className="flex flex-1 flex-col">
      <table className="w-full text-left text-sm">
        <thead className="sticky top-0 bg-background">
          <tr className="border-b border-border text-xs font-medium tracking-wide text-muted-foreground uppercase">
            <th className="px-6 py-2.5">SKU</th>
            <th className="px-6 py-2.5">Name</th>
            <th className="px-6 py-2.5">Category</th>
            <th className="px-6 py-2.5 text-right">On-Hand</th>
            <th className="px-6 py-2.5 text-right">Reorder Pt</th>
            <th className="px-6 py-2.5 text-right">Unit Cost</th>
          </tr>
        </thead>
        <tbody>
          {products.map((product) => {
            const isLow = product.quantity_on_hand <= product.reorder_point
            return (
              <tr
                key={product.guid}
                onClick={() => onEditProduct(product)}
                className="cursor-pointer border-b border-border/60 transition-colors hover:bg-accent/40"
              >
                <td className="px-6 py-2.5 font-medium text-foreground">{product.sku}</td>
                <td className="px-6 py-2.5 text-foreground">{product.name}</td>
                <td className="px-6 py-2.5 text-muted-foreground">{product.category || "—"}</td>
                <td className="px-6 py-2.5 text-right tabular-nums">
                  <span
                    className={cn(
                      "inline-flex items-center gap-1",
                      isLow && "text-amber-600 dark:text-amber-400"
                    )}
                  >
                    {isLow && <AlertTriangle className="size-3.5" />}
                    {product.quantity_on_hand}
                  </span>
                </td>
                <td className="px-6 py-2.5 text-right tabular-nums text-muted-foreground">
                  {product.reorder_point}
                </td>
                <td className="px-6 py-2.5 text-right tabular-nums text-muted-foreground">
                  {currencyFormatter.format(product.unit_cost)}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>

      {belowReorderCount > 0 && (
        <div className="mt-auto flex items-center gap-1.5 border-t border-border px-6 py-2 text-xs text-muted-foreground">
          <AlertTriangle className="size-3.5 text-amber-500" />
          {belowReorderCount} item{belowReorderCount === 1 ? "" : "s"} at or below reorder point
        </div>
      )}
    </div>
  )
}
