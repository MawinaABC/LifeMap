CREATE TABLE IF NOT EXISTS users (
    telegram_id INTEGER PRIMARY KEY,
    username TEXT,
    first_name TEXT,
    timezone_offset_min INTEGER NOT NULL DEFAULT 180,
    reminder_hour INTEGER NOT NULL DEFAULT 10,
    reminders_enabled INTEGER NOT NULL DEFAULT 1,
    last_reminded_date TEXT,
    last_checkin_id INTEGER,
    last_checkin_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS checkins (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    place_name TEXT,
    note TEXT,
    photo_file_id TEXT,
    country_code TEXT,
    country_name TEXT,
    region_code TEXT,
    region_name TEXT,
    city_name TEXT,
    grid_cell_id TEXT NOT NULL,
    bot_message_id INTEGER,
    created_at TEXT NOT NULL,
    local_date TEXT NOT NULL,
    local_month_day TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS wishlist_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    title TEXT,
    note TEXT,
    photo_file_id TEXT,
    country_code TEXT,
    city_name TEXT,
    status TEXT NOT NULL DEFAULT 'planned' CHECK (status IN ('planned', 'visited')),
    visited_checkin_id INTEGER REFERENCES checkins(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS privacy_zones (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
    label TEXT NOT NULL,
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    radius_m INTEGER NOT NULL DEFAULT 1000,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fsm_storage (
    storage_key TEXT PRIMARY KEY,
    state TEXT,
    data_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_checkins_user_created ON checkins(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_checkins_user_md ON checkins(user_id, local_month_day);
CREATE INDEX IF NOT EXISTS idx_checkins_user_cell ON checkins(user_id, grid_cell_id);
CREATE INDEX IF NOT EXISTS idx_checkins_user_bot_msg ON checkins(user_id, bot_message_id);
CREATE INDEX IF NOT EXISTS idx_wishlist_user_status ON wishlist_items(user_id, status);
CREATE INDEX IF NOT EXISTS idx_privacy_user ON privacy_zones(user_id);
