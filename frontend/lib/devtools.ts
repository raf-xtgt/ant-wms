"use client"

import { useEffect } from "react"
import { getDataHubEntityUrl } from "@/lib/datahub"

declare global {
  interface Window {
    /** Set by either upload wizard's confirm step after a successful commit. */
    __lastImportDataHubUrn?: string
    getDataHubEntityUrl?: (urn: string) => string
    openLastDataHubEntity?: () => void
  }
}

/**
 * Console-only helpers for demoing the DataHub side of an import.
 *
 * Deliberately not a button: the wizard's job is to finish the import, and the
 * catalog entity it produced is interesting to whoever is presenting, not to the
 * warehouse operator. Stripped in production builds.
 */
export function installDevtools(): void {
  if (typeof window === "undefined" || process.env.NODE_ENV === "production") return

  window.getDataHubEntityUrl = getDataHubEntityUrl
  window.openLastDataHubEntity = () => {
    const urn = window.__lastImportDataHubUrn
    if (!urn) {
      console.warn(
        "No import has published to DataHub in this session yet — run an inventory or GRN upload first."
      )
      return
    }
    window.open(getDataHubEntityUrl(urn), "_blank")
  }
}

/**
 * Renders nothing. Exists so the root layout — a Server Component — has a client
 * boundary to run `installDevtools` behind.
 */
export function DevtoolsInit(): null {
  useEffect(() => {
    installDevtools()
  }, [])
  return null
}
