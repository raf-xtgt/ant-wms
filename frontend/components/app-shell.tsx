"use client"

import { useState } from "react"
import Link from "next/link"
import { usePathname } from "next/navigation"
import {
  LayoutDashboard,
  Grid3x3,
  PackageOpen,
  Truck,
  TrendingUp,
  Route,
  PanelLeftClose,
  PanelLeft,
  Warehouse,
  LogOut,
} from "lucide-react"
import { cn } from "@/lib/utils"
import { Button } from "@/components/ui/button"
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip"
import { useAuth } from "@/components/providers/auth-provider"

type NavItem = {
  title: string
  href: string
  icon: React.ComponentType<{ className?: string }>
}

const NAV_ITEMS: NavItem[] = [
  { title: "Dashboard", href: "/dashboard", icon: LayoutDashboard },
  { title: "Floor Layout", href: "/floor-layout", icon: Grid3x3 },
  { title: "Goods Allocation", href: "/goods-allocation", icon: PackageOpen },
  { title: "Fulfillment", href: "/fulfillment", icon: Truck },
  { title: "Market Trends", href: "/market-trends", icon: TrendingUp },
  { title: "Audit Trail", href: "/audit-trail", icon: Route },
]

export function AppShell({ children }: { children: React.ReactNode }) {
  const [collapsed, setCollapsed] = useState(false)
  const pathname = usePathname()
  const { logout } = useAuth()

  if (pathname === "/") {
    return <main className="h-full w-full overflow-y-auto bg-background">{children}</main>
  }


  return (
    <div className="flex h-svh w-full overflow-hidden bg-muted/30">
      <aside
        className={cn(
          "flex h-full flex-col border-r border-border bg-sidebar transition-[width] duration-200 ease-out",
          collapsed ? "w-16" : "w-64",
        )}
      >
        {/* Brand */}
        <div
          className={cn(
            "flex h-14 items-center border-b border-border px-3",
            collapsed ? "justify-center" : "gap-2.5",
          )}
        >
          <div className="flex size-8 shrink-0 items-center justify-center rounded-md bg-primary text-primary-foreground">
            <Warehouse className="size-4" />
          </div>
          {!collapsed && (
            <div className="flex min-w-0 flex-col">
              <span className="truncate text-sm font-semibold leading-tight text-sidebar-foreground">
                Ant WMS
              </span>
              <span className="truncate text-xs leading-tight text-muted-foreground">
                Operations
              </span>
            </div>
          )}
        </div>

        {/* Nav */}
        <nav className="flex flex-1 flex-col gap-1 p-2">
          {NAV_ITEMS.map((item) => {
            const active =
              pathname === item.href || pathname.startsWith(item.href + "/")
            const Icon = item.icon
            const link = (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "flex h-9 items-center rounded-md text-sm font-medium transition-colors",
                  collapsed ? "justify-center px-0" : "gap-3 px-3",
                  active
                    ? "bg-sidebar-accent text-sidebar-accent-foreground"
                    : "text-muted-foreground hover:bg-sidebar-accent/60 hover:text-sidebar-foreground",
                )}
              >
                <Icon className="size-4 shrink-0" />
                {!collapsed && <span className="truncate">{item.title}</span>}
              </Link>
            )

            if (collapsed) {
              return (
                <Tooltip key={item.href}>
                  <TooltipTrigger asChild>{link}</TooltipTrigger>
                  <TooltipContent side="right">{item.title}</TooltipContent>
                </Tooltip>
              )
            }
            return link
          })}
        </nav>

        {/* Collapse toggle and Logout */}
        <div className="border-t border-border p-2 flex flex-col gap-1">
          <Button
            variant="ghost"
            size="sm"
            onClick={logout}
            className={cn(
              "h-9 w-full text-muted-foreground hover:text-destructive hover:bg-destructive/10",
              collapsed ? "justify-center px-0" : "justify-start gap-3 px-3",
            )}
            aria-label="Logout"
          >
            <LogOut className="size-4 shrink-0" />
            {!collapsed && <span>Logout</span>}
          </Button>

          <Button
            variant="ghost"
            size="sm"
            onClick={() => setCollapsed((c) => !c)}
            className={cn(
              "h-9 w-full text-muted-foreground hover:text-sidebar-foreground",
              collapsed ? "justify-center px-0" : "justify-start gap-3 px-3",
            )}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            {collapsed ? (
              <PanelLeft className="size-4" />
            ) : (
              <>
                <PanelLeftClose className="size-4" />
                <span>Collapse</span>
              </>
            )}
          </Button>
        </div>
      </aside>

      {/* Main content */}
      <main className="flex h-full min-w-0 flex-1 flex-col overflow-hidden">
        {children}
      </main>
    </div>
  )
}
