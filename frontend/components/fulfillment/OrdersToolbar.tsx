"use client"

import { Plus, Search } from "lucide-react"
import type { OrderStatus } from "@/lib/api/model"
import { Input } from "@/components/ui/input"
import { Button } from "@/components/ui/button"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { cn } from "@/lib/utils"
import { ORDER_STATUS_FILTERS } from "@/components/fulfillment/status"

interface OrdersToolbarProps {
  search: string
  status: OrderStatus | ""
  channel: string
  channels: string[]
  onSearchChange: (value: string) => void
  onStatusChange: (value: OrderStatus | "") => void
  onChannelChange: (value: string) => void
  onNewClick: () => void
}

const ALL_VALUE = "__all__"

export function OrdersToolbar({
  search,
  status,
  channel,
  channels,
  onSearchChange,
  onStatusChange,
  onChannelChange,
  onNewClick,
}: OrdersToolbarProps) {
  return (
    <div className="flex flex-wrap items-center gap-3 border-b border-border px-6 py-3">
      <div className="relative w-56">
        <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
        <Input
          value={search}
          onChange={(e) => onSearchChange(e.target.value)}
          placeholder="Search order #..."
          className="pl-8"
        />
      </div>

      <div className="flex items-center gap-1 rounded-md border border-border p-0.5">
        {ORDER_STATUS_FILTERS.map((chip) => {
          const active = status === chip.value
          return (
            <button
              key={chip.label}
              type="button"
              aria-pressed={active}
              onClick={() => onStatusChange(chip.value)}
              className={cn(
                "rounded px-2.5 py-1 text-xs font-medium transition-colors",
                active
                  ? "bg-accent text-accent-foreground"
                  : "text-muted-foreground hover:bg-accent/60 hover:text-foreground"
              )}
            >
              {chip.label}
            </button>
          )
        })}
      </div>

      <Select
        value={channel || ALL_VALUE}
        onValueChange={(value) => onChannelChange(value === ALL_VALUE ? "" : value)}
      >
        <SelectTrigger className="w-40">
          <SelectValue placeholder="Channel" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value={ALL_VALUE}>All Channels</SelectItem>
          {channels.map((name) => (
            <SelectItem key={name} value={name}>
              {name}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>

      <div className="ml-auto">
        <Button size="sm" onClick={onNewClick}>
          <Plus className="size-4" />
          New Order
        </Button>
      </div>
    </div>
  )
}
