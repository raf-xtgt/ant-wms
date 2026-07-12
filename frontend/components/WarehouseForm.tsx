"use client";

import { useEffect, useState } from "react";
import { Save, X, Warehouse, FileText } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import type { WarehouseResponse } from "@/lib/api/model";

interface WarehouseFormProps {
  initialWarehouse: WarehouseResponse | null;
  onSave: (data: { name: string; address: string | null }) => Promise<void>;
  onCancel: () => void;
}

export default function WarehouseForm({
  initialWarehouse,
  onSave,
  onCancel,
}: WarehouseFormProps) {
  const [name, setName] = useState("");
  const [address, setAddress] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (initialWarehouse) {
      setName(initialWarehouse.name);
      setAddress(initialWarehouse.address || "");
    } else {
      setName("");
      setAddress("");
    }
    setError(null);
  }, [initialWarehouse]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) {
      setError("Warehouse Name is required");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      await onSave({
        name: name.trim(),
        address: address.trim() || null,
      });
    } catch (err: any) {
      console.error(err);
      setError(err.message || "Failed to save warehouse");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex h-full w-full flex-col justify-center items-center p-6 bg-neutral-950/40">
      <div className="w-full max-w-lg p-8 rounded-xl border border-border bg-card shadow-2xl relative">
        {/* Title */}
        <div className="flex items-center gap-3 mb-6">
          <div className="flex size-10 items-center justify-center rounded-lg bg-primary/10 text-primary">
            <Warehouse className="size-5" />
          </div>
          <div>
            <h2 className="text-lg font-bold tracking-tight">
              {initialWarehouse ? "Edit Warehouse" : "Create Warehouse"}
            </h2>
            <p className="text-xs text-muted-foreground">
              Define the physical location context for layout floors.
            </p>
          </div>
        </div>

        {/* Form */}
        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="wh-name" className="text-xs font-semibold text-neutral-300">
              Warehouse Name
            </Label>
            <Input
              id="wh-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Seattle North Distribution"
              className="h-10 text-sm focus-visible:ring-1"
              disabled={submitting}
              autoFocus
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="wh-address" className="text-xs font-semibold text-neutral-300">
              Address (Optional)
            </Label>
            <textarea
              id="wh-address"
              value={address}
              onChange={(e) => setAddress(e.target.value)}
              placeholder="e.g. 104 Logistics Ave, Seattle, WA 98101"
              rows={3}
              className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-neutral-100 placeholder:text-muted-foreground focus-visible:outline-hidden focus-visible:ring-1 focus-visible:ring-ring disabled:opacity-50 resize-none"
              disabled={submitting}
            />
          </div>

          {error && (
            <div className="p-3 rounded border border-red-500/20 bg-red-500/10 text-red-400 text-xs font-medium">
              {error}
            </div>
          )}

          {/* Action Buttons */}
          <div className="flex items-center justify-end gap-2 pt-4 border-t border-border">
            <Button
              type="button"
              variant="outline"
              onClick={onCancel}
              className="h-9 px-4 text-xs font-semibold"
              disabled={submitting}
            >
              <X className="size-3.5 mr-1.5" /> Cancel
            </Button>
            <Button
              type="submit"
              className="h-9 px-4 text-xs font-semibold bg-primary text-primary-foreground hover:bg-primary/95"
              disabled={submitting}
            >
              <Save className="size-3.5 mr-1.5" /> Save Warehouse
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
