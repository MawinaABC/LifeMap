import { useCallback, useEffect, useState } from "react";
import { CheckinSheet } from "./components/CheckinSheet";
import { PrivacySettings } from "./components/PrivacySettings";
import { ScratchMap } from "./components/ScratchMap";
import { StatsDrawer } from "./components/StatsDrawer";
import { WishlistPanel } from "./components/WishlistPanel";
import { api, type CheckinItem, type MapState, type NearbyPick, type WishlistItem } from "./lib/api";
import { getColorScheme, haptic, initTelegramApp, requestCurrentLocation } from "./lib/telegram";

type Tab = "map" | "stats" | "wishlist" | "privacy";

export default function App() {
  const [theme] = useState<"dark" | "light">(() => getColorScheme());
  const [tab, setTab] = useState<Tab>("map");
  const [year, setYear] = useState("all");
  const [mapState, setMapState] = useState<MapState | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const [fogEnabled, setFogEnabled] = useState(true);
  const [showWishlist, setShowWishlist] = useState(true);
  const [showPrivacyZones, setShowPrivacyZones] = useState(true);
  const [pickMode, setPickMode] = useState(false);

  const [selectedCheckin, setSelectedCheckin] = useState<CheckinItem | null>(null);
  const [selectedWishlist, setSelectedWishlist] = useState<WishlistItem | null>(null);
  const [activePick, setActivePick] = useState<NearbyPick | null>(null);
  const [pickRadiusKm, setPickRadiusKm] = useState(3);
  const [rerolling, setRerolling] = useState(false);
  const [mapCenter, setMapCenter] = useState({ lat: 55.7558, lon: 37.6173 });
  const [flyTarget, setFlyTarget] = useState<{ lat: number; lon: number; zoom?: number; seq: number } | null>(null);
  const [checkingIn, setCheckingIn] = useState(false);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    window.setTimeout(() => {
      setToast((prev) => (prev === msg ? null : prev));
    }, 3400);
  }, []);

  const loadState = useCallback(async (yr: string) => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.getMapState(yr);
      setMapState(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Не удалось загрузить карту");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    initTelegramApp();
    document.documentElement.dataset.theme = theme;
  }, [theme]);

  useEffect(() => {
    void loadState(year);
  }, [year, loadState]);

  const flyTo = useCallback((lat: number, lon: number, zoom = 13.5) => {
    setTab("map");
    setFlyTarget((prev) => ({ lat, lon, zoom, seq: (prev?.seq ?? 0) + 1 }));
  }, []);

  const handleQuickCheckin = async () => {
    setCheckingIn(true);
    try {
      const coords = await requestCurrentLocation();
      const res = await api.createCheckin({ lat: coords.lat, lon: coords.lon });
      haptic("success");
      showToast(
        res.is_new_country
          ? `Новая страна открыта: ${res.checkin.country_name}`
          : res.is_new_city
            ? `Новый город: ${res.checkin.city_name}`
            : "Новая точка отмечена!"
      );
      await loadState(year);
      flyTo(coords.lat, coords.lon, 13.5);
    } catch (err) {
      haptic("error");
      showToast(err instanceof Error ? err.message : "Не удалось отметиться");
    } finally {
      setCheckingIn(false);
    }
  };

  const handlePickCoordinate = async (lat: number, lon: number) => {
    setPickMode(false);
    const title = window.prompt("Название точки для «Хочу зайти»:", "");
    if (title === null) return;
    try {
      const created = await api.createWishlist({
        lat,
        lon,
        title: title.trim() || undefined,
      });
      haptic("success");
      showToast(`Добавлено в «Хочу зайти»: ${created.title}`);
      await loadState(year);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Ошибка сохранения");
    }
  };

  const handleSeedDemo = async () => {
    try {
      await api.seedDemoData();
      showToast("Демо-маршруты загружены!");
      await loadState(year);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Ошибка загрузки демо");
    }
  };

  return (
    <div className={`app-shell theme-${theme}`}>
      <div className="map-stage">
        <ScratchMap
          mapState={mapState}
          theme={theme}
          fogEnabled={fogEnabled}
          showWishlist={showWishlist}
          showPrivacyZones={showPrivacyZones}
          pickMode={pickMode}
          flyTarget={flyTarget}
          onSelectCheckin={(item) => {
            haptic("select");
            setSelectedWishlist(null);
            setSelectedCheckin(item);
          }}
          onSelectWishlist={(item) => {
            haptic("select");
            setSelectedCheckin(null);
            setSelectedWishlist(item);
          }}
          onPickCoordinate={handlePickCoordinate}
          onCenterChange={(lat, lon) => setMapCenter({ lat, lon })}
        />

        {/* Floating top HUD */}
        <div className="top-hud">
          <div className="hud-stats-pill">
            <span className="brand-dot" />
            <strong>LifeMap</strong>
            {mapState && (
              <span className="hud-nums">
                {mapState.stats.countries_count} стр. · {mapState.stats.cities_count} гор. ·{" "}
                {mapState.stats.district ? `${mapState.stats.district.percent.toFixed(0)}%` : "0%"}
              </span>
            )}
          </div>
          <div className="hud-toggles">
            <button
              className={`hud-chip ${fogEnabled ? "hud-chip-on" : ""}`}
              onClick={() => {
                haptic("select");
                setFogEnabled((v) => !v);
              }}
            >
              {fogEnabled ? "Туман ВКЛ" : "Туман ВЫКЛ"}
            </button>
            <button
              className={`hud-chip ${showWishlist ? "hud-chip-on" : ""}`}
              onClick={() => {
                haptic("select");
                setShowWishlist((v) => !v);
              }}
            >
              Планы
            </button>
          </div>
        </div>

        {pickMode && (
          <div className="pick-banner">
            <span>Нажми на любую точку карты, чтобы добавить в «Хочу зайти»</span>
            <button className="hud-chip" onClick={() => setPickMode(false)}>
              Отмена
            </button>
          </div>
        )}

        {mapState && mapState.user.dev_mode && mapState.checkins.length === 0 && tab === "map" && (
          <div className="dev-seed-banner">
            <span>Локальный DEV-режим: отметок пока нет.</span>
            <button className="btn btn-primary btn-sm" onClick={handleSeedDemo}>
              Загрузить демо-атлас
            </button>
          </div>
        )}

        {error && (
          <div className="error-banner">
            <span>{error}</span>
          </div>
        )}

        {toast && <div className="toast-pill">{toast}</div>}

        {loading && !mapState && <div className="loading-pill">Загрузка атласа…</div>}

        {tab === "map" && activePick && !selectedCheckin && !selectedWishlist && (
          <div className="pick-floating-card">
            <div className="pick-floating-head">
              <div>
                <span className="pill-badge pill-wish">🎲 Случайное рядом</span>
                <div className="pick-title">{activePick.item.title}</div>
                <div className="pick-meta">
                  {activePick.distance_label} ({activePick.bearing_arrow} {activePick.bearing_label}) · вариантов:{" "}
                  {activePick.total_candidates}
                </div>
              </div>
              <button
                className="icon-close"
                aria-label="Закрыть карточку"
                onClick={() => setActivePick(null)}
              >
                ✕
              </button>
            </div>
            {activePick.item.note && <div className="pick-note">«{activePick.item.note}»</div>}
            <div className="sheet-actions">
              <button
                className="btn btn-primary btn-sm"
                onClick={async () => {
                  await api.visitWishlist(activePick.item.id);
                  setActivePick(null);
                  haptic("success");
                  showToast("Перенесено в посещённые!");
                  await loadState(year);
                }}
              >
                ✅ Я здесь!
              </button>
              <button
                className="btn btn-ghost btn-sm"
                disabled={rerolling}
                onClick={async () => {
                  setRerolling(true);
                  try {
                    const res = await api.pickRandomNearby(
                      mapCenter.lat,
                      mapCenter.lon,
                      pickRadiusKm,
                      activePick.item.id
                    );
                    setActivePick(res);
                    haptic("select");
                    flyTo(res.item.lat, res.item.lon, 14.5);
                  } catch (err) {
                    showToast(err instanceof Error ? err.message : "Больше вариантов нет");
                  } finally {
                    setRerolling(false);
                  }
                }}
              >
                {rerolling ? "…" : "🎲 Ещё"}
              </button>
            </div>
          </div>
        )}

        {tab === "map" && (
          <button
            className="fab-checkin"
            disabled={checkingIn}
            onClick={handleQuickCheckin}
            title="Отметиться по текущей геопозиции"
          >
            {checkingIn ? "…" : "📍"}
          </button>
        )}
      </div>

      {/* Overlay drawer for non-map tabs */}
      {tab !== "map" && (
        <div className="drawer-panel">
          {tab === "stats" && (
            <StatsDrawer
              mapState={mapState}
              selectedYear={year}
              onChangeYear={(yr) => setYear(yr)}
              onFlyTo={flyTo}
            />
          )}
          {tab === "wishlist" && (
            <WishlistPanel
              items={mapState?.wishlist ?? []}
              mapCenter={mapCenter}
              activePick={activePick}
              onPickChange={(p, radius) => {
                setActivePick(p);
                if (radius !== undefined) setPickRadiusKm(radius);
              }}
              onFlyTo={flyTo}
              onEnterPickMode={() => {
                setTab("map");
                setPickMode(true);
              }}
              onVisit={async (id) => {
                await api.visitWishlist(id);
                if (activePick?.item.id === id) setActivePick(null);
                haptic("success");
                showToast("Перенесено в посещённые!");
                await loadState(year);
              }}
              onDelete={async (id) => {
                await api.deleteWishlist(id);
                if (activePick?.item.id === id) setActivePick(null);
                showToast("Точка удалена");
                await loadState(year);
              }}
            />
          )}
          {tab === "privacy" && (
            <PrivacySettings
              zones={mapState?.privacy_zones ?? []}
              showZonesOnMap={showPrivacyZones}
              mapCenter={mapCenter}
              onToggleShowZones={() => setShowPrivacyZones((v) => !v)}
              onAddZone={async (label, lat, lon, radiusM) => {
                await api.createPrivacyZone({ label, lat, lon, radius_m: radiusM });
                haptic("success");
                showToast(`Зона «${label}» добавлена`);
                await loadState(year);
              }}
              onDeleteZone={async (id) => {
                await api.deletePrivacyZone(id);
                showToast("Зона удалена");
                await loadState(year);
              }}
              onFlyTo={flyTo}
            />
          )}
        </div>
      )}

      {/* Pin detail bottom sheet */}
      <CheckinSheet
        checkin={selectedCheckin}
        wishlistItem={selectedWishlist}
        onClose={() => {
          setSelectedCheckin(null);
          setSelectedWishlist(null);
        }}
        onSaveCheckin={async (id, placeName, note) => {
          await api.updateCheckin(id, { place_name: placeName, note });
          showToast("Сохранено");
          await loadState(year);
        }}
        onDeleteCheckin={async (id) => {
          await api.deleteCheckin(id);
          showToast("Отметка удалена");
          await loadState(year);
        }}
        onVisitWishlist={async (id) => {
          await api.visitWishlist(id);
          haptic("success");
          showToast("Отмечено как посещённое!");
          await loadState(year);
        }}
        onDeleteWishlist={async (id) => {
          await api.deleteWishlist(id);
          showToast("Удалено из планов");
          await loadState(year);
        }}
        onFlyTo={flyTo}
      />

      {/* Bottom navigation bar */}
      <nav className="bottom-nav">
        <button className={`nav-btn ${tab === "map" ? "nav-active" : ""}`} onClick={() => setTab("map")}>
          <span className="nav-icon">🗺</span>
          <span>Карта</span>
        </button>
        <button className={`nav-btn ${tab === "stats" ? "nav-active" : ""}`} onClick={() => setTab("stats")}>
          <span className="nav-icon">📊</span>
          <span>Итоги</span>
        </button>
        <button className={`nav-btn ${tab === "wishlist" ? "nav-active" : ""}`} onClick={() => setTab("wishlist")}>
          <span className="nav-icon">📌</span>
          <span>Планы</span>
        </button>
        <button className={`nav-btn ${tab === "privacy" ? "nav-active" : ""}`} onClick={() => setTab("privacy")}>
          <span className="nav-icon">🛡</span>
          <span>Приватность</span>
        </button>
      </nav>
    </div>
  );
}
