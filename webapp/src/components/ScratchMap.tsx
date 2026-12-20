import { useEffect, useRef } from "react";
import maplibregl, { type GeoJSONSource, type Map as MlMap } from "maplibre-gl";
import type { Feature, FeatureCollection, Polygon } from "geojson";
import "maplibre-gl/dist/maplibre-gl.css";
import type { CheckinItem, MapState, PrivacyZoneItem, WishlistItem } from "../lib/api";

const STYLES = {
  dark: "https://tiles.openfreemap.org/styles/fiord",
  light: "https://tiles.openfreemap.org/styles/liberty",
};

function makeCirclePolygon(lat: number, lon: number, radiusM: number, steps = 48): Feature<Polygon> {
  const coords: [number, number][] = [];
  const dLat = radiusM / 111320;
  const dLon = radiusM / (111320 * Math.max(Math.cos((lat * Math.PI) / 180), 0.1));
  for (let i = 0; i <= steps; i++) {
    const angle = (i / steps) * 2 * Math.PI;
    coords.push([lon + dLon * Math.cos(angle), lat + dLat * Math.sin(angle)]);
  }
  return {
    type: "Feature",
    properties: {},
    geometry: { type: "Polygon", coordinates: [coords] },
  };
}

function emptyFc(): FeatureCollection {
  return { type: "FeatureCollection", features: [] };
}

function checkinsToFc(items: CheckinItem[]): FeatureCollection {
  return {
    type: "FeatureCollection",
    features: items.map((c) => ({
      type: "Feature",
      properties: {
        id: c.id,
        title: c.place_name || c.city_name || c.country_name || "Отметка",
        has_photo: c.has_photo ? 1 : 0,
      },
      geometry: { type: "Point", coordinates: [c.lon, c.lat] },
    })),
  };
}

function wishlistToFc(items: WishlistItem[]): FeatureCollection {
  return {
    type: "FeatureCollection",
    features: items.map((w) => ({
      type: "Feature",
      properties: { id: w.id, title: w.title || "План" },
      geometry: { type: "Point", coordinates: [w.lon, w.lat] },
    })),
  };
}

function zonesToFc(zones: PrivacyZoneItem[]): FeatureCollection {
  return {
    type: "FeatureCollection",
    features: zones.map((z) => ({
      ...makeCirclePolygon(z.lat, z.lon, z.radius_m),
      properties: { id: z.id, label: z.label, radius_m: z.radius_m },
    })),
  };
}

interface ScratchMapProps {
  mapState: MapState | null;
  theme: "dark" | "light";
  fogEnabled: boolean;
  showWishlist: boolean;
  showPrivacyZones: boolean;
  pickMode: boolean;
  flyTarget: { lat: number; lon: number; zoom?: number; seq: number } | null;
  onSelectCheckin: (item: CheckinItem) => void;
  onSelectWishlist: (item: WishlistItem) => void;
  onPickCoordinate: (lat: number, lon: number) => void;
  onCenterChange?: (lat: number, lon: number) => void;
}

