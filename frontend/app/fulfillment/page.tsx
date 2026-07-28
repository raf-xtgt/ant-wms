import { OrdersList } from "@/components/fulfillment/OrdersList"

export default function FulfillmentPage() {
  return (
    <>
      <header className="flex h-14 shrink-0 items-center border-b border-border bg-background px-6">
        <h1 className="text-sm font-semibold text-foreground">Order Fulfillment</h1>
      </header>
      <OrdersList />
    </>
  )
}
