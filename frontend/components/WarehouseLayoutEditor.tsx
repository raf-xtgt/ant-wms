"use client"

import { useCallback, useMemo, useRef, useState, useEffect } from "react"
import {
  Save,
  Trash2,
  QrCode,
  Rows3,
  Boxes,
  Package,
  Container,
  Archive,
  Inbox,
  LayoutGrid,
  Warehouse,
  PackageCheck,
  ShieldAlert,
  Repeat,
  Send,
  SquareDashed,
  Layers,
  MousePointer2,
  X,
  PanelLeftOpen,
  PanelLeftClose,
  PanelRightOpen,
  PanelRightClose,
} from "lucide-react"
import { cn } from "@/lib/utils"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Badge } from "@/components/ui/badge"
import { Separator } from "@/components/ui/separator"
import { ScrollArea } from "@/components/ui/scroll-area"
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from "@/components/ui/accordion"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { whLayoutNodeService } from "@/lib/api/service/app_nwms_wh_layout_node_service"
import type { WhLayoutNodeSync } from "@/lib/api/model"


/* -------------------------------------------------------------------------- */
/*  Types                                                                     */
/* -------------------------------------------------------------------------- */

type StorageType = "rack" | "shelf" | "pallet" | "container" | "box" | "bin"
type ZoneType =
  | "receiving"
  | "staging"
  | "static-storage"
  | "packing-station"
  | "quarantine"
  | "dynamic-storage"
  | "shipping"
  | "custom"
type EntityType = StorageType | ZoneType

interface FloorEntity {
  id: string
  category: "storage" | "zone"
  type: EntityType
  name: string
  x: number // grid unit x (1 unit = 20px)
  y: number // grid unit y
  w: number // width in grid units
  h: number // height in grid units
  // RASB hierarchy metadata
  row?: string
  aisle?: string
  shelvesCount?: number
  binsPerShelf?: number
  runningNumber?: string
  generatedCodes?: string[]
}

type FlowPreset = "empty" | "u-shaped" | "i-shaped" | "l-shaped"

/* -------------------------------------------------------------------------- */
/*  Static config                                                             */
/* -------------------------------------------------------------------------- */

const GRID = 20 // px per grid unit
const CANVAS_W = 60 // units
const CANVAS_H = 40 // units

type PaletteItem = {
  type: EntityType
  label: string
  icon: React.ComponentType<{ className?: string }>
  w: number
  h: number
  shelvesCount?: number
  binsPerShelf?: number
}

const STORAGE_ITEMS: PaletteItem[] = [
  { type: "rack", label: "Rack", icon: Rows3, w: 8, h: 3, shelvesCount: 4, binsPerShelf: 3 },
  { type: "shelf", label: "Shelf", icon: Layers, w: 6, h: 2, shelvesCount: 3, binsPerShelf: 2 },
  { type: "pallet", label: "Pallet", icon: Boxes, w: 3, h: 3, shelvesCount: 1, binsPerShelf: 1 },
  { type: "container", label: "Container", icon: Container, w: 4, h: 4, shelvesCount: 2, binsPerShelf: 2 },
  { type: "box", label: "Box", icon: Package, w: 2, h: 2, shelvesCount: 1, binsPerShelf: 1 },
  { type: "bin", label: "Bin", icon: Archive, w: 2, h: 1, shelvesCount: 1, binsPerShelf: 1 },
]

const ZONE_ITEMS: PaletteItem[] = [
  { type: "receiving", label: "Receiving", icon: Inbox, w: 14, h: 8 },
  { type: "staging", label: "Staging", icon: LayoutGrid, w: 10, h: 7 },
  { type: "static-storage", label: "Static Storage", icon: Warehouse, w: 16, h: 10 },
  { type: "packing-station", label: "Packing Stations", icon: PackageCheck, w: 8, h: 6 },
  { type: "quarantine", label: "Quarantine Zone", icon: ShieldAlert, w: 8, h: 6 },
  { type: "dynamic-storage", label: "Dynamic Storage", icon: Repeat, w: 14, h: 8 },
  { type: "shipping", label: "Shipping", icon: Send, w: 14, h: 8 },
  { type: "custom", label: "Custom Area", icon: SquareDashed, w: 10, h: 8 },
]

const PALETTE_BY_TYPE: Record<EntityType, PaletteItem> = [
  ...STORAGE_ITEMS,
  ...ZONE_ITEMS,
].reduce(
  (acc, item) => {
    acc[item.type] = item
    return acc
  },
  {} as Record<EntityType, PaletteItem>,
)

// Zone visual treatment: translucent fill + solid border (light-mode friendly).
const ZONE_STYLES: Record<
  ZoneType,
  { fill: string; border: string; text: string }
> = {
  receiving: { fill: "rgba(22,163,74,0.10)", border: "rgba(22,163,74,0.55)", text: "#15803d" },
  staging: { fill: "rgba(217,119,6,0.10)", border: "rgba(217,119,6,0.55)", text: "#b45309" },
  "static-storage": { fill: "rgba(71,85,105,0.10)", border: "rgba(71,85,105,0.50)", text: "#475569" },
  "packing-station": { fill: "rgba(37,99,235,0.10)", border: "rgba(37,99,235,0.55)", text: "#1d4ed8" },
  quarantine: { fill: "rgba(220,38,38,0.10)", border: "rgba(220,38,38,0.55)", text: "#b91c1c" },
  "dynamic-storage": { fill: "rgba(13,148,136,0.10)", border: "rgba(13,148,136,0.55)", text: "#0f766e" },
  shipping: { fill: "rgba(79,70,229,0.10)", border: "rgba(79,70,229,0.55)", text: "#4338ca" },
  custom: { fill: "rgba(100,116,139,0.10)", border: "rgba(100,116,139,0.45)", text: "#475569" },
}

