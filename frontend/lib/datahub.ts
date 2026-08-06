/**
 * DataHub UI deep links.
 *
 * The GMS API (`DATAHUB_GMS_URL`, :8080) is the backend's business; this is the
 * human-facing UI, which the local quickstart serves on :9002.
 */
export const DATAHUB_UI_URL =
  process.env.NEXT_PUBLIC_DATAHUB_UI_URL || "http://localhost:9002";

/**
 * A URL to a dataset entity's page.
 *
 * The URN goes in raw. DataHub's own routes carry the colons, commas and
 * parentheses literally — every verify script in this project prints
 * `.../dataset/{urn}` and those links work — so percent-encoding it here would
 * be inventing a shape the UI was never given.
 */
export function getDataHubEntityUrl(urn: string): string {
  return `${DATAHUB_UI_URL}/dataset/${urn}`;
}
