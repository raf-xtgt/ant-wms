"use client"

import { useCallback, useEffect, useRef, useState } from "react"
import { Package, Plus } from "lucide-react"
import { orderService, warehouseService } from "@/lib/api/service"
import type { OrderResponse, OrderStatus, WarehouseResponse } from "@/lib/api/model"
import { Button } from "@/components/ui/button"
import { LoadingState } from "@/components/ui/loading-state"
import { OrdersToolbar } from "@/components/fulfillment/OrdersToolbar"
import { OrdersTable } from "@/components/fulfillment/OrdersTable"
import { NewOrderDrawer } from "@/components/fulfillment/NewOrderDrawer"
import { OrderDetailSheet } from "@/components/fulfillment/OrderDetailSheet"

const PAGE_SIZE = 25

export function OrdersList() {
  const [orders, setOrders] = useState<OrderResponse[]>([])
  const [warehouses, setWarehouses] = useState<WarehouseResponse[]>([])
  const [channels, setChannels] = useState<string[]>([])
  const [loading, setLoading] = useState(true)

  const [search, setSearch] = useState("")
  const [status, setStatus] = useState<OrderStatus | "">("")
  const [channel, setChannel] = useState("")
  const [page, setPage] = useState(0)

  const [openOrder, setOpenOrder] = useState<OrderResponse | null>(null)
  const [creatingNew, setCreatingNew] = useState(false)

  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  // Lets other pages (Market Trends' stale-data banner) land here with the New
  // Order modal already open, instead of the user retracing the nav manually.
  useEffect(() => {
    if (new URLSearchParams(window.location.search).get("new") === "1") {
      setCreatingNew(true)
      window.history.replaceState(null, "", window.location.pathname)
    }
  }, [])

  useEffect(() => {
    warehouseService
      .list()
      .then(setWarehouses)
      .catch((err) => console.error(err))
  }, [])

  const fetchChannels = useCallback(() => {
    orderService
      .channels()
      .then(setChannels)
      .catch((err) => console.error(err))
  }, [])

  useEffect(fetchChannels, [fetchChannels])

  const fetchOrders = useCallback(
    async (
      currentSearch: string,
      currentStatus: OrderStatus | "",
      currentChannel: string,
      currentPage: number
    ) => {
      setLoading(true)
      try {
        setOrders(
          await orderService.list({
            search: currentSearch || undefined,
            status: currentStatus || undefined,
            channel: currentChannel || undefined,
            skip: currentPage * PAGE_SIZE,
            limit: PAGE_SIZE,
          })
        )
      } catch (err) {
        console.error(err)
      } finally {
        setLoading(false)
      }
    },
    []
  )

  useEffect(() => {
    if (debounceRef.current) clearTimeout(debounceRef.current)
    debounceRef.current = setTimeout(() => {
      fetchOrders(search, status, channel, page)
    }, 300)
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current)
    }
  }, [search, status, channel, page, fetchOrders])

  // Any filter change invalidates the current page offset.
  useEffect(() => {
    setPage(0)
  }, [search, status, channel])

  const refresh = useCallback(
    () => fetchOrders(search, status, channel, page),
    [fetchOrders, search, status, channel, page]
  )

  const hasActiveFilters = search.trim().length > 0 || status !== "" || channel !== ""
  const showEmptyState = !loading && orders.length === 0 && !hasActiveFilters && page === 0
  const showNoResults = !loading && orders.length === 0 && hasActiveFilters

  // The list endpoint returns a bare page, so a full page is the only signal
  // that another one might exist.
  const hasNextPage = orders.length === PAGE_SIZE

  return (
    <div className="flex flex-1 flex-col overflow-hidden">
      <OrdersToolbar
        search={search}
        status={status}
        channel={channel}
        channels={channels}
        onSearchChange={setSearch}
        onStatusChange={setStatus}
        onChannelChange={setChannel}
        onNewClick={() => setCreatingNew(true)}
      />

      <div className="flex flex-1 flex-col overflow-y-auto">
        {loading ? (
          <LoadingState />
        ) : showEmptyState ? (
          <div className="flex flex-1 items-center justify-center p-6">
            <div className="flex max-w-sm flex-col items-center gap-3 rounded-lg border border-dashed border-border p-8 text-center">
              <Package className="size-8 text-muted-foreground" />
              <div>
                <p className="text-sm font-medium text-foreground">No orders yet</p>
                <p className="mt-1 text-sm text-muted-foreground">
                  Create your first outbound order to start the picking → packing → shipping
                  flow.
                </p>
              </div>
              <Button size="sm" onClick={() => setCreatingNew(true)}>
                <Plus className="size-4" />
                New Order
              </Button>
            </div>
          </div>
        ) : showNoResults ? (
          <div className="flex flex-1 items-center justify-center p-6">
            <p className="text-sm text-muted-foreground">No orders match your filters.</p>
          </div>
        ) : (
          <>
            <OrdersTable orders={orders} warehouses={warehouses} onOpen={setOpenOrder} />
            {(page > 0 || hasNextPage) && (
              <div className="mt-auto flex items-center justify-between border-t border-border px-6 py-2 text-xs text-muted-foreground">
                <span>
                  Showing {page * PAGE_SIZE + 1}–{page * PAGE_SIZE + orders.length}
                </span>
                <div className="flex gap-1.5">
                  <Button
                    size="xs"
                    variant="outline"
                    disabled={page === 0}
                    onClick={() => setPage((p) => Math.max(0, p - 1))}
                  >
                    Prev
                  </Button>
                  <Button
                    size="xs"
                    variant="outline"
                    disabled={!hasNextPage}
                    onClick={() => setPage((p) => p + 1)}
                  >
                    Next
                  </Button>
                </div>
              </div>
            )}
          </>
        )}
      </div>

      {creatingNew && (
        <NewOrderDrawer
          warehouses={warehouses}
          onClose={() => setCreatingNew(false)}
          onCreated={(order) => {
            setCreatingNew(false)
            setOpenOrder(order)
            refresh()
            // A brand new channel value should show up in the filter right away.
            fetchChannels()
          }}
        />
      )}

      {openOrder && (
        <OrderDetailSheet
          order={openOrder}
          warehouses={warehouses}
          onClose={() => setOpenOrder(null)}
          onChanged={refresh}
        />
      )}
    </div>
  )
}
