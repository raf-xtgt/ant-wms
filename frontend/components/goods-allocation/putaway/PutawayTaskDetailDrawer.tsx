"use client"

import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetFooter,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet"
import { Button } from "@/components/ui/button"
import type {
  ProductResponse,
  PutawayTaskResponse,
  WhLayoutNodeLocationResponse,
} from "@/lib/api/model"

interface PutawayTaskDetailDrawerProps {
  task: PutawayTaskResponse
  product: ProductResponse | null
  locationMap: Map<string, WhLayoutNodeLocationResponse>
  onClose: () => void
  onAssign: (task: PutawayTaskResponse) => void
}

const dateFormatter = new Intl.DateTimeFormat("en-US", { dateStyle: "medium" })

export function PutawayTaskDetailDrawer({
  task,
  product,
  locationMap,
  onClose,
  onAssign,
}: PutawayTaskDetailDrawerProps) {
  const isUnallocated = task.status === "pending"
  const displayLocationGuid =
    task.status === "allocated"
      ? task.suggested_location_guid
      : (task.confirmed_location_guid ?? task.suggested_location_guid)
  const location = displayLocationGuid ? (locationMap.get(displayLocationGuid) ?? null) : null

  return (
    <Sheet open onOpenChange={(next) => !next && onClose()}>
      <SheetContent className="flex flex-col">
        <SheetHeader>
          <SheetTitle>Putaway Task — {product?.sku ?? task.product_guid}</SheetTitle>
          <SheetDescription>{product?.name ?? "Unknown product"}</SheetDescription>
        </SheetHeader>

        <div className="flex flex-1 flex-col gap-4 overflow-y-auto text-sm">
          <dl className="grid grid-cols-2 gap-y-2">
            <dt className="text-muted-foreground">Quantity</dt>
            <dd className="text-right font-medium text-foreground">{task.quantity}</dd>

            <dt className="text-muted-foreground">Batch</dt>
            <dd className="text-right text-foreground">{task.batch_guid ? task.batch_guid : "— none"}</dd>

            <dt className="text-muted-foreground">Source</dt>
            <dd className="text-right text-foreground">{task.source_label ?? "—"}</dd>

            <dt className="text-muted-foreground">Status</dt>
            <dd className="text-right text-foreground capitalize">{task.status}</dd>
          </dl>

          <div className="rounded-md border border-border p-3">
            <p className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">
              Current Location
            </p>
            {isUnallocated ? (
              <p className="mt-1 text-muted-foreground">
                Not yet assigned. This stock is on-hand but has no storage location.
              </p>
            ) : location ? (
              <p className="mt-1 font-medium text-foreground">{location.location_code}</p>
            ) : (
              <p className="mt-1 text-muted-foreground">Location details unavailable.</p>
            )}
          </div>

          <p className="text-xs text-muted-foreground">
            Created {dateFormatter.format(new Date(task.created_date))}
          </p>
        </div>

        <SheetFooter className="flex-row justify-end gap-2 border-t border-border pt-4">
          <Button variant="outline" size="sm" onClick={onClose}>
            Close
          </Button>
          {isUnallocated && (
            <Button size="sm" onClick={() => onAssign(task)}>
              Assign Location
            </Button>
          )}
        </SheetFooter>
      </SheetContent>
    </Sheet>
  )
}
