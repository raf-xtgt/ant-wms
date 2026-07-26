"use client"

import { Plus, Search, Upload } from "lucide-react"
import { Input } from "@/components/ui/input"
import { Button } from "@/components/ui/button"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

interface ProductToolbarProps {
  search: string
  category: string
  categories: string[]
  onSearchChange: (value: string) => void
  onCategoryChange: (value: string) => void
  onUploadClick: () => void
  onAddClick: () => void
}

const ALL_CATEGORIES_VALUE = "__all__"

export function ProductToolbar({
  search,
  category,
  categories,
  onSearchChange,
  onCategoryChange,
  onUploadClick,
  onAddClick,
}: ProductToolbarProps) {
  return (
    <div className="flex flex-wrap items-center gap-3 border-b border-border px-6 py-3">
      <div className="relative w-64">
        <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
        <Input
          value={search}
          onChange={(e) => onSearchChange(e.target.value)}
          placeholder="Search SKU or name..."
          className="pl-8"
        />
      </div>

      <Select
        value={category || ALL_CATEGORIES_VALUE}
        onValueChange={(value) => onCategoryChange(value === ALL_CATEGORIES_VALUE ? "" : value)}
      >
        <SelectTrigger className="w-44">
          <SelectValue placeholder="Category" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value={ALL_CATEGORIES_VALUE}>All Categories</SelectItem>
          {categories.map((option) => (
            <SelectItem key={option} value={option}>
              {option}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>

      <div className="ml-auto flex items-center gap-2">
        <Button variant="outline" size="sm" onClick={onUploadClick}>
          <Upload className="size-4" />
          Upload Inventory
        </Button>
        <Button size="sm" onClick={onAddClick}>
          <Plus className="size-4" />
          Add Item
        </Button>
      </div>
    </div>
  )
}