export function ScratchMap({
  mapState,
  theme,
  fogEnabled,
  showWishlist,
  showPrivacyZones,
  pickMode,
  flyTarget,
  onSelectCheckin,
  onSelectWishlist,
  onPickCoordinate,
  onCenterChange,
}: ScratchMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<MlMap | null>(null);
  const fittedRef = useRef(false);
  const latestRef = useRef({
    mapState,
    fogEnabled,
    showWishlist,
    showPrivacyZones,
    pickMode,
    theme,
    onSelectCheckin,
    onSelectWishlist,
    onPickCoordinate,
    onCenterChange,
  });

  latestRef.current = {
    mapState,
    fogEnabled,
    showWishlist,
    showPrivacyZones,
    pickMode,
    theme,
    onSelectCheckin,
    onSelectWishlist,
    onPickCoordinate,
    onCenterChange,
  };

  const syncData = (map: MlMap) => {
    const { mapState: ms, fogEnabled: fog, showWishlist: sw, showPrivacyZones: sp, theme: th } =
      latestRef.current;
    if (!map.isStyleLoaded()) return;

    const ensureSource = (id: string, data: FeatureCollection) => {
      const existing = map.getSource(id) as GeoJSONSource | undefined;
      if (existing) {
        existing.setData(data);
      } else {
        map.addSource(id, { type: "geojson", data });
      }
    };

    const fogColor = th === "dark" ? "#08121f" : "#1d2d3d";
    const fogOpacity = th === "dark" ? 0.62 : 0.48;
    const countryFill = th === "dark" ? "#26d0ad" : "#1f9d88";
    const gridFill = th === "dark" ? "#2de0b9" : "#159a86";
    const pinColor = th === "dark" ? "#ffd166" : "#e76f51";

    ensureSource("lm-fog-countries", ms ? ms.fog_countries_geojson : emptyFc());
    ensureSource("lm-fog-grid", ms ? ms.fog_grid_geojson : emptyFc());
    ensureSource("lm-countries", ms ? ms.unlocked_countries_geojson : emptyFc());
    ensureSource("lm-regions", ms ? ms.unlocked_regions_geojson : emptyFc());
    ensureSource("lm-grid", ms ? ms.unlocked_grid_geojson : emptyFc());
    ensureSource("lm-privacy", ms && sp ? zonesToFc(ms.privacy_zones) : emptyFc());
    ensureSource("lm-checkins", ms ? checkinsToFc(ms.checkins) : emptyFc());
    ensureSource("lm-wishlist", ms && sw ? wishlistToFc(ms.wishlist) : emptyFc());

    const addLayerIfMissing = (layer: maplibregl.LayerSpecification) => {
      if (!map.getLayer(layer.id)) {
        map.addLayer(layer);
      }
    };

    addLayerIfMissing({
      id: "lm-countries-fill",
      type: "fill",
      source: "lm-countries",
      maxzoom: 9.5,
      paint: { "fill-color": countryFill, "fill-opacity": fog ? 0.14 : 0.22 },
    });
    addLayerIfMissing({
      id: "lm-countries-line",
      type: "line",
      source: "lm-countries",
      maxzoom: 10.5,
      paint: { "line-color": countryFill, "line-width": 1.6, "line-opacity": 0.75 },
    });
    addLayerIfMissing({
      id: "lm-regions-line",
      type: "line",
      source: "lm-regions",
      minzoom: 4,
      maxzoom: 11,
      paint: { "line-color": "#7cefd5", "line-width": 1.0, "line-opacity": 0.5 },
    });

    // Scratch-off fog veil: country cutouts zoomed out, 500m grid cutouts zoomed in
    addLayerIfMissing({
      id: "lm-fog-countries-layer",
      type: "fill",
      source: "lm-fog-countries",
      maxzoom: 9.5,
      paint: { "fill-color": fogColor, "fill-opacity": fog ? fogOpacity : 0 },
    });
    addLayerIfMissing({
      id: "lm-fog-grid-layer",
      type: "fill",
      source: "lm-fog-grid",
      minzoom: 9.5,
      paint: { "fill-color": fogColor, "fill-opacity": fog ? fogOpacity : 0 },
    });

    addLayerIfMissing({
      id: "lm-grid-fill",
      type: "fill",
      source: "lm-grid",
      minzoom: 8.5,
      paint: { "fill-color": gridFill, "fill-opacity": 0.18 },
    });
    addLayerIfMissing({
      id: "lm-grid-line",
      type: "line",
      source: "lm-grid",
      minzoom: 8.5,
      paint: { "line-color": "#64f4d4", "line-width": 1.5, "line-opacity": 0.9 },
    });

    addLayerIfMissing({
      id: "lm-privacy-fill",
      type: "fill",
      source: "lm-privacy",
      paint: { "fill-color": "#8b5cf6", "fill-opacity": 0.12 },
    });
    addLayerIfMissing({
      id: "lm-privacy-line",
      type: "line",
      source: "lm-privacy",
      paint: {
        "line-color": "#a78bfa",
        "line-width": 1.8,
        "line-dasharray": [3, 2],
        "line-opacity": 0.85,
      },
    });

    addLayerIfMissing({
      id: "lm-wishlist-halo",
      type: "circle",
      source: "lm-wishlist",
      paint: { "circle-radius": 12, "circle-color": "#c084fc", "circle-opacity": 0.25 },
    });
    addLayerIfMissing({
      id: "lm-wishlist-pts",
      type: "circle",
      source: "lm-wishlist",
      paint: {
        "circle-radius": 7,
        "circle-color": "#a855f7",
        "circle-stroke-width": 2,
        "circle-stroke-color": "#faf5ff",
      },
    });

    addLayerIfMissing({
      id: "lm-checkins-halo",
      type: "circle",
      source: "lm-checkins",
      paint: { "circle-radius": 12, "circle-color": pinColor, "circle-opacity": 0.26 },
    });
    addLayerIfMissing({
      id: "lm-checkins-pts",
      type: "circle",
      source: "lm-checkins",
      paint: {
        "circle-radius": 6.5,
        "circle-color": pinColor,
        "circle-stroke-width": 2,
        "circle-stroke-color": "#0b1622",
      },
    });

    // Dynamic paint updates on toggle
    if (map.getLayer("lm-fog-countries-layer")) {
      map.setPaintProperty("lm-fog-countries-layer", "fill-opacity", fog ? fogOpacity : 0);
      map.setPaintProperty("lm-fog-countries-layer", "fill-color", fogColor);
    }
    if (map.getLayer("lm-fog-grid-layer")) {
      map.setPaintProperty("lm-fog-grid-layer", "fill-opacity", fog ? fogOpacity : 0);
      map.setPaintProperty("lm-fog-grid-layer", "fill-color", fogColor);
    }
    if (map.getLayer("lm-countries-fill")) {
      map.setPaintProperty("lm-countries-fill", "fill-opacity", fog ? 0.14 : 0.24);
    }
  };

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = new maplibregl.Map({
      container: containerRef.current,
      style: STYLES[theme],
      center: [37.6173, 55.7558],
      zoom: 3.3,
      attributionControl: false,
    });

    map.addControl(new maplibregl.AttributionControl({ compact: false }), "bottom-right");
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");

    const onStyleLoad = () => syncData(map);
    map.on("style.load", onStyleLoad);
    map.on("load", onStyleLoad);

    map.on("click", (e) => {
      if (latestRef.current.pickMode) {
        latestRef.current.onPickCoordinate(e.lngLat.lat, e.lngLat.lng);
        return;
      }
      const chkHits = map.getLayer("lm-checkins-pts")
        ? map.queryRenderedFeatures(e.point, { layers: ["lm-checkins-pts"] })
        : [];
      if (chkHits.length > 0 && latestRef.current.mapState) {
        const id = Number(chkHits[0].properties?.id);
        const found = latestRef.current.mapState.checkins.find((c) => c.id === id);
        if (found) {
          latestRef.current.onSelectCheckin(found);
          return;
        }
      }
      const wishHits = map.getLayer("lm-wishlist-pts")
        ? map.queryRenderedFeatures(e.point, { layers: ["lm-wishlist-pts"] })
        : [];
      if (wishHits.length > 0 && latestRef.current.mapState) {
        const id = Number(wishHits[0].properties?.id);
        const found = latestRef.current.mapState.wishlist.find((w) => w.id === id);
        if (found) {
          latestRef.current.onSelectWishlist(found);
        }
      }
    });

    map.on("mouseenter", "lm-checkins-pts", () => {
      if (!latestRef.current.pickMode) map.getCanvas().style.cursor = "pointer";
    });
    map.on("mouseleave", "lm-checkins-pts", () => {
      map.getCanvas().style.cursor = latestRef.current.pickMode ? "crosshair" : "";
    });
    map.on("mouseenter", "lm-wishlist-pts", () => {
      if (!latestRef.current.pickMode) map.getCanvas().style.cursor = "pointer";
    });
    map.on("mouseleave", "lm-wishlist-pts", () => {
      map.getCanvas().style.cursor = latestRef.current.pickMode ? "crosshair" : "";
    });
    map.on("moveend", () => {
      const c = map.getCenter();
      latestRef.current.onCenterChange?.(c.lat, c.lng);
    });

    mapRef.current = map;
    return () => {
      map.remove();
      mapRef.current = null;
      fittedRef.current = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    map.getCanvas().style.cursor = pickMode ? "crosshair" : "";
  }, [pickMode]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (map.isStyleLoaded()) {
      syncData(map);
    }
    if (!fittedRef.current && mapState && mapState.checkins.length > 0) {
      fittedRef.current = true;
      const bounds = new maplibregl.LngLatBounds();
      mapState.checkins.forEach((c) => bounds.extend([c.lon, c.lat]));
      if (mapState.checkins.length === 1) {
        map.flyTo({ center: [mapState.checkins[0].lon, mapState.checkins[0].lat], zoom: 11, duration: 800 });
      } else {
        map.fitBounds(bounds, { padding: 64, maxZoom: 12, duration: 900 });
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mapState, fogEnabled, showWishlist, showPrivacyZones]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !flyTarget) return;
    map.flyTo({
      center: [flyTarget.lon, flyTarget.lat],
      zoom: flyTarget.zoom ?? 14,
      duration: 950,
    });
  }, [flyTarget]);

  return <div ref={containerRef} className="scratch-map-canvas" />;
}