const FLOW_LABELS: Record<FlowPreset, string> = {
  empty: "Empty Floor",
  "u-shaped": "U-Shaped Flow",
  "i-shaped": "I-Shaped Flow (Through-Flow)",
  "l-shaped": "L-Shaped Flow",
}

/* -------------------------------------------------------------------------- */
/*  Helpers                                                                   */
/* -------------------------------------------------------------------------- */

let idCounter = 0
function makeId(type: EntityType) {
  idCounter += 1
  return `${type}-${Date.now().toString(36)}-${idCounter}`
}

function typeLabel(type: EntityType) {
  return PALETTE_BY_TYPE[type]?.label ?? type
}

function clamp(v: number, min: number, max: number) {
  return Math.max(min, Math.min(max, v))
}

function pad(n: number) {
  return String(n).padStart(2, "0")
}

let presetCounter = 0
function entity(
  category: "storage" | "zone",
  type: EntityType,
  x: number,
  y: number,
  overrides: Partial<FloorEntity> = {},
): FloorEntity {
  const base = PALETTE_BY_TYPE[type]
  presetCounter += 1
  return {
    id: `${type}-preset-${presetCounter}`,
    category,
    type,
    name: `${base.label} ${presetCounter}`,
    x,
    y,
    w: base.w,
    h: base.h,
    row: category === "storage" ? "A" : undefined,
    aisle: category === "storage" ? "01" : undefined,
    shelvesCount: base.shelvesCount,
    binsPerShelf: base.binsPerShelf,
    ...overrides,
  }
}

/* -------------------------------------------------------------------------- */
/*  Preset blueprints                                                         */
/* -------------------------------------------------------------------------- */

function buildPreset(preset: FlowPreset): FloorEntity[] {
  presetCounter = 0
  if (preset === "empty") return []

  if (preset === "u-shaped") {
    return [
      // Receiving & Shipping side-by-side on the bottom wall
      entity("zone", "receiving", 2, 30, { name: "Receiving" }),
      entity("zone", "shipping", 44, 30, { name: "Shipping" }),
      // Staging adjacent above each dock
      entity("zone", "staging", 3, 21, { name: "Inbound Staging" }),
      entity("zone", "staging", 45, 21, { name: "Outbound Staging" }),
      // Storage racks filling the center/back
      entity("storage", "rack", 20, 4, { name: "Rack A1", row: "A", aisle: "01" }),
      entity("storage", "rack", 20, 9, { name: "Rack A2", row: "A", aisle: "02" }),
      entity("storage", "rack", 20, 14, { name: "Rack B1", row: "B", aisle: "01" }),
      entity("storage", "rack", 32, 4, { name: "Rack C1", row: "C", aisle: "01" }),
      entity("storage", "rack", 32, 9, { name: "Rack C2", row: "C", aisle: "02" }),
      entity("storage", "rack", 32, 14, { name: "Rack D1", row: "D", aisle: "01" }),
    ]
  }

  if (preset === "i-shaped") {
    return [
      // Receiving along the top wall, Shipping along the bottom wall — goods
      // travel straight through the center aisle from one to the other.
      entity("zone", "receiving", 23, 1, { name: "Receiving" }),
      entity("zone", "shipping", 23, 31, { name: "Shipping" }),
      // Packing stations sit right before the shipping wall.
      entity("zone", "packing-station", 26, 24, { name: "Packing Stations" }),

      // Rack columns flanking the center aisle, three deep on each side.
      entity("storage", "rack", 8, 10, { name: "Rack A1", row: "A", aisle: "01" }),
      entity("storage", "rack", 8, 15, { name: "Rack A2", row: "A", aisle: "02" }),
      entity("storage", "rack", 8, 20, { name: "Rack B1", row: "B", aisle: "01" }),
      entity("storage", "rack", 44, 10, { name: "Rack C1", row: "C", aisle: "01" }),
      entity("storage", "rack", 44, 15, { name: "Rack C2", row: "C", aisle: "02" }),
      entity("storage", "rack", 44, 20, { name: "Rack B2", row: "B", aisle: "02" }),

      // Center aisle: pallets — shelves — shelves — pallets, top to bottom.
      entity("storage", "pallet", 21, 10, { name: "Pallet 1", row: "P", aisle: "01" }),
      entity("storage", "pallet", 25, 10, { name: "Pallet 2", row: "P", aisle: "02" }),
      entity("storage", "pallet", 29, 10, { name: "Pallet 3", row: "P", aisle: "03" }),
      entity("storage", "shelf", 20, 14, { name: "Shelf 1", row: "S", aisle: "01" }),
      entity("storage", "shelf", 30, 14, { name: "Shelf 2", row: "S", aisle: "02" }),
      entity("storage", "shelf", 20, 17, { name: "Shelf 3", row: "S", aisle: "03" }),
      entity("storage", "shelf", 30, 17, { name: "Shelf 4", row: "S", aisle: "04" }),
      entity("storage", "pallet", 21, 20, { name: "Pallet 4", row: "P", aisle: "04" }),
      entity("storage", "pallet", 25, 20, { name: "Pallet 5", row: "P", aisle: "05" }),
      entity("storage", "pallet", 29, 20, { name: "Pallet 6", row: "P", aisle: "06" }),
    ]
  }

  // l-shaped: Receiving on the left wall, Shipping on the bottom wall
  return [
    entity("zone", "receiving", 2, 4, { name: "Receiving" }),
    entity("zone", "shipping", 40, 30, { name: "Shipping" }),
    entity("zone", "staging", 2, 14, { name: "Staging" }),
    entity("storage", "rack", 20, 4, { name: "Rack A1", row: "A", aisle: "01" }),
    entity("storage", "rack", 30, 4, { name: "Rack B1", row: "B", aisle: "01" }),
    entity("storage", "rack", 20, 9, { name: "Rack A2", row: "A", aisle: "02" }),
    entity("storage", "rack", 30, 9, { name: "Rack B2", row: "B", aisle: "02" }),
    entity("storage", "rack", 20, 20, { name: "Rack C1", row: "C", aisle: "01" }),
    entity("storage", "rack", 30, 20, { name: "Rack C2", row: "C", aisle: "02" }),
  ]
}

