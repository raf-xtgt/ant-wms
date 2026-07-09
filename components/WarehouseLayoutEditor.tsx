"use client"

import { useCallback, useMemo, useRef, useState } from "react"
import {
  Boxes,
  LayoutGrid,
  Container,
  PackageCheck,
  LogIn,
  LogOut,
  Trash2,
  MousePointerSquareDashed,
  Info,
  Warehouse,
} from "lucide-react"
import { cn } from "@/lib/utils"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Badge } from "@/components/ui/badge"
import { Separator } from "@/components/ui/separator"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

/* -------------------------------------------------------------------------- */
/*                                   Types                                    */
/* -------------------------------------------------------------------------- */

type AssetType =
  | "racking"
  | "bin-shelving"
  | "pallet"
  | "packing-station"
  | "dock-in"
  | "dock-out"

type DemandPriority = "high" | "normal" | "low"

interface PlacedAsset {
  id: string
  type: AssetType
  name: string
  x: number // Grid coordinate x (in grid units)
  y: number // Grid coordinate y (in grid units)
  w: number // Width in grid units (each unit = 20px)
  h: number // Height in grid units
  locationCode: string // Auto-generated unique identifier
  demandPriority: DemandPriority
}

/* -------------------------------------------------------------------------- */
/*                                 Constants                                  */
/* -------------------------------------------------------------------------- */

const GRID = 20 // px per grid unit
const COLS = 48 // canvas width in grid units  -> 960px
const ROWS = 32 // canvas height in grid units -> 640px

interface AssetSpec {
  type: AssetType
  label: string
  icon: React.ComponentType<{ className?: string }>
  w: number
  h: number
  swatch: string
  fill: string
}

const ASSET_SPECS: Record<AssetType, AssetSpec> = {
  racking: {
    type: "racking",
    label: "Pallet Racking",
    icon: LayoutGrid,
    w: 6,
    h: 2,
    swatch: "bg-slate-400",
    fill: "border-slate-300 bg-slate-100 text-slate-700",
  },
  "bin-shelving": {
    type: "bin-shelving",
    label: "Bin Shelving",
    icon: Boxes,
    w: 4,
    h: 2,
    swatch: "bg-sky-400",
    fill: "border-sky-300 bg-sky-50 text-sky-700",
  },
  pallet: {
    type: "pallet",
    label: "Floor Pallet",
    icon: Container,
    w: 2,
    h: 2,
    swatch: "bg-amber-400",
    fill: "border-amber-300 bg-amber-50 text-amber-700",
  },
  "packing-station": {
    type: "packing-station",
    label: "Packing Station",
    icon: PackageCheck,
    w: 4,
    h: 3,
    swatch: "bg-emerald-400",
    fill: "border-emerald-300 bg-emerald-50 text-emerald-700",
  },
  "dock-in": {
    type: "dock-in",
    label: "Inbound Dock",
    icon: LogIn,
    w: 4,
    h: 1,
    swatch: "bg-blue-500",
    fill: "border-blue-300 bg-blue-50 text-blue-700",
  },
  "dock-out": {
    type: "dock-out",
    label: "Outbound Dock",
    icon: LogOut,
    w: 4,
    h: 1,
    swatch: "bg-rose-500",
    fill: "border-rose-300 bg-rose-50 text-rose-700",
  },
}

const ASSET_ORDER: AssetType[] = [
  "racking",
  "bin-shelving",
  "pallet",
  "packing-station",
  "dock-in",
  "dock-out",
]

const PRIORITY_META: Record<
  DemandPriority,
  { label: string; dot: string; badge: string }
> = {
  high: {
    label: "High",
    dot: "bg-red-500",
    badge: "border-red-200 bg-red-50 text-red-700",
  },
  normal: {
    label: "Normal",
    dot: "bg-slate-400",
    badge: "border-slate-200 bg-slate-50 text-slate-600",
  },
  low: {
    label: "Low",
    dot: "bg-slate-300",
    badge: "border-slate-200 bg-slate-50 text-slate-400",
  },
}

type PresetKey = "empty" | "u-shaped" | "through-flow"

/* -------------------------------------------------------------------------- */
/*                                  Helpers                                   */
/* -------------------------------------------------------------------------- */

