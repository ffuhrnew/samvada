"""SQLite storage for one identity. Plain SQL, a schema version and ordered migrations."""
from __future__ import annotations
import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

# Schema history. A database stores its position in `PRAGMA user_version`; on start every migration after that
# position is applied in order. NEVER edit an existing entry: append a new one, so old databases upgrade cleanly.
MIGRATIONS: list[str] = [
    # 1: initial schema
    """
    CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    CREATE TABLE messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        hash TEXT UNIQUE NOT NULL,
        peer TEXT NOT NULL,
        direction TEXT NOT NULL,          -- 'in' | 'out'
        source TEXT NOT NULL,
        destination TEXT NOT NULL,
        title TEXT NOT NULL DEFAULT '',
        content TEXT NOT NULL DEFAULT '',
        state TEXT NOT NULL,
        method TEXT,
        timestamp REAL NOT NULL,
        is_read INTEGER NOT NULL DEFAULT 0
    );
    CREATE INDEX idx_messages_peer ON messages (peer, timestamp);
    CREATE TABLE announces (
        destination_hash TEXT PRIMARY KEY,
        aspect TEXT NOT NULL,
        identity_hash TEXT,
        display_name TEXT,
        hops INTEGER,
        first_seen REAL NOT NULL,
        last_seen REAL NOT NULL
    );
    CREATE INDEX idx_announces_aspect ON announces (aspect, last_seen);
    CREATE TABLE contacts (
        destination_hash TEXT PRIMARY KEY,
        name TEXT,
        favourite INTEGER NOT NULL DEFAULT 0,
        created REAL NOT NULL
    );
    CREATE TABLE plugin_kv (
        plugin TEXT NOT NULL,
        key TEXT NOT NULL,
        value TEXT NOT NULL,
        PRIMARY KEY (plugin, key)
    );
    """,
]


