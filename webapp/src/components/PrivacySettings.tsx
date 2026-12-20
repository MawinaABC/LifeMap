import { useState } from "react";
import type { PrivacyZoneItem } from "../lib/api";

interface PrivacySettingsProps {
  zones: PrivacyZoneItem[];
  showZonesOnMap: boolean;
  mapCenter: { lat: number; lon: number };
  onToggleShowZones: () => void;
  onAddZone: (label: string, lat: number, lon: number, radiusM: number) => Promise<void>;
  onDeleteZone: (id: number) => Promise<void>;
  onFlyTo: (lat: number, lon: number, zoom?: number) => void;
}

export function PrivacySettings({
  zones,
  showZonesOnMap,
  mapCenter,
  onToggleShowZones,
  onAddZone,
  onDeleteZone,
  onFlyTo,
}: PrivacySettingsProps) {
  const [label, setLabel] = useState("Дом");
  const [radiusM, setRadiusM] = useState(1000);
  const [busy, setBusy] = useState(false);

  return (
    <div className="panel-scroll">
      <div className="panel-header">
        <h2>Приватность</h2>
        <p className="panel-sub">
          Твоя карта всегда строго приватна. На постерах точки внутри зон «Дом/Работа» скрываются по умолчанию.
        </p>
      </div>

      <label className="toggle-row card-box">
        <span>Показывать круги зон на личной карте</span>
        <input type="checkbox" checked={showZonesOnMap} onChange={onToggleShowZones} />
      </label>

      <div className="card-box">
        <h3>Добавить зону в центре карты</h3>
        <div className="chip-row">
          {["Дом", "Работа", "Дача"].map((preset) => (
            <button
              key={preset}
              className={`chip ${label === preset ? "chip-active" : ""}`}
              onClick={() => setLabel(preset)}
            >
              {preset}
            </button>
          ))}
        </div>
        <div className="chip-row">
          {[500, 1000, 1500, 2000].map((r) => (
            <button
              key={r}
              className={`chip ${radiusM === r ? "chip-active" : ""}`}
              onClick={() => setRadiusM(r)}
            >
              {r} м
            </button>
          ))}
        </div>
        <p className="sheet-sub">
          Координаты центра: {mapCenter.lat.toFixed(4)}, {mapCenter.lon.toFixed(4)}
        </p>
        <button
          className="btn btn-primary btn-full"
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            try {
              await onAddZone(label, mapCenter.lat, mapCenter.lon, radiusM);
            } finally {
              setBusy(false);
            }
          }}
        >
          🛡 Добавить зону «{label}» ({radiusM} м)
        </button>
      </div>

      <div className="list-stack">
        {zones.length === 0 && (
          <div className="empty-card">Приватные зоны ещё не добавлены.</div>
        )}
        {zones.map((z) => (
          <div key={z.id} className="list-row">
            <button className="list-main" onClick={() => onFlyTo(z.lat, z.lon, 13.5)}>
              <span className="list-title">🛡 {z.label}</span>
              <span className="list-sub">
                Радиус скрытия: {z.radius_m} м
              </span>
            </button>
            <button className="mini-btn" title="Удалить" onClick={() => onDeleteZone(z.id)}>
              🗑
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}
