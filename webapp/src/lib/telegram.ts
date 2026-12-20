/// <reference types="vite/client" />

export type TelegramLocation = {
  latitude: number;
  longitude: number;
  horizontal_accuracy?: number;
};

interface TgLocationManager {
  isInited: boolean;
  isLocationAvailable: boolean;
  isAccessRequested: boolean;
  isAccessGranted: boolean;
  init: (cb?: () => void) => void;
  getLocation: (cb: (loc: TelegramLocation | null) => void) => void;
  openSettings?: () => void;
}

interface TgWebApp {
  initData: string;
  colorScheme?: "dark" | "light";
  themeParams?: {
    bg_color?: string;
    text_color?: string;
    hint_color?: string;
    button_color?: string;
    button_text_color?: string;
    secondary_bg_color?: string;
  };
  HapticFeedback?: {
    impactOccurred: (style: "light" | "medium" | "heavy") => void;
    notificationOccurred: (type: "error" | "success" | "warning") => void;
    selectionChanged: () => void;
  };
  LocationManager?: TgLocationManager;
  ready: () => void;
  expand: () => void;
  isVersionAtLeast?: (version: string) => boolean;
}

declare global {
  interface Window {
    Telegram?: {
      WebApp?: TgWebApp;
    };
  }
}

export function getWebApp(): TgWebApp | undefined {
  return window.Telegram?.WebApp;
}

export function getInitData(): string {
  return getWebApp()?.initData ?? "";
}

export function getColorScheme(): "dark" | "light" {
  const tgScheme = getWebApp()?.colorScheme;
  if (tgScheme === "light" || tgScheme === "dark") return tgScheme;
  if (window.matchMedia?.("(prefers-color-scheme: light)").matches) return "light";
  return "dark";
}

export function initTelegramApp(): void {
  const wa = getWebApp();
  if (!wa) return;
  try {
    wa.ready();
    wa.expand();
  } catch {
    // Running in plain browser outside Telegram client
  }
}

export function haptic(kind: "light" | "medium" | "success" | "error" | "select"): void {
  const hf = getWebApp()?.HapticFeedback;
  if (!hf) return;
  try {
    if (kind === "select") hf.selectionChanged();
    else if (kind === "success" || kind === "error") hf.notificationOccurred(kind);
    else hf.impactOccurred(kind);
  } catch {
    // ignore
  }
}

export async function requestCurrentLocation(timeoutMs = 3000): Promise<{ lat: number; lon: number }> {
  const lm = getWebApp()?.LocationManager;
  // Only invoke Telegram LocationManager inside a real Telegram WebApp session;
  // outside Telegram, telegram-web-app.js stubs it and init(cb) may never call back.
  if (
    getInitData() &&
    lm &&
    typeof lm.init === "function" &&
    typeof lm.getLocation === "function"
  ) {
    const tgCoords = await new Promise<{ lat: number; lon: number } | null>((resolve) => {
      let settled = false;
      const done = (val: { lat: number; lon: number } | null) => {
        if (settled) return;
        settled = true;
        window.clearTimeout(timer);
        resolve(val);
      };
      const timer = window.setTimeout(() => done(null), timeoutMs);
      try {
        lm.init(() => {
          if (!lm.isInited || !lm.isLocationAvailable) {
            done(null);
            return;
          }
          lm.getLocation((loc) => {
            if (!loc) done(null);
            else done({ lat: loc.latitude, lon: loc.longitude });
          });
        });
      } catch {
        done(null);
      }
    });
    if (tgCoords) return tgCoords;
  }

  // Fallback for desktop web / DEV_MODE browser preview with hard timeout guard
  if (!navigator.geolocation) {
    throw new Error("Геолокация недоступна на этом устройстве. Попробуй отправить точку прямо в чате с ботом.");
  }
  return await new Promise<{ lat: number; lon: number }>((resolve, reject) => {
    let settled = false;
    const finish = (fn: () => void) => {
      if (settled) return;
      settled = true;
      window.clearTimeout(timer);
      fn();
    };
    const timer = window.setTimeout(
      () => finish(() => reject(new Error("Таймаут получения координат"))),
      timeoutMs
    );
    try {
      navigator.geolocation.getCurrentPosition(
        (pos) => finish(() => resolve({ lat: pos.coords.latitude, lon: pos.coords.longitude })),
        (err) => finish(() => reject(new Error(err.message || "Не удалось получить координаты"))),
        { enableHighAccuracy: true, timeout: timeoutMs, maximumAge: 60000 }
      );
    } catch {
      finish(() => reject(new Error("Геолокация недоступна")));
    }
  });
}
