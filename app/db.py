from __future__ import annotations

import json
import time

import aiosqlite

SCHEMA = """
CREATE TABLE IF NOT EXISTS drivers (
    tg_id INTEGER PRIMARY KEY,
    name TEXT, username TEXT, car TEXT, plate TEXT, phone TEXT,
    balance REAL NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 0,      -- 1 — админ включил, получает заявки
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS feed (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,                   -- tg_group | wa_group | fb_group
    source_chat TEXT, source_title TEXT, source_msg_id TEXT, link TEXT,
    text TEXT, summary TEXT,
    route_from TEXT, route_to TEXT, city TEXT,
    trip_date TEXT, trip_time TEXT, pax INTEGER, flight TEXT,
    author_name TEXT, author_username TEXT, author_id TEXT, author_phone TEXT, contact_url TEXT,
    posted_at INTEGER,                      -- когда опубликован пост
    created_at INTEGER NOT NULL             -- когда бот его нашёл
);
CREATE INDEX IF NOT EXISTS feed_created ON feed(created_at);
CREATE TABLE IF NOT EXISTS seen (key TEXT PRIMARY KEY, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS fb_groups (
    key TEXT PRIMARY KEY,           -- адрес группы (slug или id) в нижнем регистре
    url TEXT NOT NULL, group_id TEXT, title TEXT,
    interval_min REAL, next_check_at INTEGER, last_checked_at INTEGER, last_new_at INTEGER,
    checks INTEGER NOT NULL DEFAULT 0, posts INTEGER NOT NULL DEFAULT 0, leads INTEGER NOT NULL DEFAULT 0,
    last_error TEXT
);
"""

# колонки, которых не было в базах прошлых версий
MIGRATIONS = {
    "drivers": {"muted": "INTEGER NOT NULL DEFAULT 0",
                "window_min": "INTEGER"},          # за сколько минут присылать посты (NULL — как в config)
    "feed": {"posted_at": "INTEGER",
             "kind": "TEXT",                       # price | no_price | driver
             "price": "REAL", "currency": "TEXT",
             "lang": "TEXT",                       # язык оригинала
             "text_ru": "TEXT"},                   # суть заявки по-русски
}


class DB:
    def __init__(self, path: str):
        self.path = path
        self.conn: aiosqlite.Connection | None = None

    async def open(self):
        self.conn = await aiosqlite.connect(self.path)
        self.conn.row_factory = aiosqlite.Row
        await self.conn.execute("PRAGMA journal_mode=WAL")
        await self.conn.executescript(SCHEMA)
        for table, columns in MIGRATIONS.items():
            have = {r["name"] for r in await self.all(f"PRAGMA table_info({table})")}
            for col, decl in columns.items():
                if col not in have:
                    await self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
        await self.conn.commit()

    async def close(self):
        if self.conn:
            await self.conn.close()

    # ---------- базовые операции

    async def execute(self, sql: str, params=()) -> aiosqlite.Cursor:
        cur = await self.conn.execute(sql, params)
        await self.conn.commit()
        return cur

    async def one(self, sql: str, params=()) -> dict | None:
        async with self.conn.execute(sql, params) as cur:
            row = await cur.fetchone()
        return dict(row) if row else None

    async def all(self, sql: str, params=()) -> list[dict]:
        async with self.conn.execute(sql, params) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def insert(self, table: str, data: dict) -> int:
        cols = ", ".join(data)
        marks = ", ".join("?" for _ in data)
        cur = await self.execute(f"INSERT INTO {table} ({cols}) VALUES ({marks})", tuple(data.values()))
        return cur.lastrowid

    # ---------- заявки

    async def get_lead(self, lead_id: int) -> dict | None:
        return await self.one("SELECT * FROM feed WHERE id=?", (lead_id,))

    async def recent_leads(self, minutes: int, limit: int = 40) -> list[dict]:
        """Найденные заявки за последние N минут (по времени публикации поста), новые сверху."""
        since = int(time.time() - minutes * 60)
        return await self.all("SELECT * FROM feed WHERE COALESCE(posted_at, created_at) >= ? "
                              "ORDER BY COALESCE(posted_at, created_at) DESC LIMIT ?", (since, limit))

    async def recent_from_author(self, source: str, author_id: str, hours: float) -> dict | None:
        return await self.one("SELECT * FROM feed WHERE source=? AND author_id=? AND created_at>=? ORDER BY id DESC",
                              (source, author_id, int(time.time() - hours * 3600)))

    # ---------- водители

    async def get_driver(self, tg_id: int | None) -> dict | None:
        if not tg_id:
            return None
        return await self.one("SELECT * FROM drivers WHERE tg_id=?", (tg_id,))

    async def find_driver(self, ref: str) -> dict | None:
        ref = ref.strip().lstrip("@")
        if ref.lstrip("-").isdigit():
            return await self.get_driver(int(ref))
        return await self.one("SELECT * FROM drivers WHERE lower(username)=lower(?)", (ref,))

    async def add_driver(self, tg_id: int, name: str, username: str | None, active: bool) -> tuple[dict, bool]:
        """Возвращает (водитель, новый ли)."""
        cur = await self.execute(
            "INSERT OR IGNORE INTO drivers (tg_id, name, username, active, created_at) VALUES (?, ?, ?, ?, ?)",
            (tg_id, name, username, 1 if active else 0, int(time.time())))
        await self.execute("UPDATE drivers SET name=?, username=? WHERE tg_id=?", (name, username, tg_id))
        return await self.get_driver(tg_id), cur.rowcount == 1

    async def set_driver(self, tg_id: int, **fields):
        sets = ", ".join(f"{k}=?" for k in fields)
        await self.execute(f"UPDATE drivers SET {sets} WHERE tg_id=?", (*fields.values(), tg_id))

    async def receivers(self) -> list[dict]:
        return await self.all("SELECT * FROM drivers WHERE active=1 AND muted=0")

    # ---------- служебное

    async def mark_seen(self, key: str) -> bool:
        """True, если ключ новый (сообщение ещё не обрабатывали)."""
        cur = await self.execute("INSERT OR IGNORE INTO seen (key, created_at) VALUES (?, ?)", (key, int(time.time())))
        return cur.rowcount == 1

    async def kv_get(self, key: str, default=None):
        row = await self.one("SELECT value FROM kv WHERE key=?", (key,))
        return row["value"] if row else default

    async def kv_set(self, key: str, value):
        await self.execute(
            "INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value)))

    async def kv_incr(self, key: str) -> int:
        value = int(await self.kv_get(key, 0)) + 1
        await self.kv_set(key, value)
        return value

    async def admin_ids(self) -> set[int]:
        return set(json.loads(await self.kv_get("admins", "[]")))

    async def add_admin(self, tg_id: int):
        ids = await self.admin_ids() | {tg_id}
        await self.kv_set("admins", json.dumps(sorted(ids)))
