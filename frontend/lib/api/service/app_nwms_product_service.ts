import { API_MDA_PREFIX } from "@/lib/api/constants";
import { apiFetch } from "@/lib/utils";
import type {
  DemandClassification,
  ProductCreate,
  ProductUpdate,
  ProductResponse,
} from "@/lib/api/model";

const BASE = `${API_MDA_PREFIX}/products`;

export const productService = {
  list(params?: {
    category?: string;
    classification?: DemandClassification;
    search?: string;
    sort?: "created_date" | "last_analysis_date";
    analyzedOnly?: boolean;
    skip?: number;
    limit?: number;
  }) {
    const q = new URLSearchParams();
    if (params?.category) q.set("category", params.category);
    if (params?.classification) q.set("classification", params.classification);
    if (params?.search) q.set("search", params.search);
    if (params?.sort) q.set("sort", params.sort);
    if (params?.analyzedOnly) q.set("analyzed_only", "true");
    if (params?.skip !== undefined) q.set("skip", String(params.skip));
    if (params?.limit !== undefined) q.set("limit", String(params.limit));
    const qs = q.toString();
    return apiFetch<ProductResponse[]>(`${BASE}${qs ? `?${qs}` : ""}`);
  },

  /**
   * The SKU with the highest all-time shipped volume.
   *
   * Throws on a 404 when the tenant has nothing shipped yet — that's a real and
   * expected state on a fresh install, so the caller catches it rather than this
   * wrapper pretending it returned null.
   */
  getTopSelling() {
    return apiFetch<ProductResponse>(`${BASE}/top-selling`);
  },

  get(guid: string) {
    return apiFetch<ProductResponse>(`${BASE}/${guid}`);
  },

  create(payload: ProductCreate) {
    return apiFetch<ProductResponse>(BASE, { method: "POST", body: payload });
  },

  update(guid: string, payload: ProductUpdate) {
    return apiFetch<ProductResponse>(`${BASE}/${guid}`, { method: "PATCH", body: payload });
  },

  delete(guid: string) {
    return apiFetch<null>(`${BASE}/${guid}`, { method: "DELETE" });
  },
};
