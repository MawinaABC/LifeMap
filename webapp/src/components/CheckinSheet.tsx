import { useEffect, useState } from "react";
import type { CheckinItem, WishlistItem } from "../lib/api";

interface CheckinSheetProps {
  checkin: CheckinItem | null;
  wishlistItem: WishlistItem | null;
  onClose: () => void;
  onSaveCheckin: (id: number, placeName: string, note: string) => Promise<void>;
  onDeleteCheckin: (id: number) => Promise<void>;
  onVisitWishlist: (id: number) => Promise<void>;
  onDeleteWishlist: (id: number) => Promise<void>;
  onFlyTo: (lat: number, lon: number, zoom?: number) => void;
}

export function CheckinSheet({
  checkin,
  wishlistItem,
  onClose,
  onSaveCheckin,
  onDeleteCheckin,
  onVisitWishlist,
  onDeleteWishlist,
  onFlyTo,
}: CheckinSheetProps) {
  const [placeName, setPlaceName] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (checkin) {
      setPlaceName(checkin.place_name ?? "");
      setNote(checkin.note ?? "");
    }
  }, [checkin]);

  if (!checkin && !wishlistItem) return null;

  if (wishlistItem) {
    return (
      <div className="detail-sheet-backdrop" onClick={onClose}>
        <div className="detail-sheet" onClick={(e) => e.stopPropagation()}>
          <div className="sheet-handle" />
          <div className="sheet-head">
            <div>
              <span className="pill-badge pill-wish">Хочу зайти</span>
              <h3>{wishlistItem.title || "Точка на потом"}</h3>
              <p className="sheet-sub">
                {wishlistItem.city_name || `${wishlistItem.lat.toFixed(4)}, ${wishlistItem.lon.toFixed(4)}`}
              </p>
            </div>
            <button className="icon-close" onClick={onClose} aria-label="Закрыть">
              ✕
            </button>
          </div>
          {wishlistItem.note && <p className="sheet-note">«{wishlistItem.note}»</p>}
          <div className="sheet-actions">
            <button
              className="btn btn-primary"
              disabled={busy}
              onClick={async () => {
                setBusy(true);
                try {
                  await onVisitWishlist(wishlistItem.id);
                  onClose();
                } finally {
                  setBusy(false);
                }
              }}
            >
              ✅ Я уже здесь!
            </button>
            <button
              className="btn btn-ghost"
              onClick={() => onFlyTo(wishlistItem.lat, wishlistItem.lon, 15)}
            >
              Приблизить
            </button>
            <button
              className="btn btn-danger"
              disabled={busy}
              onClick={async () => {
                setBusy(true);
                try {
                  await onDeleteWishlist(wishlistItem.id);
                  onClose();
                } finally {
                  setBusy(false);
                }
              }}
            >
              Удалить
            </button>
          </div>
        </div>
      </div>
    );
  }

  if (!checkin) return null;
  const locationParts = [
    checkin.city_name,
    checkin.region_name !== checkin.city_name ? checkin.region_name : null,
    checkin.country_name,
  ].filter(Boolean);

  return (
    <div className="detail-sheet-backdrop" onClick={onClose}>
      <div className="detail-sheet" onClick={(e) => e.stopPropagation()}>
        <div className="sheet-handle" />
        <div className="sheet-head">
          <div>
            <span className="pill-badge">{checkin.local_date}</span>
            <h3>{checkin.place_name || checkin.city_name || checkin.country_name || "Отметка"}</h3>
            <p className="sheet-sub">{locationParts.join(" · ") || checkin.grid_cell_id}</p>
          </div>
          <button className="icon-close" onClick={onClose} aria-label="Закрыть">
            ✕
          </button>
        </div>

        {checkin.photo_url && (
          <div className="sheet-photo-wrap">
            <img src={checkin.photo_url} alt={checkin.place_name || "Фото метки"} loading="lazy" />
          </div>
        )}

        <label className="field-label">
          Название места
          <input
            className="text-input"
            value={placeName}
            onChange={(e) => setPlaceName(e.target.value)}
            placeholder="Например, Смотровая на крыше"
          />
        </label>

        <label className="field-label">
          Короткая заметка
          <textarea
            className="text-input"
            rows={2}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="Одна строчка, чтобы запомнить момент…"
          />
        </label>

        <div className="sheet-actions">
          <button
            className="btn btn-primary"
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              try {
                await onSaveCheckin(checkin.id, placeName, note);
                onClose();
              } finally {
                setBusy(false);
              }
            }}
          >
            Сохранить
          </button>
          <button className="btn btn-ghost" onClick={() => onFlyTo(checkin.lat, checkin.lon, 14)}>
            Сетка 500м
          </button>
          <button
            className="btn btn-danger"
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              try {
                await onDeleteCheckin(checkin.id);
                onClose();
              } finally {
                setBusy(false);
              }
            }}
          >
            Удалить
          </button>
        </div>
      </div>
    </div>
  );
}
