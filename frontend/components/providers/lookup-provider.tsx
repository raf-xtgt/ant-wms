"use client"

import { createContext, useCallback, useContext, useEffect, useState } from "react"
import {
  warehouseService,
  whFloorService,
  whLayoutNodeLocationService,
} from "@/lib/api/service"
import type {
  WarehouseResponse,
  WhFloorResponse,
  WhLayoutNodeLocationResponse,
} from "@/lib/api/model"
import { useAuth } from "@/components/providers/auth-provider"

interface LookupContextType {
  warehouses: WarehouseResponse[]
  floors: WhFloorResponse[]
  locations: WhLayoutNodeLocationResponse[]
  loading: boolean
  /** Re-pulls all three lists — call after any create/update/delete of a
   * warehouse, floor, or location so every dropdown fed by this cache picks
   * up the change without a page reload. */
  refresh: () => Promise<void>
}

const LookupContext = createContext<LookupContextType | undefined>(undefined)

// The backend caps list endpoints at 100; a tenant's warehouse/floor/location
// footprint is expected to fit well within that for the life of this app,
// unlike SKUs, which is why only these three are preloaded.
const PRELOAD_LIMIT = 100

export function LookupProvider({ children }: { children: React.ReactNode }) {
  const { isAuthenticated } = useAuth()
  const [warehouses, setWarehouses] = useState<WarehouseResponse[]>([])
  const [floors, setFloors] = useState<WhFloorResponse[]>([])
  const [locations, setLocations] = useState<WhLayoutNodeLocationResponse[]>([])
  const [loading, setLoading] = useState(true)

  const refresh = useCallback(async () => {
    const [wh, fl, loc] = await Promise.all([
      warehouseService.list({ limit: PRELOAD_LIMIT }),
      whFloorService.list({ limit: PRELOAD_LIMIT }),
      whLayoutNodeLocationService.list({ status: "active", limit: PRELOAD_LIMIT }),
    ])
    setWarehouses(wh)
    setFloors(fl)
    setLocations(loc)
  }, [])

  useEffect(() => {
    if (!isAuthenticated) return
    setLoading(true)
    refresh()
      .catch((err) => console.error("Failed to preload warehouse/floor/location data", err))
      .finally(() => setLoading(false))
  }, [isAuthenticated, refresh])

  return (
    <LookupContext.Provider value={{ warehouses, floors, locations, loading, refresh }}>
      {children}
    </LookupContext.Provider>
  )
}

export function useLookupData() {
  const context = useContext(LookupContext)
  if (context === undefined) {
    throw new Error("useLookupData must be used within a LookupProvider")
  }
  return context
}