class Store:
    """All persistent state of one core: settings, messages, announces, contacts, plugin key/value.

    One SQLite connection shared by all threads (RNS callbacks run on their own threads), guarded by an RLock.
    Calls are short and local, so blocking the event loop briefly is acceptable and keeps the code simple.
    Values in `settings` and `plugin_kv` are JSON, so any JSON type can be stored."""
    def __init__(self, path: str | Path) -> None:
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")   # readers never block the writer; survives crashes better
        self._migrate()

    # -- schema -----------------------------------------------------------
    def _migrate(self) -> None:
        with self._lock:
            version = self._db.execute("PRAGMA user_version").fetchone()[0]
            for i, script in enumerate(MIGRATIONS[version:], start=version + 1):
                self._db.executescript(script)
                self._db.execute(f"PRAGMA user_version = {i}")
            self._db.commit()

    @property
    def schema_version(self) -> int:
        with self._lock:
            return self._db.execute("PRAGMA user_version").fetchone()[0]

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _q(self, sql: str, args: tuple = ()) -> list[dict]:
        """Run a SELECT and return rows as plain dicts."""
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, args).fetchall()]

    def _x(self, sql: str, args: tuple = ()) -> int:
        """Run a write, commit at once (no long transactions), return the number of affected rows."""
        with self._lock:
            cur = self._db.execute(sql, args)
            self._db.commit()
            return cur.rowcount

    # -- settings ---------------------------------------------------------
    def get_setting(self, key: str, default: Any = None) -> Any:
        rows = self._q("SELECT value FROM settings WHERE key=?", (key,))
        return json.loads(rows[0]["value"]) if rows else default

    def set_setting(self, key: str, value: Any) -> None:
        self._x("INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(value)))

    # -- messages ---------------------------------------------------------
    def add_message(self, m: dict) -> bool:
        """Insert a message. Returns False if a message with this hash already exists."""
        with self._lock:
            cur = self._db.execute(
                "INSERT OR IGNORE INTO messages (hash, peer, direction, source, destination, title, content,"
                " state, method, timestamp, is_read) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (m["hash"], m["peer"], m["direction"], m["source"], m["destination"], m.get("title", ""),
                 m.get("content", ""), m["state"], m.get("method"), m["timestamp"],
                 1 if m["direction"] == "out" else 0))
            self._db.commit()
            return cur.rowcount > 0

    def set_message_state(self, hash_: str, state: str) -> bool:
        return self._x("UPDATE messages SET state=? WHERE hash=?", (state, hash_)) > 0

    def get_message(self, hash_: str) -> dict | None:
        rows = self._q("SELECT * FROM messages WHERE hash=?", (hash_,))
        return rows[0] if rows else None

    def messages(self, peer: str, limit: int = 50, before: float | None = None) -> list[dict]:
        """One page of a conversation, oldest first. `before` is a timestamp: pass the oldest one you have to
        load older messages (keyset paging, stable while new messages arrive)."""
        if before is None:
            rows = self._q("SELECT * FROM messages WHERE peer=? ORDER BY timestamp DESC, id DESC LIMIT ?",
                           (peer, limit))
        else:
            rows = self._q("SELECT * FROM messages WHERE peer=? AND timestamp<? "
                           "ORDER BY timestamp DESC, id DESC LIMIT ?", (peer, before, limit))
        return list(reversed(rows))

    def conversations(self) -> list[dict]:
        """One row per peer: unread count, last message and a display name, newest conversation first.
        The per-peer lookup is a small N+1 query; fine for hundreds of peers on a local SQLite file."""
        rows = self._q(
            "SELECT m.peer AS peer, MAX(m.timestamp) AS last_timestamp, "
            " SUM(CASE WHEN m.direction='in' AND m.is_read=0 THEN 1 ELSE 0 END) AS unread, "
            " COUNT(*) AS total FROM messages m GROUP BY m.peer ORDER BY last_timestamp DESC")
        for r in rows:
            last = self._q("SELECT content, direction, state FROM messages WHERE peer=? "
                           "ORDER BY timestamp DESC, id DESC LIMIT 1", (r["peer"],))[0]
            r["last_content"], r["last_direction"], r["last_state"] = last["content"], last["direction"], last["state"]
            r["name"] = self.name_for(r["peer"])
        return rows

    def mark_read(self, peer: str) -> int:
        return self._x("UPDATE messages SET is_read=1 WHERE peer=? AND direction='in' AND is_read=0", (peer,))

    def delete_conversation(self, peer: str) -> int:
        return self._x("DELETE FROM messages WHERE peer=?", (peer,))

    def fail_unfinished_outbound(self) -> int:
        """Messages that were still being sent when the app stopped can no longer be processed."""
        return self._x("UPDATE messages SET state='failed' WHERE direction='out' "
                       "AND state IN ('generating','outbound','sending')")

    # -- announces --------------------------------------------------------
    def upsert_announce(self, destination_hash: str, aspect: str, identity_hash: str | None,
                        display_name: str | None, hops: int | None) -> None:
        # Insert or refresh. COALESCE keeps a known name when a later announce carries none.
        now = time.time()
        self._x("INSERT INTO announces (destination_hash, aspect, identity_hash, display_name, hops, first_seen, last_seen) "
                "VALUES (?,?,?,?,?,?,?) ON CONFLICT(destination_hash) DO UPDATE SET "
                "aspect=excluded.aspect, identity_hash=excluded.identity_hash, "
                "display_name=COALESCE(excluded.display_name, announces.display_name), "
                "hops=excluded.hops, last_seen=excluded.last_seen",
                (destination_hash, aspect, identity_hash, display_name, hops, now, now))

    def announces(self, aspect: str | None = None, q: str | None = None, limit: int = 200) -> list[dict]:
        sql, args = "SELECT * FROM announces WHERE 1=1", []
        if aspect:
            sql += " AND aspect=?"; args.append(aspect)
        if q:
            sql += " AND (destination_hash LIKE ? OR display_name LIKE ?)"; args += [f"%{q}%", f"%{q}%"]
        sql += " ORDER BY last_seen DESC LIMIT ?"; args.append(limit)
        return self._q(sql, tuple(args))

    # -- directory (contacts) ----------------------------------------------
    def put_contact(self, destination_hash: str, name: str | None, favourite: bool) -> None:
        self._x("INSERT INTO contacts (destination_hash, name, favourite, created) VALUES (?,?,?,?) "
                "ON CONFLICT(destination_hash) DO UPDATE SET name=excluded.name, favourite=excluded.favourite",
                (destination_hash, name, 1 if favourite else 0, time.time()))

    def contacts(self) -> list[dict]:
        return self._q("SELECT * FROM contacts ORDER BY favourite DESC, name COLLATE NOCASE")

    def delete_contact(self, destination_hash: str) -> bool:
        return self._x("DELETE FROM contacts WHERE destination_hash=?", (destination_hash,)) > 0

    def name_for(self, destination_hash: str) -> str | None:
        """Own name for a peer wins over the name it announced."""
        rows = self._q("SELECT name FROM contacts WHERE destination_hash=? AND name IS NOT NULL AND name<>''",
                       (destination_hash,))
        if rows:
            return rows[0]["name"]
        rows = self._q("SELECT display_name FROM announces WHERE destination_hash=?", (destination_hash,))
        return rows[0]["display_name"] if rows and rows[0]["display_name"] else None

    # -- plugin key/value --------------------------------------------------
    def kv_get(self, plugin: str, key: str, default: Any = None) -> Any:
        rows = self._q("SELECT value FROM plugin_kv WHERE plugin=? AND key=?", (plugin, key))
        return json.loads(rows[0]["value"]) if rows else default

    def kv_set(self, plugin: str, key: str, value: Any) -> None:
        self._x("INSERT INTO plugin_kv (plugin, key, value) VALUES (?,?,?) "
                "ON CONFLICT(plugin, key) DO UPDATE SET value=excluded.value", (plugin, key, json.dumps(value)))

    def kv_delete(self, plugin: str, key: str) -> None:
        self._x("DELETE FROM plugin_kv WHERE plugin=? AND key=?", (plugin, key))

    def kv_keys(self, plugin: str, prefix: str = "") -> list[str]:
        return [r["key"] for r in self._q("SELECT key FROM plugin_kv WHERE plugin=? AND key LIKE ? ORDER BY key",
                                           (plugin, prefix + "%"))]
