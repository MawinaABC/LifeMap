import { useEffect, useState } from "react";
import { api, type MapState } from "../lib/api";

interface StatsDrawerProps {
  mapState: MapState | null;
  selectedYear: string;
  onChangeYear: (year: string) => void;
  onFlyTo: (lat: number, lon: number, zoom?: number) => void;
}

export function StatsDrawer({ mapState, selectedYear, onChangeYear, onFlyTo }: StatsDrawerProps) {
  const [format, setFormat] = useState<"stories" | "feed">("stories");
  const [theme, setTheme] = useState<"dark" | "light">("dark");
  const [maskPrivate, setMaskPrivate] = useState(true);
  const [posterUrl, setPosterUrl] = useState<string | null>(null);
  const [loadingPoster, setLoadingPoster] = useState(false);
  const [posterError, setPosterError] = useState<string | null>(null);

  useEffect(() => {
    return () => {
      if (posterUrl) URL.revokeObjectURL(posterUrl);
    };
  }, [posterUrl]);

  if (!mapState) return null;
  const { stats, available_years, memories_today } = mapState;

  const generatePoster = async () => {
    setLoadingPoster(true);
    setPosterError(null);
    try {
      const period = selectedYear === "all" ? "all" : selectedYear;
      const blob = await api.fetchPosterBlob({ period, format, theme, maskPrivate });
      if (posterUrl) URL.revokeObjectURL(posterUrl);
      setPosterUrl(URL.createObjectURL(blob));
    } catch (err) {
      setPosterError(err instanceof Error ? err.message : "Ошибка генерации");
    } finally {
      setLoadingPoster(false);
    }
  };

  return (
    <div className="panel-scroll">
      <div className="panel-header">
        <h2>Статистика и постер</h2>
        <p className="panel-sub">Чистая геометрия, 0 ₽ без нейросетей</p>
      </div>

      <div className="chip-row">
        <button
          className={`chip ${selectedYear === "all" ? "chip-active" : ""}`}
          onClick={() => onChangeYear("all")}
        >
          Всё время
        </button>
        {available_years.map((yr) => (
          <button
            key={yr}
            className={`chip ${selectedYear === String(yr) ? "chip-active" : ""}`}
            onClick={() => onChangeYear(String(yr))}
          >
            {yr}
          </button>
        ))}
      </div>

      <div className="stat-grid">
        <div className="stat-card">
          <div className="stat-value">{stats.countries_count}</div>
          <div className="stat-label">Стран</div>
        </div>
        <div className="stat-card">
          <div className="stat-value">{stats.regions_count}</div>
          <div className="stat-label">Регионов</div>
        </div>
        <div className="stat-card">
          <div className="stat-value">{stats.cities_count}</div>
          <div className="stat-label">Городов</div>
        </div>
        <div className="stat-card">
          <div className="stat-value">{stats.checkins_count}</div>
          <div className="stat-label">Отметок</div>
        </div>
        <div className="stat-card stat-warm">
          <div className="stat-value">{Math.round(stats.total_route_km).toLocaleString("ru-RU")} км</div>
          <div className="stat-label">Маршрут</div>
        </div>
        <div className="stat-card stat-accent">
          <div className="stat-value">{stats.district ? `${stats.district.percent.toFixed(1)}%` : "0%"}</div>
          <div className="stat-label">Сетка района</div>
        </div>
      </div>

      {(stats.northernmost || stats.southernmost) && (
        <div className="extremes-card">
          {stats.northernmost && (
            <button
              className="extreme-item"
              onClick={() => onFlyTo(stats.northernmost!.lat, stats.northernmost!.lon, 11)}
            >
              <span className="ext-k">↑ Север</span>
              <span className="ext-v">{stats.northernmost.label}</span>
              <span className="ext-d">{stats.northernmost.lat.toFixed(2)}° с.ш.</span>
            </button>
          )}
          {stats.southernmost && (
            <button
              className="extreme-item"
              onClick={() => onFlyTo(stats.southernmost!.lat, stats.southernmost!.lon, 11)}
            >
              <span className="ext-k">↓ Юг</span>
              <span className="ext-v">{stats.southernmost.label}</span>
              <span className="ext-d">{stats.southernmost.lat.toFixed(2)}° с.ш.</span>
            </button>
          )}
        </div>
      )}

      {memories_today.length > 0 && (
        <div className="memory-banner">
          <div className="memory-k">🕰 В этот день ({memories_today[0].label_ru})</div>
          <div className="memory-v">
            {memories_today[0].checkin.place_name || memories_today[0].checkin.city_name}
            {memories_today[0].checkin.note ? ` — «${memories_today[0].checkin.note}»` : ""}
          </div>
        </div>
      )}

      <div className="poster-box">
        <h3>Постер итогов</h3>
        <div className="chip-row">
          <button
            className={`chip ${format === "stories" ? "chip-active" : ""}`}
            onClick={() => setFormat("stories")}
          >
            Stories 9:16
          </button>
          <button
            className={`chip ${format === "feed" ? "chip-active" : ""}`}
            onClick={() => setFormat("feed")}
          >
            Пост 4:5
          </button>
          <button
            className={`chip ${theme === "dark" ? "chip-active" : ""}`}
            onClick={() => setTheme("dark")}
          >
            Тёмный
          </button>
          <button
            className={`chip ${theme === "light" ? "chip-active" : ""}`}
            onClick={() => setTheme("light")}
          >
            Светлый
          </button>
        </div>

        <label className="toggle-row">
          <span>🛡 Скрыть зоны «Дом / Работа»</span>
          <input
            type="checkbox"
            checked={maskPrivate}
            onChange={(e) => setMaskPrivate(e.target.checked)}
          />
        </label>

        <button className="btn btn-primary btn-full" disabled={loadingPoster} onClick={generatePoster}>
          {loadingPoster ? "Рисуем постер…" : "Собрать постер PNG"}
        </button>

        {posterError && <p className="err-text">{posterError}</p>}

        {posterUrl && (
          <div className="poster-preview">
            <img src={posterUrl} alt="Постер LifeMap" />
            <a className="btn btn-ghost btn-full" href={posterUrl} download={`lifemap-${selectedYear}-${format}.png`}>
              Скачать PNG
            </a>
          </div>
        )}
      </div>
    </div>
  );
}