function makeId() {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return crypto.randomUUID()
  }
  return `a-${Math.random().toString(36).slice(2, 10)}`
}

/** Snap a raw pixel value to the nearest grid junction, expressed in grid units. */
function snapUnits(px: number) {
  return Math.round(px / GRID)
}

/** Clamp a placed asset fully inside the canvas bounds. */
function clampToBounds(x: number, y: number, w: number, h: number) {
  return {
    x: Math.max(0, Math.min(x, COLS - w)),
    y: Math.max(0, Math.min(y, ROWS - h)),
  }
}

/**
 * Auto-generate a warehouse location code from the grid quadrant.
 * Format: Row-Aisle-Shelf, e.g. "R-A1-S3".
 */
function generateLocationCode(x: number, y: number) {
  const aisleLetter = String.fromCharCode(65 + Math.floor(x / 8)) // A, B, C...
  const rowNumber = Math.floor(y / 8) + 1 // 1-based row band
  const shelf = Math.floor((x % 8) / 2) + 1 // shelf within the aisle
  return `R-${aisleLetter}${rowNumber}-S${shelf}`
}

function buildAsset(type: AssetType, x: number, y: number): PlacedAsset {
  const spec = ASSET_SPECS[type]
  const pos = clampToBounds(x, y, spec.w, spec.h)
  return {
    id: makeId(),
    type,
    name: spec.label,
    x: pos.x,
    y: pos.y,
    w: spec.w,
    h: spec.h,
    locationCode: generateLocationCode(pos.x, pos.y),
    demandPriority: "normal",
  }
}

function buildPreset(preset: PresetKey): PlacedAsset[] {
  if (preset === "u-shaped") {
    // Two dock doors side-by-side on the bottom wall.
    const y = ROWS - 1
    return [
      { ...buildAsset("dock-in", 18, y), name: "Inbound Dock" },
      { ...buildAsset("dock-out", 26, y), name: "Outbound Dock" },
    ]
  }
  if (preset === "through-flow") {
    // Inbound on the top wall, outbound on the bottom wall.
    const midX = Math.floor((COLS - 4) / 2)
    return [
      { ...buildAsset("dock-in", midX, 0), name: "Inbound Dock" },
      { ...buildAsset("dock-out", midX, ROWS - 1), name: "Outbound Dock" },
    ]
  }
  return []
}

const PRESET_LABELS: Record<PresetKey, string> = {
  empty: "Empty Grid",
  "u-shaped": "U-Shaped Flow",
  "through-flow": "Through-Flow (I-Shape)",
}

/* -------------------------------------------------------------------------- */
/*                             Main component                                 */
/* -------------------------------------------------------------------------- */

