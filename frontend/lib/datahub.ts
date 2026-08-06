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

/**
 * A URL to one SKU's entity page — its tags, every agent's rationale documents,
 * and the lineage between them, rendered by DataHub itself.
 *
 * The URN shape is copied verbatim from the backend rather than rebuilt from
 * DataHub's docs: `app/agents/datahub_client.py` hardcodes
 * `SKU_PLATFORM = "ant-wms-sku"` and builds
 * `DatasetUrn(platform=SKU_PLATFORM, name=f"{tenant_guid}.{sku}", env="PROD")`.
 * Any divergence here points at an entity page that doesn't exist.
 */
export function getSkuEntityUrl(tenantGuid: string, sku: string): string {
  const urn = `urn:li:dataset:(urn:li:dataPlatform:ant-wms-sku,${tenantGuid}.${sku},PROD)`;
  return getDataHubEntityUrl(urn);
}