/* -------------------------------------------------------------------------- */
/*  Palette (draggable) item                                                  */
/* -------------------------------------------------------------------------- */

function PaletteRow({
  item,
  category,
}: {
  item: PaletteItem
  category: "storage" | "zone"
}) {
  const Icon = item.icon
  return (
    <div
      draggable
      onDragStart={(e) => {
        e.dataTransfer.setData(
          "application/x-wms-entity",
          JSON.stringify({ type: item.type, category }),
        )
        e.dataTransfer.effectAllowed = "copy"
      }}
      className="flex cursor-grab flex-col items-center justify-center gap-1 rounded-md border border-border bg-card p-2 text-card-foreground transition-colors hover:border-primary/40 hover:bg-accent active:cursor-grabbing"
    >
      <span className="flex size-7 shrink-0 items-center justify-center rounded-md bg-muted text-muted-foreground">
        <Icon className="size-4" />
      </span>
      <span className="text-[10px] font-medium leading-tight text-center truncate w-full">{item.label}</span>
      <span className="text-[9px] text-muted-foreground">
        {item.w}×{item.h}
      </span>
    </div>
  )
}

/* -------------------------------------------------------------------------- */
/*  Canvas entity                                                             */
/* -------------------------------------------------------------------------- */

function EntityBlock({
  ent,
  selected,
  onPointerDown,
}: {
  ent: FloorEntity
  selected: boolean
  onPointerDown: (e: React.PointerEvent, ent: FloorEntity) => void
}) {
  const style: React.CSSProperties = {
    left: ent.x * GRID,
    top: ent.y * GRID,
    width: ent.w * GRID,
    height: ent.h * GRID,
  }

  if (ent.category === "zone") {
    const z = ZONE_STYLES[ent.type as ZoneType]
    return (
      <div
        role="button"
        tabIndex={0}
        aria-label={`${ent.name} zone`}
        onPointerDown={(e) => onPointerDown(e, ent)}
        style={{
          ...style,
          backgroundColor: z.fill,
          borderColor: selected ? "var(--color-primary)" : z.border,
          zIndex: selected ? 30 : 5,
        }}
        className={cn(
          "absolute cursor-move touch-none select-none rounded-md border-2 border-dashed",
          selected && "ring-2 ring-primary ring-offset-1 ring-offset-background",
        )}
      >
        <span
          className="pointer-events-none absolute left-1.5 top-1 text-[10px] font-semibold uppercase tracking-wide"
          style={{ color: z.text }}
        >
          {ent.name}
        </span>
      </div>
    )
  }

  // storage
  const shelves = Math.max(1, ent.shelvesCount ?? 1)
  const bins = Math.max(1, ent.binsPerShelf ?? 1)
  return (
    <div
      role="button"
      tabIndex={0}
      aria-label={`${ent.name} storage`}
      onPointerDown={(e) => onPointerDown(e, ent)}
      style={{ ...style, zIndex: selected ? 30 : 15 }}
      className={cn(
        "absolute cursor-move touch-none select-none overflow-hidden rounded-[3px] border bg-card shadow-sm transition-shadow",
        selected
          ? "border-primary ring-2 ring-primary ring-offset-1 ring-offset-background"
          : "border-slate-400 hover:border-slate-500",
      )}
    >
      {/* interior RASB dividers: shelves = columns, bins = rows */}
      <div
        className="pointer-events-none absolute inset-0 grid"
        style={{
          gridTemplateColumns: `repeat(${shelves}, 1fr)`,
          gridTemplateRows: `repeat(${bins}, 1fr)`,
        }}
      >
        {Array.from({ length: shelves * bins }).map((_, i) => (
          <div key={i} className="border-[0.5px] border-slate-300/70" />
        ))}
      </div>
      <span className="pointer-events-none absolute left-1 top-0.5 text-[9px] font-semibold leading-none text-slate-600">
        {ent.name}
      </span>
    </div>
  )
}