export default function WarehouseLayoutEditor() {
  const [assets, setAssets] = useState<PlacedAsset[]>(() =>
    buildPreset("u-shaped"),
  )
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [preset, setPreset] = useState<PresetKey>("u-shaped")
  const [dragOver, setDragOver] = useState(false)

  const canvasRef = useRef<HTMLDivElement | null>(null)
  // Pointer-drag bookkeeping for moving assets already on the canvas.
  const moveState = useRef<{
    id: string
    offsetX: number // pointer offset from asset origin, in px
    offsetY: number
    moved: boolean
  } | null>(null)

  const selected = useMemo(
    () => assets.find((a) => a.id === selectedId) ?? null,
    [assets, selectedId],
  )

  /* ----------------------------- Preset change ---------------------------- */

  const handlePresetChange = useCallback((value: string) => {
    const key = value as PresetKey
    setPreset(key)
    setAssets(buildPreset(key))
    setSelectedId(null)
  }, [])

  /* -------------------- Drop from sidebar (HTML5 DnD) --------------------- */

  const handleCanvasDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault()
    setDragOver(false)
    const type = e.dataTransfer.getData("application/asset-type") as AssetType
    if (!type || !ASSET_SPECS[type]) return
    const rect = canvasRef.current?.getBoundingClientRect()
    if (!rect) return
    const spec = ASSET_SPECS[type]
    // Center the asset under the cursor, then snap.
    const rawX = e.clientX - rect.left - (spec.w * GRID) / 2
    const rawY = e.clientY - rect.top - (spec.h * GRID) / 2
    const asset = buildAsset(type, snapUnits(rawX), snapUnits(rawY))
    setAssets((prev) => [...prev, asset])
    setSelectedId(asset.id)
  }, [])

  /* ------------------- Move existing asset (pointer events) --------------- */

  const handleAssetPointerDown = useCallback(
    (e: React.PointerEvent, asset: PlacedAsset) => {
      e.stopPropagation()
      setSelectedId(asset.id)
      const rect = canvasRef.current?.getBoundingClientRect()
      if (!rect) return
      moveState.current = {
        id: asset.id,
        offsetX: e.clientX - (rect.left + asset.x * GRID),
        offsetY: e.clientY - (rect.top + asset.y * GRID),
        moved: false,
      }
      ;(e.target as HTMLElement).setPointerCapture(e.pointerId)
    },
    [],
  )

  const handleAssetPointerMove = useCallback((e: React.PointerEvent) => {
    const state = moveState.current
    if (!state) return
    const rect = canvasRef.current?.getBoundingClientRect()
    if (!rect) return
    state.moved = true
    setAssets((prev) =>
      prev.map((a) => {
        if (a.id !== state.id) return a
        const rawX = e.clientX - rect.left - state.offsetX
        const rawY = e.clientY - rect.top - state.offsetY
        const snapped = clampToBounds(
          snapUnits(rawX),
          snapUnits(rawY),
          a.w,
          a.h,
        )
        return {
          ...a,
          x: snapped.x,
          y: snapped.y,
          locationCode: generateLocationCode(snapped.x, snapped.y),
        }
      }),
    )
  }, [])

  const handleAssetPointerUp = useCallback((e: React.PointerEvent) => {
    if (moveState.current) {
      try {
        ;(e.target as HTMLElement).releasePointerCapture(e.pointerId)
      } catch {
        /* no-op */
      }
    }
    moveState.current = null
  }, [])

  /* ----------------------------- Inspector -------------------------------- */

  const updateSelected = useCallback(
    (patch: Partial<PlacedAsset>) => {
      if (!selectedId) return
      setAssets((prev) =>
        prev.map((a) => (a.id === selectedId ? { ...a, ...patch } : a)),
      )
    },
    [selectedId],
  )

  const deleteSelected = useCallback(() => {
    if (!selectedId) return
    setAssets((prev) => prev.filter((a) => a.id !== selectedId))
    setSelectedId(null)
  }, [selectedId])

  /* ------------------------------- Render --------------------------------- */

  return (
    <div className="flex h-full flex-col">
      {/* Header bar */}
      <header className="flex h-14 shrink-0 items-center justify-between gap-4 border-b border-border bg-background px-6">
        <div className="flex min-w-0 items-center gap-2">
          <Warehouse className="size-4 shrink-0 text-muted-foreground" />
          <h1 className="truncate text-sm font-semibold text-foreground">
            Floor Layout
          </h1>
          <Separator orientation="vertical" className="mx-1 h-4" />
          <span className="truncate text-sm text-muted-foreground">
            Warehouse A · Ground Level
          </span>
        </div>
        <div className="flex items-center gap-2">
          <Label
            htmlFor="preset"
            className="hidden text-xs font-medium text-muted-foreground sm:block"
          >
            Template
          </Label>
          <Select value={preset} onValueChange={handlePresetChange}>
            <SelectTrigger id="preset" size="sm" className="w-52">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {(Object.keys(PRESET_LABELS) as PresetKey[]).map((key) => (
                <SelectItem key={key} value={key}>
                  {PRESET_LABELS[key]}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </header>

      {/* Body: sidebar | canvas | inspector */}
      <div className="flex min-h-0 flex-1">
        {/* Left utility sidebar */}
        <aside className="flex w-60 shrink-0 flex-col border-r border-border bg-background">
          <div className="border-b border-border px-4 py-3">
            <h2 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              Asset Library
            </h2>
            <p className="mt-1 text-xs text-muted-foreground">
              Drag onto the floor to place.
            </p>
          </div>
          <div className="flex flex-col gap-2 overflow-y-auto p-3">
            {ASSET_ORDER.map((type) => {
              const spec = ASSET_SPECS[type]
              const Icon = spec.icon
              return (
                <div
                  key={type}
                  draggable
                  onDragStart={(e) => {
                    e.dataTransfer.setData("application/asset-type", type)
                    e.dataTransfer.effectAllowed = "copy"
                  }}
                  className="group flex cursor-grab items-center gap-3 rounded-md border border-border bg-card px-3 py-2.5 transition-colors hover:border-primary/50 hover:bg-accent active:cursor-grabbing"
                >
                  <div
                    className={cn(
                      "flex size-8 shrink-0 items-center justify-center rounded-md border",
                      spec.fill,
                    )}
                  >
                    <Icon className="size-4" />
                  </div>
                  <div className="flex min-w-0 flex-col">
                    <span className="truncate text-sm font-medium text-foreground">
                      {spec.label}
                    </span>
                    <span className="text-xs text-muted-foreground">
                      {spec.w} × {spec.h} units
                    </span>
                  </div>
                </div>
              )
            })}
          </div>
        </aside>

        {/* Central visual canvas */}
        <div className="min-w-0 flex-1 overflow-auto bg-muted/40 p-6">
          <div
            ref={canvasRef}
            onDragOver={(e) => {
              e.preventDefault()
              e.dataTransfer.dropEffect = "copy"
              if (!dragOver) setDragOver(true)
            }}
            onDragLeave={(e) => {
              if (e.currentTarget === e.target) setDragOver(false)
            }}
            onDrop={handleCanvasDrop}
            onPointerDown={() => setSelectedId(null)}
            className={cn(
              "relative shrink-0 rounded-md border bg-white shadow-sm transition-colors",
              dragOver ? "border-primary" : "border-slate-300",
            )}
            style={{
              width: COLS * GRID,
              height: ROWS * GRID,
              backgroundImage:
                "linear-gradient(to right, rgb(226 232 240) 1px, transparent 1px), linear-gradient(to bottom, rgb(226 232 240) 1px, transparent 1px)",
              backgroundSize: `${GRID}px ${GRID}px`,
            }}
          >
            {assets.map((asset) => {
              const spec = ASSET_SPECS[asset.type]
              const Icon = spec.icon
              const isSelected = asset.id === selectedId
              return (
                <div
                  key={asset.id}
                  onPointerDown={(e) => handleAssetPointerDown(e, asset)}
                  onPointerMove={handleAssetPointerMove}
                  onPointerUp={handleAssetPointerUp}
                  className={cn(
                    "absolute flex cursor-grab touch-none select-none flex-col justify-center overflow-hidden rounded-md border shadow-sm transition-shadow active:cursor-grabbing",
                    spec.fill,
                    isSelected
                      ? "z-10 border-indigo-500 ring-2 ring-indigo-500/40"
                      : "hover:shadow-md",
                  )}
                  style={{
                    left: asset.x * GRID,
                    top: asset.y * GRID,
                    width: asset.w * GRID,
                    height: asset.h * GRID,
                  }}
                >
                  <div className="flex items-center gap-1.5 px-2">
                    <Icon className="size-3.5 shrink-0" />
                    <span className="truncate text-xs font-semibold">
                      {asset.name}
                    </span>
                    <span
                      className={cn(
                        "ml-auto size-2 shrink-0 rounded-full",
                        PRIORITY_META[asset.demandPriority].dot,
                      )}
                      aria-hidden
                    />
                  </div>
                  {asset.h > 1 && (
                    <span className="truncate px-2 font-mono text-[10px] opacity-70">
                      {asset.locationCode}
                    </span>
                  )}
                </div>
              )
            })}

            {assets.length === 0 && (
              <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center gap-2 text-slate-400">
                <MousePointerSquareDashed className="size-6" />
                <p className="text-sm font-medium">Empty floor</p>
                <p className="text-xs">Drag an asset from the library to begin.</p>
              </div>
            )}
          </div>
        </div>

        {/* Right inspector tray */}
        {selected ? (
          <aside className="flex w-72 shrink-0 flex-col border-l border-border bg-background">
            <div className="flex items-center justify-between border-b border-border px-4 py-3">
              <h2 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                Inspector
              </h2>
              <Badge variant="outline" className="font-mono text-[10px]">
                {selected.locationCode}
              </Badge>
            </div>

            <div className="flex flex-1 flex-col gap-5 overflow-y-auto p-4">
              {/* Type summary */}
              <div className="flex items-center gap-3">
                <div
                  className={cn(
                    "flex size-9 items-center justify-center rounded-md border",
                    ASSET_SPECS[selected.type].fill,
                  )}
                >
                  {(() => {
                    const Icon = ASSET_SPECS[selected.type].icon
                    return <Icon className="size-4" />
                  })()}
                </div>
                <div className="flex flex-col">
                  <span className="text-sm font-medium text-foreground">
                    {ASSET_SPECS[selected.type].label}
                  </span>
                  <span className="text-xs text-muted-foreground">
                    {selected.w} × {selected.h} units · ({selected.x},{" "}
                    {selected.y})
                  </span>
                </div>
              </div>

              <Separator />

              {/* Name */}
              <div className="flex flex-col gap-2">
                <Label htmlFor="asset-name" className="text-xs">
                  Asset name
                </Label>
                <Input
                  id="asset-name"
                  value={selected.name}
                  onChange={(e) => updateSelected({ name: e.target.value })}
                  placeholder="Asset name"
                />
              </div>

              {/* Demand priority */}
              <div className="flex flex-col gap-2">
                <Label className="text-xs">Demand priority</Label>
                <div className="grid grid-cols-3 gap-2">
                  {(["high", "normal", "low"] as DemandPriority[]).map((p) => {
                    const active = selected.demandPriority === p
                    return (
                      <button
                        key={p}
                        type="button"
                        onClick={() => updateSelected({ demandPriority: p })}
                        className={cn(
                          "flex items-center justify-center gap-1.5 rounded-md border px-2 py-1.5 text-xs font-medium transition-colors",
                          active
                            ? "border-primary bg-primary/5 text-foreground"
                            : "border-border bg-card text-muted-foreground hover:bg-accent",
                        )}
                      >
                        <span
                          className={cn(
                            "size-2 rounded-full",
                            PRIORITY_META[p].dot,
                          )}
                        />
                        {PRIORITY_META[p].label}
                      </button>
                    )
                  })}
                </div>
              </div>

              <Separator />

              {/* Meta */}
              <div className="flex flex-col gap-2 rounded-md border border-border bg-muted/40 p-3">
                <div className="flex items-center justify-between text-xs">
                  <span className="text-muted-foreground">Location code</span>
                  <span className="font-mono font-medium text-foreground">
                    {selected.locationCode}
                  </span>
                </div>
                <div className="flex items-center justify-between text-xs">
                  <span className="text-muted-foreground">Priority</span>
                  <Badge
                    variant="outline"
                    className={cn(
                      "text-[10px]",
                      PRIORITY_META[selected.demandPriority].badge,
                    )}
                  >
                    {PRIORITY_META[selected.demandPriority].label}
                  </Badge>
                </div>
              </div>
            </div>

            <div className="border-t border-border p-4">
              <Button
                variant="outline"
                onClick={deleteSelected}
                className="w-full text-destructive hover:bg-destructive/5 hover:text-destructive"
              >
                <Trash2 data-icon="inline-start" />
                Delete asset
              </Button>
            </div>
          </aside>
        ) : (
          <aside className="flex w-72 shrink-0 flex-col border-l border-border bg-background">
            <div className="border-b border-border px-4 py-3">
              <h2 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                Inspector
              </h2>
            </div>
            <div className="flex flex-1 flex-col items-center justify-center gap-2 p-6 text-center">
              <div className="flex size-10 items-center justify-center rounded-md border border-dashed border-border text-muted-foreground">
                <Info className="size-4" />
              </div>
              <p className="text-sm font-medium text-foreground">
                No asset selected
              </p>
              <p className="text-pretty text-xs text-muted-foreground">
                Select an item on the floor to edit its name, priority, and
                location.
              </p>
            </div>
          </aside>
        )}
      </div>
    </div>
  )
}
