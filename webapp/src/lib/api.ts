import type { FeatureCollection } from "geojson";
import { getInitData } from "./telegram";

export interface UserProfile {
  telegram_id: number;
  username: string | null;
  first_name: string | null;
  timezone_offset_min: number;
  reminder_hour: number;
  reminders_enabled: boolean;
  dev_mode: boolean;
}

export interface ExtremePoint {
  checkin_id: number;
  label: string;
  lat: number;
  lon: number;
  local_date: string;
}

export interface DistrictStats {
  anchor_lat: number;
  anchor_lon: number;
  radius_m: number;
  unlocked_in_district: number;
  total_in_district: number;
  percent: number;
}

export interface Stats {
  countries_count: number;
  regions_count: number;
  cities_count: number;
  checkins_count: number;
  grid_cells_count: number;
  total_route_km: number;
  northernmost: ExtremePoint | null;
  southernmost: ExtremePoint | null;
  top_places: { label: string; count: number }[];
  district: DistrictStats | null;
}

export interface CheckinItem {
  id: number;
  lat: number;
  lon: number;
  place_name: string | null;
  note: string | null;
  has_photo: boolean;
  photo_url: string | null;
  country_code: string | null;
  country_name: string | null;
  region_code: string | null;
  region_name: string | null;
  city_name: string | null;
  grid_cell_id: string;
  created_at: string;
  local_date: string;
}

export interface WishlistItem {
  id: number;
  lat: number;
  lon: number;
  title: string | null;
  note: string | null;
  country_code: string | null;
  city_name: string | null;
  status: string;
  created_at: string;
}

export interface PrivacyZoneItem {
  id: number;
  label: string;
  lat: number;
  lon: number;
  radius_m: number;
}

export interface MemoryItem {
  checkin: CheckinItem;
  years_ago: number;
  label_ru: string;
}

export interface MapState {
  user: UserProfile;
  selected_year: string;
  available_years: number[];
  stats: Stats;
  unlocked_countries_geojson: FeatureCollection;
  unlocked_regions_geojson: FeatureCollection;
  unlocked_grid_geojson: FeatureCollection;
  fog_countries_geojson: FeatureCollection;
  fog_grid_geojson: FeatureCollection;
  checkins: CheckinItem[];
  wishlist: WishlistItem[];
  privacy_zones: PrivacyZoneItem[];
  memories_today: MemoryItem[];
}

export interface CreateCheckinResponse {
  checkin: CheckinItem;
  is_new_country: boolean;
  is_new_region: boolean;
  is_new_city: boolean;
  is_new_cell: boolean;
  summary_text: string;
}

export interface NearbyPick {
  item: WishlistItem;
  distance_km: number;
  distance_label: string;
  bearing_arrow: string;
  bearing_label: string;
  total_candidates: number;
}

function buildHeaders(extra?: HeadersInit): HeadersInit {
  const initData = getInitData();
  const base: Record<string, string> = {};
  if (initData) base["X-Telegram-Init-Data"] = initData;
  return { ...base, ...(extra as Record<string, string> | undefined) };
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(path, {
    ...init,
    headers: buildHeaders({
      "Content-Type": "application/json",
      ...(init?.headers as Record<string, string> | undefined),
    }),
  });
  if (!resp.ok) {
    let msg = `Ошибка сервера (${resp.status})`;
    try {
      const data = await resp.json();
      if (data?.detail) msg = String(data.detail);
    } catch {
      // keep default
    }
    throw new Error(msg);
  }
  return (await resp.json()) as T;
}

export const api = {
  getMapState: (year = "all") =>
    requestJson<MapState>(`/api/v1/map/state?year=${encodeURIComponent(year)}`),

  createCheckin: (payload: { lat: number; lon: number; place_name?: string; note?: string }) =>
    requestJson<CreateCheckinResponse>("/api/v1/checkins", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateCheckin: (id: number, payload: { place_name?: string; note?: string }) =>
    requestJson<CheckinItem>(`/api/v1/checkins/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  deleteCheckin: (id: number) =>
    requestJson<{ deleted: boolean }>(`/api/v1/checkins/${id}`, { method: "DELETE" }),

  createWishlist: (payload: { lat: number; lon: number; title?: string; note?: string }) =>
    requestJson<WishlistItem>("/api/v1/wishlist", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteWishlist: (id: number) =>
    requestJson<{ deleted: boolean }>(`/api/v1/wishlist/${id}`, { method: "DELETE" }),

  visitWishlist: (id: number) =>
    requestJson<CreateCheckinResponse>(`/api/v1/wishlist/${id}/visit`, { method: "POST" }),

  pickRandomNearby: (lat: number, lon: number, radiusKm: number, excludeId?: number) => {
    const params = new URLSearchParams({
      lat: String(lat),
      lon: String(lon),
      radius_km: String(radiusKm),
    });
    if (excludeId !== undefined) params.set("exclude_id", String(excludeId));
    return requestJson<NearbyPick>(`/api/v1/wishlist/random?${params.toString()}`);
  },

  createPrivacyZone: (payload: { label: string; lat: number; lon: number; radius_m: number }) =>
    requestJson<PrivacyZoneItem>("/api/v1/privacy-zones", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deletePrivacyZone: (id: number) =>
    requestJson<{ deleted: boolean }>(`/api/v1/privacy-zones/${id}`, { method: "DELETE" }),

  fetchPosterBlob: async (opts: {
    period: string;
    format: "stories" | "feed";
    theme: "dark" | "light";
    maskPrivate: boolean;
  }): Promise<Blob> => {
    const params = new URLSearchParams({
      period: opts.period,
      format: opts.format,
      theme: opts.theme,
      mask_private: String(opts.maskPrivate),
    });
    const resp = await fetch(`/api/v1/poster?${params.toString()}`, {
      headers: buildHeaders(),
    });
    if (!resp.ok) throw new Error(`Не удалось собрать постер (${resp.status})`);
    return await resp.blob();
  },

  seedDemoData: () =>
    requestJson<{ seeded: boolean }>("/api/v1/dev/seed", { method: "POST" }),
};