/* -------------------------------------------------------------------------- */
/*  Main component                                                            */
/* -------------------------------------------------------------------------- */

interface WarehouseLayoutEditorProps {
  floorGuid: string;
  warehouseGuid: string;
  onClose?: () => void;
}

export default function WarehouseLayoutEditor({
  floorGuid,
  warehouseGuid,
  onClose,
}: WarehouseLayoutEditorProps) {
  const [entities, setEntities] = useState<FloorEntity[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [isSaved, setIsSaved] = useState(false)
  const [preset, setPreset] = useState<FlowPreset>("empty")
  // Set while a template is picked from the dropdown but not yet confirmed —
  // applying one replaces every entity currently on the floor, which during
  // repeat testing is easy to trigger by accident while just browsing options.
  const [pendingPreset, setPendingPreset] = useState<FlowPreset | null>(null)
  const [loading, setLoading] = useState(false)
  const [assetLibraryOpen, setAssetLibraryOpen] = useState(true)
  const [inspectorOpen, setInspectorOpen] = useState(true)

  useEffect(() => {
    async function loadLayout() {
      if (!floorGuid) return;
      try {
        setLoading(true);
        const nodes = await whLayoutNodeService.list({ floor_guid: floorGuid });
        if (nodes.length > 0) {
          setEntities(
            nodes.map((n) => ({
              id: n.guid,
              category: n.category as "storage" | "zone",
              type: n.type as EntityType,
              name: n.name,
              x: n.x,
              y: n.y,
              w: n.w,
              h: n.h,
              row: n.row_code || undefined,
              aisle: n.aisle_code || undefined,
              shelvesCount: n.shelves_count || undefined,
              binsPerShelf: n.bins_per_shelf || undefined,
              runningNumber: n.running_number || undefined,
            }))
          );
          setIsSaved(true);
          setPreset("empty");
        } else {
          setEntities([]);
          setIsSaved(false);
          setPreset("empty");
        }
      } catch (err) {
        console.error("Failed to load floor layout nodes", err);
      } finally {
        setLoading(false);
      }
    }
    loadLayout();
  }, [floorGuid]);

  const canvasRef = useRef<HTMLDivElement>(null)
  const dragState = useRef<{
    id: string
    pointerId: number
    offsetX: number // px within entity
    offsetY: number
    moved: boolean
  } | null>(null)

  const selected = useMemo(
    () => entities.find((e) => e.id === selectedId) ?? null,
    [entities, selectedId],
  )

  const markUnsaved = useCallback(() => {
    setIsSaved(false)
    setEntities((prev) =>
      prev.some((e) => e.generatedCodes?.length)
        ? prev.map((e) => (e.generatedCodes ? { ...e, generatedCodes: undefined } : e))
        : prev,
    )
  }, [])

  /* ----- add via drag-and-drop from palette ----- */
  const handleDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault()
    const raw = e.dataTransfer.getData("application/x-wms-entity")
    if (!raw || !canvasRef.current) return
    let parsed: { type: EntityType; category: "storage" | "zone" }
    try {
      parsed = JSON.parse(raw)
    } catch {
      return
    }
    const base = PALETTE_BY_TYPE[parsed.type]
    const rect = canvasRef.current.getBoundingClientRect()
    const scrollLeft = canvasRef.current.scrollLeft
    const scrollTop = canvasRef.current.scrollTop
    const px = e.clientX - rect.left + scrollLeft
    const py = e.clientY - rect.top + scrollTop
    // snap top-left to nearest grid crosshair, centering the drop point
    const gx = clamp(Math.round(px / GRID - base.w / 2), 0, CANVAS_W - base.w)
    const gy = clamp(Math.round(py / GRID - base.h / 2), 0, CANVAS_H - base.h)

    const newEnt: FloorEntity = {
      id: makeId(parsed.type),
      category: parsed.category,
      type: parsed.type,
      name: base.label,
      x: gx,
      y: gy,
      w: base.w,
      h: base.h,
      row: parsed.category === "storage" ? "A" : undefined,
      aisle: parsed.category === "storage" ? "01" : undefined,
      shelvesCount: base.shelvesCount,
      binsPerShelf: base.binsPerShelf,
    }
    setEntities((prev) => [...prev, newEnt])
    setSelectedId(newEnt.id)
    setIsSaved(false)
  }, [])

  /* ----- move existing entity via pointer events ----- */
  const handleEntityPointerDown = useCallback(
    (e: React.PointerEvent, ent: FloorEntity) => {
      e.stopPropagation()
      setSelectedId(ent.id)
      const target = e.currentTarget as HTMLElement
      target.setPointerCapture(e.pointerId)
      const rect = target.getBoundingClientRect()
      dragState.current = {
        id: ent.id,
        pointerId: e.pointerId,
        offsetX: e.clientX - rect.left,
        offsetY: e.clientY - rect.top,
        moved: false,
      }
    },
    [],
  )

  const handleEntityPointerMove = useCallback((e: React.PointerEvent) => {
    const drag = dragState.current
    if (!drag || drag.pointerId !== e.pointerId || !canvasRef.current) return
    const rect = canvasRef.current.getBoundingClientRect()
    const scrollLeft = canvasRef.current.scrollLeft
    const scrollTop = canvasRef.current.scrollTop
    const px = e.clientX - rect.left + scrollLeft - drag.offsetX
    const py = e.clientY - rect.top + scrollTop - drag.offsetY
    setEntities((prev) => {
      let changed = false
      const next = prev.map((ent) => {
        if (ent.id !== drag.id) return ent
        const gx = clamp(Math.round(px / GRID), 0, CANVAS_W - ent.w)
        const gy = clamp(Math.round(py / GRID), 0, CANVAS_H - ent.h)
        if (gx === ent.x && gy === ent.y) return ent
        changed = true
        return { ...ent, x: gx, y: gy }
      })
      if (changed && dragState.current) dragState.current.moved = true
      return changed ? next : prev
    })
  }, [])

  const handleEntityPointerUp = useCallback(
    (e: React.PointerEvent) => {
      const drag = dragState.current
      if (!drag || drag.pointerId !== e.pointerId) return
      const didMove = drag.moved
      dragState.current = null
      if (didMove) markUnsaved()
    },
    [markUnsaved],
  )

  /* ----- inspector edits ----- */
  const updateSelected = useCallback(
    (patch: Partial<FloorEntity>) => {
      if (!selectedId) return
      setEntities((prev) =>
        prev.map((e) =>
          e.id === selectedId ? { ...e, ...patch, generatedCodes: undefined } : e,
        ),
      )
      setIsSaved(false)
    },
    [selectedId],
  )

  const deleteSelected = useCallback(() => {
    if (!selectedId) return
    setEntities((prev) => prev.filter((e) => e.id !== selectedId))
    setSelectedId(null)
    setIsSaved(false)
  }, [selectedId])

  /* ----- presets ----- */
  const applyPreset = useCallback((p: FlowPreset) => {
    setPreset(p)
    setEntities(buildPreset(p))
    setSelectedId(null)
    setIsSaved(false)
  }, [])

  // Entry point from the dropdown. Applying a template overwrites every entity
  // on the floor, so anything already there — saved or not — goes through a
  // confirmation first instead of vanishing the moment the dropdown changes.
  const requestPreset = useCallback(
    (p: FlowPreset) => {
      if (p === preset) return
      if (entities.length === 0) {
        applyPreset(p)
        return
      }
      setPendingPreset(p)
    },
    [preset, entities.length, applyPreset],
  )

  const confirmPendingPreset = useCallback(() => {
    if (pendingPreset) applyPreset(pendingPreset)
    setPendingPreset(null)
  }, [pendingPreset, applyPreset])

  /* ----- save: generate location codes and sync with backend ----- */
  const handleSave = useCallback(async () => {
    if (!floorGuid || !warehouseGuid) return

    try {
      const syncPayload: WhLayoutNodeSync = {
        floor_guid: floorGuid,
        warehouse_guid: warehouseGuid,
        nodes: entities.map((e) => ({
          category: e.category,
          type: e.type,
          name: e.name,
          x: e.x,
          y: e.y,
          w: e.w,
          h: e.h,
          row_code: e.row || null,
          aisle_code: e.aisle || null,
          shelves_count: e.shelvesCount || null,
          bins_per_shelf: e.binsPerShelf || null,
        })),
      }

      const savedNodes = await whLayoutNodeService.sync(syncPayload)

      // Rebuild entities from server response (includes running_number)
      const updatedEntities: FloorEntity[] = savedNodes.map((n) => {
        const runningNumber = n.running_number || ""
        const category = n.category as "storage" | "zone"
        let generatedCodes: string[] | undefined

        if (category === "storage") {
          const row = n.row_code?.trim() || "A"
          const aisle = n.aisle_code?.trim() || "01"
          const shelves = Math.max(1, n.shelves_count ?? 1)
          const bins = Math.max(1, n.bins_per_shelf ?? 1)
          const codes: string[] = []
          for (let s = 1; s <= shelves; s++) {
            for (let b = 1; b <= bins; b++) {
              codes.push(`${row}-${aisle}-${pad(s)}-${pad(b)}-${runningNumber}-*`)
            }
          }
          generatedCodes = codes
        }

        return {
          id: n.guid,
          category,
          type: n.type as EntityType,
          name: n.name,
          x: n.x,
          y: n.y,
          w: n.w,
          h: n.h,
          row: n.row_code || undefined,
          aisle: n.aisle_code || undefined,
          shelvesCount: n.shelves_count || undefined,
          binsPerShelf: n.bins_per_shelf || undefined,
          runningNumber: runningNumber || undefined,
          generatedCodes,
        }
      })

      setEntities(updatedEntities)
      setIsSaved(true)
    } catch (err) {
      console.error("Failed to sync layout nodes", err)
      alert("Failed to save layout layout nodes to the backend.")
    }
  }, [floorGuid, warehouseGuid, entities])


  const storageCount = entities.filter((e) => e.category === "storage").length
  const zoneCount = entities.length - storageCount
  const totalBins = entities.reduce(
    (sum, e) =>
      e.category === "storage"
        ? sum + Math.max(1, e.shelvesCount ?? 1) * Math.max(1, e.binsPerShelf ?? 1)
        : sum,
    0,
  )

  if (loading) {
    return (
      <div className="flex h-full w-full items-center justify-center bg-neutral-950 text-sm text-neutral-400">
        Loading layout nodes...
      </div>
    )
  }

  return (
    <div className="flex h-full min-h-0 w-full flex-col bg-background">
      {/* ---------------------------------------------------------------- */}
      {/* Header bar                                                        */}
      {/* ---------------------------------------------------------------- */}
      <header className="flex h-14 shrink-0 items-center gap-3 border-b border-border bg-card px-4">
        {onClose && (
          <Button variant="ghost" size="icon" className="size-8 mr-1 text-muted-foreground hover:text-foreground" onClick={onClose}>
            <X className="size-4" />
          </Button>
        )}
        <div className="flex min-w-0 items-center gap-2.5">
          <h1 className="truncate text-sm font-semibold text-foreground">
            Warehouse Floor Designer
          </h1>
          <Badge
            variant={isSaved ? "default" : "secondary"}
            className={cn(
              "gap-1",
              isSaved ? "bg-emerald-600 text-white hover:bg-emerald-600" : "",
            )}
          >
            <span
              className={cn(
                "size-1.5 rounded-full",
                isSaved ? "bg-white" : "bg-amber-500",
              )}
            />
            {isSaved ? "Saved" : "Unsaved changes"}
          </Badge>
        </div>

        <div className="ml-auto flex items-center gap-2">
          <Select value={preset} onValueChange={(v) => requestPreset(v as FlowPreset)}>
            <SelectTrigger className="h-9 w-[220px]" aria-label="Layout template preset">
              <SelectValue placeholder="Select template" />
            </SelectTrigger>
            <SelectContent>
              <SelectGroup>
                {(Object.keys(FLOW_LABELS) as FlowPreset[]).map((p) => (
                  <SelectItem key={p} value={p}>
                    {FLOW_LABELS[p]}
                  </SelectItem>
                ))}
              </SelectGroup>
            </SelectContent>
          </Select>

          <Button onClick={handleSave} disabled={isSaved} className="h-9">
            <Save data-icon="inline-start" />
            Save Layout
          </Button>
        </div>
      </header>

      {/* ---------------------------------------------------------------- */}
      {/* Body: left sidebar / canvas / inspector                           */}
      {/* ---------------------------------------------------------------- */}
      <div className="flex min-h-0 flex-1">
        {/* Left utility sidebar — collapsible */}
        <aside
          className={cn(
            "flex shrink-0 flex-col border-r border-border bg-card transition-[width] duration-200 ease-in-out overflow-hidden",
            assetLibraryOpen ? "w-52" : "w-0 border-r-0"
          )}
        >
          <div className="flex w-52 min-w-[13rem] h-full flex-col min-h-0">
            <div className="flex h-10 shrink-0 items-center justify-between border-b border-border px-3 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              <span>Asset Library</span>
              <Button
                variant="ghost"
                size="icon"
                className="size-6 text-muted-foreground hover:text-foreground"
                onClick={() => setAssetLibraryOpen(false)}
                title="Collapse Asset Library"
              >
                <PanelLeftClose className="size-3.5" />
              </Button>
            </div>
            <div className="flex-1 min-h-0 overflow-y-auto">
              <Accordion
                type="multiple"
                defaultValue={["storage", "zones"]}
                className="px-2 py-1"
              >
                <AccordionItem value="storage" className="border-b-0">
                  <AccordionTrigger className="px-2 text-sm hover:no-underline">
                    Storage Mediums
                  </AccordionTrigger>
                  <AccordionContent className="pb-2">
                    <div className="grid grid-cols-2 gap-1.5">
                      {STORAGE_ITEMS.map((item) => (
                        <PaletteRow key={item.type} item={item} category="storage" />
                      ))}
                    </div>
                  </AccordionContent>
                </AccordionItem>

                <AccordionItem value="zones" className="border-b-0">
                  <AccordionTrigger className="px-2 text-sm hover:no-underline">
                    Warehouse Zones
                  </AccordionTrigger>
                  <AccordionContent className="pb-2">
                    <div className="grid grid-cols-2 gap-1.5">
                      {ZONE_ITEMS.map((item) => (
                        <PaletteRow key={item.type} item={item} category="zone" />
                      ))}
                    </div>
                  </AccordionContent>
                </AccordionItem>
              </Accordion>
            </div>
            <div className="shrink-0 border-t border-border p-3 text-xs text-muted-foreground">
              <div className="flex items-center gap-1.5">
                <MousePointer2 className="size-3.5" />
                Drag items onto the floor
              </div>
            </div>
          </div>
        </aside>

        {/* Central grid canvas */}
        <div className="relative flex min-w-0 flex-1 flex-col bg-muted/40">
          {/* Toggle buttons for collapsed panels */}
          {!assetLibraryOpen && (
            <Button
              variant="ghost"
              size="icon"
              className="absolute top-2 left-2 z-20 size-7 text-muted-foreground hover:text-foreground"
              onClick={() => setAssetLibraryOpen(true)}
              title="Show Asset Library"
            >
              <PanelLeftOpen className="size-4" />
            </Button>
          )}
          {!inspectorOpen && (
            <Button
              variant="ghost"
              size="icon"
              className="absolute top-2 right-2 z-20 size-7 text-muted-foreground hover:text-foreground"
              onClick={() => setInspectorOpen(true)}
              title="Show Inspector"
            >
              <PanelRightOpen className="size-4" />
            </Button>
          )}

          <div
            ref={canvasRef}
            onDragOver={(e) => {
              e.preventDefault()
              e.dataTransfer.dropEffect = "copy"
            }}
            onDrop={handleDrop}
            onPointerMove={handleEntityPointerMove}
            onPointerUp={handleEntityPointerUp}
            onPointerDown={() => setSelectedId(null)}
            className="relative flex-1 overflow-auto"
          >
            <div
              className="relative"
              style={{
                width: CANVAS_W * GRID,
                height: CANVAS_H * GRID,
                margin: 24,
                backgroundColor: "#ffffff",
                backgroundImage:
                  "linear-gradient(to right, #e2e8f0 1px, transparent 1px), linear-gradient(to bottom, #e2e8f0 1px, transparent 1px)",
                backgroundSize: `${GRID}px ${GRID}px`,
                boxShadow: "0 0 0 1px #cbd5e1",
              }}
            >
              {entities.map((ent) => (
                <EntityBlock
                  key={ent.id}
                  ent={ent}
                  selected={ent.id === selectedId}
                  onPointerDown={handleEntityPointerDown}
                />
              ))}
            </div>
          </div>

          {/* Status strip */}
          <div className="flex h-8 shrink-0 items-center gap-4 border-t border-border bg-card px-4 text-xs text-muted-foreground">
            <span>{storageCount} storage</span>
            <span>{zoneCount} zones</span>
            <span>{totalBins} bin locations</span>
            <span className="ml-auto">
              Grid: 20px · {CANVAS_W}×{CANVAS_H} units
            </span>
          </div>
        </div>

        {/* Right inspector tray — collapsible */}
        <aside
          className={cn(
            "flex shrink-0 flex-col border-l border-border bg-card transition-[width] duration-200 ease-in-out overflow-hidden",
            inspectorOpen ? "w-72" : "w-0 border-l-0"
          )}
        >
          <div className="flex w-72 min-w-[18rem] h-full flex-col">
            <div className="flex h-10 shrink-0 items-center justify-between border-b border-border px-4 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              <span>Inspector</span>
              <Button
                variant="ghost"
                size="icon"
                className="size-6 text-muted-foreground hover:text-foreground"
                onClick={() => setInspectorOpen(false)}
                title="Collapse Inspector"
              >
                <PanelRightClose className="size-3.5" />
              </Button>
            </div>
            {selected ? (
              <Inspector
                key={selected.id}
                ent={selected}
                isSaved={isSaved}
                onChange={updateSelected}
                onDelete={deleteSelected}
              />
            ) : (
              <div className="flex flex-1 flex-col items-center justify-center gap-2 p-6 text-center">
                <span className="flex size-10 items-center justify-center rounded-md bg-muted text-muted-foreground">
                  <MousePointer2 className="size-5" />
                </span>
                <p className="text-sm font-medium text-foreground">No selection</p>
                <p className="text-xs text-muted-foreground">
                  Select an asset or zone on the floor to edit its properties.
                </p>
              </div>
            )}
          </div>
        </aside>
      </div>

      <Dialog open={pendingPreset !== null} onOpenChange={(next) => !next && setPendingPreset(null)}>
        <DialogContent className="max-w-sm">
          <DialogHeader>
            <DialogTitle>Replace the current layout?</DialogTitle>
            <DialogDescription>
              {pendingPreset &&
                `Applying "${FLOW_LABELS[pendingPreset]}" replaces all ${entities.length} item${entities.length === 1 ? "" : "s"} on the floor right now. `}
              {isSaved
                ? "Nothing is lost from what's already saved until you hit Save Layout again — but anything you've moved or added since then goes away."
                : "These changes aren't saved yet, so they can't be recovered after this."}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" size="sm" onClick={() => setPendingPreset(null)}>
              Cancel
            </Button>
            <Button size="sm" onClick={confirmPendingPreset}>
              Replace Layout
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}

