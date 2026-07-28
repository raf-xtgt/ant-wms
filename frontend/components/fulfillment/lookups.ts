import { productService, whLayoutNodeLocationService } from "@/lib/api/service"
import type { ProductResponse, WhLayoutNodeLocationResponse } from "@/lib/api/model"

/**
 * Client-side joins for the picking domain.
 *
 * Neither `GET /picking-steps` nor `GET /order-items` returns joined product or
 * location fields the way the putaway board does, so the client resolves them:
 * dedupe the GUIDs off the rows, fetch each one once, and index by GUID. Bounded
 * by distinct products/locations on a single order, not by row count.
 */

async function fetchByGuid<T extends { guid: string }>(
  guids: string[],
  get: (guid: string) => Promise<T>
): Promise<Map<string, T>> {
  const distinct = [...new Set(guids.filter(Boolean))]
  // A row whose product or location was deleted shouldn't blank the whole table —
  // drop the miss and let the cell fall back to "—".
  const results = await Promise.all(
    distinct.map((guid): Promise<T | null> => get(guid).catch(() => null))
  )
  const map = new Map<string, T>()
  for (const row of results) {
    if (row) map.set(row.guid, row)
  }
  return map
}

export function fetchProductMap(guids: string[]): Promise<Map<string, ProductResponse>> {
  return fetchByGuid(guids, (guid) => productService.get(guid))
}

export function fetchLocationMap(
  guids: string[]
): Promise<Map<string, WhLayoutNodeLocationResponse>> {
  return fetchByGuid(guids, (guid) => whLayoutNodeLocationService.get(guid))
}
