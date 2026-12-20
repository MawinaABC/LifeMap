import { useState } from "react";
import { api, type NearbyPick, type WishlistItem } from "../lib/api";
import { haptic, requestCurrentLocation } from "../lib/telegram";

interface WishlistPanelProps {
  items: WishlistItem[];
  mapCenter: { lat: number; lon: number };
  activePick: NearbyPick | null;
  onPickChange: (pick: NearbyPick | null, radiusKm?: number) => void;
  onFlyTo: (lat: number, lon: number, zoom?: number) => void;
  onEnterPickMode: () => void;
  onVisit: (id: number) => Promise<void>;
  onDelete: (id: number) => Promise<void>;
}

const RADII = [
  { label: "1 км", value: 1 },
  { label: "3 км", value: 3 },
  { label: "5 км", value: 5 },
  { label: "10 км", value: 10 },
  { label: "Любой", value: 0 },
];

export function WishlistPanel({
  items,
  mapCenter,
  activePick,
  onPickChange,
  onFlyTo,
  onEnterPickMode,
  onVisit,
  onDelete,
}: WishlistPanelProps) {
  const [radiusKm, setRadiusKm] = useState(3);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runRandomPick = async (useCenterFallback = false) => {
    setLoading(true);
    setError(null);
    try {
      let coords = mapCenter;
      if (!useCenterFallback && radiusKm > 0) {
        try {
          coords = await requestCurrentLocation(2500);
        } catch {
          // Graceful fallback to current map center in dev browsers without GPS permission
          coords = mapCenter;
        }
      }
      const res = await api.pickRandomNearby(coords.lat, coords.lon, radiusKm, activePick?.item.id);
      onPickChange(res, radiusKm);
      haptic("success");
      onFlyTo(res.item.lat, res.item.lon, 14.5);
    } catch (err) {
      onPickChange(null, radiusKm);
      setError(err instanceof Error ? err.message : "Ничего не нашлось в этом радиусе");
      haptic("error");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="panel-scroll">
      <div className="panel-header">
        <h2>Хочу зайти ({items.length})</h2>
        <p className="panel-sub">Слой планов и выбор случайного места рядом</p>
      </div>

      <div className="nearby-card">
        <div className="chip-row">
          {RADII.map((r) => (
            <button
              key={r.value}
              className={`chip ${radiusKm === r.value ? "chip-active" : ""}`}
              onClick={() => setRadiusKm(r.value)}
            >
              {r.label}
            </button>
          ))}
        </div>
        <div className="sheet-actions">
          <button className="btn btn-primary btn-full" disabled={loading} onClick={() => runRandomPick(false)}>
            {loading ? "Ищем рядом…" : "🎲 Случайное место рядом"}
          </button>
        </div>
        <button className="btn btn-ghost btn-full" onClick={onEnterPickMode}>
          + Поставить точку на карте
        </button>

        {error && <p className="err-text">{error}</p>}

        {activePick && (
          <div className="pick-result">
            <div className="pick-title">{activePick.item.title}</div>
            <div className="pick-meta">
              {activePick.distance_label} ({activePick.bearing_arrow} {activePick.bearing_label}) · вариантов: {activePick.total_candidates}
            </div>
            {activePick.item.note && <div className="pick-note">«{activePick.item.note}»</div>}
            <div className="sheet-actions">
              <button className="btn btn-primary" onClick={() => onVisit(activePick.item.id)}>
                ✅ Я здесь!
              </button>
              <button className="btn btn-ghost" onClick={() => runRandomPick(true)}>
                🎲 Ещё
              </button>
            </div>
          </div>
        )}
      </div>

      <div className="list-stack">
        {items.length === 0 && (
          <div className="empty-card">
            Пока список пуст. Нажми «+ Поставить точку на карте» или скинь координаты боту!
          </div>
        )}
        {items.map((item) => (
          <div key={item.id} className="list-row">
            <button className="list-main" onClick={() => onFlyTo(item.lat, item.lon, 14.5)}>
              <span className="list-title">{item.title || "Точка на потом"}</span>
              <span className="list-sub">
                {[item.city_name, item.note].filter(Boolean).join(" · ") ||
                  `${item.lat.toFixed(4)}, ${item.lon.toFixed(4)}`}
              </span>
            </button>
            <div className="list-btns">
              <button className="mini-btn" title="Посещено" onClick={() => onVisit(item.id)}>
                ✅
              </button>
              <button className="mini-btn" title="Удалить" onClick={() => onDelete(item.id)}>
                🗑
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