/* -------------------------------------------------------------------------- */
/*  Inspector tray                                                            */
/* -------------------------------------------------------------------------- */

function Inspector({
  ent,
  isSaved,
  onChange,
  onDelete,
}: {
  ent: FloorEntity
  isSaved: boolean
  onChange: (patch: Partial<FloorEntity>) => void
  onDelete: () => void
}) {
  const isStorage = ent.category === "storage"
  const binCount =
    Math.max(1, ent.shelvesCount ?? 1) * Math.max(1, ent.binsPerShelf ?? 1)

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <ScrollArea className="flex-1">
        <div className="flex flex-col gap-5 p-4">
          {/* identity */}
          <div className="flex flex-col gap-2">
            <div className="flex items-center gap-2">
              <Badge variant="outline" className="capitalize">
                {ent.category}
              </Badge>
              <span className="text-xs text-muted-foreground">
                {typeLabel(ent.type)}
              </span>
            </div>
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="ent-name">Name</Label>
              <Input
                id="ent-name"
                value={ent.name}
                onChange={(e) => onChange({ name: e.target.value })}
              />
            </div>
          </div>

          <Separator />

          {/* geometry */}
          <div className="flex flex-col gap-2">
            <Label className="text-xs uppercase tracking-wide text-muted-foreground">
              Placement (grid units)
            </Label>
            <div className="grid grid-cols-4 gap-2 text-center">
              {(["x", "y", "w", "h"] as const).map((k) => (
                <div
                  key={k}
                  className="rounded-md border border-border bg-muted/40 py-1.5"
                >
                  <div className="text-[10px] uppercase text-muted-foreground">
                    {k}
                  </div>
                  <div className="text-sm font-semibold tabular-nums text-foreground">
                    {ent[k]}
                  </div>
                </div>
              ))}
            </div>
          </div>

          {isStorage && (
            <>
              <Separator />
              <div className="flex flex-col gap-3">
                <Label className="text-xs uppercase tracking-wide text-muted-foreground">
                  RASB Hierarchy
                </Label>
                <div className="grid grid-cols-2 gap-3">
                  <div className="flex flex-col gap-1.5">
                    <Label htmlFor="ent-row" className="text-xs font-normal">
                      Row
                    </Label>
                    <Input
                      id="ent-row"
                      value={ent.row ?? ""}
                      onChange={(e) =>
                        onChange({ row: e.target.value.toUpperCase() })
                      }
                      placeholder="A"
                    />
                  </div>
                  <div className="flex flex-col gap-1.5">
                    <Label htmlFor="ent-aisle" className="text-xs font-normal">
                      Aisle
                    </Label>
                    <Input
                      id="ent-aisle"
                      value={ent.aisle ?? ""}
                      onChange={(e) => onChange({ aisle: e.target.value })}
                      placeholder="01"
                    />
                  </div>
                  <div className="flex flex-col gap-1.5">
                    <Label htmlFor="ent-shelves" className="text-xs font-normal">
                      Shelves
                    </Label>
                    <Input
                      id="ent-shelves"
                      type="number"
                      min={1}
                      max={12}
                      value={ent.shelvesCount ?? 1}
                      onChange={(e) =>
                        onChange({
                          shelvesCount: clamp(Number(e.target.value) || 1, 1, 12),
                        })
                      }
                    />
                  </div>
                  <div className="flex flex-col gap-1.5">
                    <Label htmlFor="ent-bins" className="text-xs font-normal">
                      Bins / shelf
                    </Label>
                    <Input
                      id="ent-bins"
                      type="number"
                      min={1}
                      max={12}
                      value={ent.binsPerShelf ?? 1}
                      onChange={(e) =>
                        onChange({
                          binsPerShelf: clamp(Number(e.target.value) || 1, 1, 12),
                        })
                      }
                    />
                  </div>
                </div>
                <p className="text-xs text-muted-foreground">
                  {binCount} bin location{binCount === 1 ? "" : "s"} in this unit.
                </p>
              </div>

              {/* Post-save QR phase */}
              {isSaved && ent.generatedCodes && ent.generatedCodes.length > 0 && (
                <>
                  <Separator />
                  <div className="flex flex-col gap-3">
                    <div className="flex items-center justify-between">
                      <Label className="text-xs uppercase tracking-wide text-muted-foreground">
                        Location Codes
                      </Label>
                      <Badge variant="secondary" className="gap-1">
                        <QrCode className="size-3" />
                        QR Ready
                      </Badge>
                    </div>

                    <div className="flex items-center gap-3 rounded-md border border-border bg-muted/40 p-3">
                      <div className="grid size-12 shrink-0 grid-cols-4 grid-rows-4 gap-px rounded-sm bg-slate-900 p-1">
                        {Array.from({ length: 16 }).map((_, i) => (
                          <div
                            key={i}
                            className={cn(
                              "rounded-[1px]",
                              (i * 7 + 3) % 3 === 0 ? "bg-slate-900" : "bg-white",
                            )}
                          />
                        ))}
                      </div>
                      <div className="min-w-0">
                        <p className="text-xs font-semibold text-foreground">
                          Auto-Generated QR Code
                        </p>
                        <p className="text-xs text-muted-foreground">
                          {ent.generatedCodes.length} labels ready to print
                        </p>
                      </div>
                    </div>

                    <div className="flex flex-col gap-1 rounded-md border border-border bg-background p-1">
                      {ent.generatedCodes.map((code) => (
                        <div
                          key={code}
                          className="flex items-center justify-between rounded-[3px] px-2 py-1 font-mono text-xs text-foreground hover:bg-muted"
                        >
                          <span>{code}</span>
                          <QrCode className="size-3 text-muted-foreground" />
                        </div>
                      ))}
                    </div>
                  </div>
                </>
              )}

              {!isSaved && (
                <p className="rounded-md border border-dashed border-border bg-muted/40 p-3 text-xs text-muted-foreground">
                  Save the layout to generate{" "}
                  <span className="font-mono">Row-Aisle-Shelf-Bin-NodeRN-LocRN</span> location
                  codes and printable QR labels.
                </p>
              )}
            </>
          )}
        </div>
      </ScrollArea>

      <div className="shrink-0 border-t border-border p-3">
        <Button
          variant="outline"
          onClick={onDelete}
          className="w-full text-destructive hover:bg-destructive/10 hover:text-destructive"
        >
          <Trash2 data-icon="inline-start" />
          Delete {ent.category === "zone" ? "Zone" : "Asset"}
        </Button>
      </div>
    </div>
  )
}
