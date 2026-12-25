"""SQLite persistence for Daykeep. Each operation gets an isolated connection."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import threading
import uuid

DEFAULT_SETTINGS = {
    "timezone": "Europe/London", "reminder_days": [7, 3, 1, 0],
    "ntfy_url": "", "ntfy_token": "", "imap_host": "", "imap_port": 993,
    "imap_user": "", "imap_password": "", "imap_folder": "INBOX", "imap_enabled": False,
}
SECRET_FIELDS = {"ntfy_token", "imap_password"}


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class CompletionConflict(ValueError):
    pass


class Repository:
    def __init__(self, data_dir=None):
        self.data_dir = Path(data_dir or os.environ.get("DAYKEEP_DATA_DIR") or Path.home() / ".local/share/daykeep").expanduser().resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.uploads_dir = self.data_dir / "uploads"
        self.uploads_dir.mkdir(exist_ok=True, mode=0o700)
        self.db_path = self.data_dir / "daykeep.sqlite3"
        self.lock = threading.RLock()
        with self.connection() as con:
            con.executescript("""
                CREATE TABLE IF NOT EXISTS records (
                    collection TEXT NOT NULL, id TEXT NOT NULL, payload TEXT NOT NULL,
                    PRIMARY KEY(collection, id));
                CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY CHECK(id=1), payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS auth (id INTEGER PRIMARY KEY CHECK(id=1), password_hash TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY, csrf TEXT NOT NULL, expires REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS login_attempts (client TEXT PRIMARY KEY, failures INTEGER NOT NULL, reset_at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS notification_keys (key TEXT PRIMARY KEY, notification_id TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL);
                INSERT INTO schema_version SELECT 1 WHERE NOT EXISTS(SELECT 1 FROM schema_version);
            """)
            con.execute("INSERT OR IGNORE INTO settings VALUES (1, ?)", (json.dumps(DEFAULT_SETTINGS),))
        try:
            self.db_path.chmod(0o600)
        except OSError:
            pass

    def connect(self):
        con = sqlite3.connect(self.db_path, timeout=30)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA busy_timeout=30000")
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA foreign_keys=ON")
        return con

    @contextmanager
    def connection(self):
        con = self.connect()
        try:
            with con:
                yield con
        finally:
            con.close()

    def list(self, kind):
        with self.connection() as con:
            rows = con.execute("SELECT payload FROM records WHERE collection=? ORDER BY rowid DESC", (kind,)).fetchall()
        return [json.loads(row["payload"]) for row in rows]

    def get(self, kind, identifier):
        with self.connection() as con:
            row = con.execute("SELECT payload FROM records WHERE collection=? AND id=?", (kind, str(identifier))).fetchone()
        return json.loads(row["payload"]) if row else None

    def save(self, kind, record):
        value = dict(record)
        value.setdefault("id", uuid.uuid4().hex)
        with self.connection() as con:
            con.execute("INSERT INTO records VALUES(?,?,?) ON CONFLICT(collection,id) DO UPDATE SET payload=excluded.payload", (kind, value["id"], json.dumps(value, ensure_ascii=False, allow_nan=False)))
        return value

    def save_many(self, kind, records):
        values = [dict(record) for record in records]
        for value in values:
            value.setdefault("id", uuid.uuid4().hex)
        with self.connection() as con:
            con.executemany("INSERT INTO records VALUES(?,?,?) ON CONFLICT(collection,id) DO UPDATE SET payload=excluded.payload", [(kind, value["id"], json.dumps(value, ensure_ascii=False, allow_nan=False)) for value in values])
        return values

    def patch(self, kind, identifier, changes):
        """Merge fields atomically so notification reading cannot lose delivery state."""
        if not isinstance(changes, dict) or "id" in changes:
            raise ValueError("Patch fields must be an object without an id.")
        with self.lock, self.connection() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT payload FROM records WHERE collection=? AND id=?", (kind, identifier)).fetchone()
            if not row:
                return None
            value = json.loads(row["payload"])
            value.update(changes)
            con.execute("UPDATE records SET payload=? WHERE collection=? AND id=?", (json.dumps(value, ensure_ascii=False, allow_nan=False), kind, identifier))
        return value

    def delete(self, kind, identifier):
        with self.connection() as con:
            cursor = con.execute("DELETE FROM records WHERE collection=? AND id=?", (kind, identifier))
        return cursor.rowcount > 0

    def snooze_item(self, identifier, payload, now=None):
        if set(payload) != {"preset", "expected_due_date"} or payload["preset"] not in ("hour", "tomorrow"):
            raise ValueError("Choose one hour or tomorrow morning and provide the current due date.")
        now = now or datetime.now(timezone.utc)
        until = now + timedelta(hours=1)
        if payload["preset"] == "tomorrow":
            zone = ZoneInfo(self.get_settings()["timezone"])
            tomorrow = now.astimezone(zone).date() + timedelta(days=1)
            until = datetime.combine(tomorrow, time(9), zone)
        with self.lock, self.connection() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT payload FROM records WHERE collection='items' AND id=?", (identifier,)).fetchone()
            if not row:
                raise KeyError(identifier)
            item = json.loads(row["payload"])
            due = item.get("due_date")
            if not due or due != payload["expected_due_date"] or item.get("status") != "active" or not item.get("confirmed"):
                raise CompletionConflict("Reopen this reminder to see its current deadline.")
            item["snoozed_until"] = until.astimezone(timezone.utc).isoformat(timespec="seconds")
            item.pop("last_completion_id", None)
            item["updated_at"] = utcnow()
            con.execute("UPDATE records SET payload=? WHERE collection='items' AND id=?", (json.dumps(item), identifier))
            rows = con.execute("""SELECT n.id, n.payload FROM records n JOIN notification_keys k ON k.notification_id=n.id
                                  WHERE n.collection='notifications' AND k.key GLOB ?""", (f"due:{identifier}:{due}:*",)).fetchall()
            for notice in rows:
                value = json.loads(notice["payload"])
                if not value.get("read"):
                    value["read"] = True
                    con.execute("UPDATE records SET payload=? WHERE collection='notifications' AND id=?", (json.dumps(value), notice["id"]))
        return item

    def complete_item(self, identifier, payload):
        """Record one occurrence and its history in the same SQLite transaction."""
        from .finance import advance_due_date

        if set(payload) - {"expected_due_date"}:
            raise ValueError("Unknown payment completion fields.")
        with self.lock, self.connection() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT payload FROM records WHERE collection='items' AND id=?", (identifier,)).fetchone()
            if row is None:
                raise KeyError(identifier)
            item = json.loads(row["payload"])
            if not item.get("confirmed"):
                raise CompletionConflict("Confirm the details before completing this item.")
            if item["status"] != "active":
                raise CompletionConflict("This item is no longer active.")
            due = item.get("due_date")
            if "expected_due_date" in payload and payload["expected_due_date"] != due:
                raise CompletionConflict("The due date has already changed. Reopen the item to see its next payment.")
            if item.get("recurrence", "none") != "none" and due:
                item["due_date"] = advance_due_date(due, item["recurrence"], item.get("anchor_day"), item.get("anchor_month"))
            else:
                item["status"] = "completed"
            snoozed = item.pop("snoozed_until", None)
            item["updated_at"] = utcnow()
            event = {"id": uuid.uuid4().hex, "item_id": identifier, "event": "completed", "due_date": due,
                     "amount_minor": item.get("amount_minor"), "currency": item["currency"], "created_at": item["updated_at"]}
            if snoozed:
                event["prior_snooze"] = snoozed
            item["last_completion_id"] = event["id"]
            con.execute("INSERT INTO records VALUES ('history',?,?)", (event["id"], json.dumps(event)))
            con.execute("UPDATE records SET payload=? WHERE collection='items' AND id=?", (json.dumps(item), identifier))
        return item

    def undo_completion(self, identifier, payload):
        """Undo only the particular completion the user saw, without rewinding later edits."""
        from .finance import advance_due_date
        if set(payload) != {"completion_id"} or not isinstance(payload["completion_id"], str) or not payload["completion_id"]:
            raise ValueError("Choose the completion to undo.")
        event_id = payload["completion_id"]
        with self.lock, self.connection() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT payload FROM records WHERE collection='items' AND id=?", (identifier,)).fetchone()
            if not row:
                raise KeyError(identifier)
            item = json.loads(row[0])
            history = con.execute("SELECT payload FROM records WHERE collection='history' AND id=?", (event_id,)).fetchone()
            event = json.loads(history[0]) if history else {}
            if (item.get("last_completion_id") != event_id or event.get("item_id") != identifier
                    or event.get("event") != "completed"):
                raise CompletionConflict("This record has changed. Open it to check the latest details.")
            due = event.get("due_date")
            repeated = item.get("recurrence", "none") != "none"
            expected = advance_due_date(due, item["recurrence"], item.get("anchor_day"), item.get("anchor_month")) if repeated else due
            if item.get("due_date") != expected or item["status"] != ("active" if repeated else "completed"):
                raise CompletionConflict("The due date or status has changed.")
            item.update(due_date=due, status="active", updated_at=utcnow())
            item.pop("last_completion_id")
            if event.get("prior_snooze"):
                item["snoozed_until"] = event["prior_snooze"]
            con.execute("UPDATE records SET payload=? WHERE collection='items' AND id=?", (json.dumps(item), identifier))
            con.execute("DELETE FROM records WHERE collection='history' AND id=?", (event_id,))
        return item

    def agenda_state(self):
        from zoneinfo import ZoneInfo
        from .finance import payment_schedule

        settings = self.get_settings()
        items = self.list("items")
        today = datetime.now(ZoneInfo(settings["timezone"])).date()
        return {"settings": settings, "items": items, "payment_schedule": payment_schedule(items, today)}

    def get_settings(self, include_secrets=False):
        with self.connection() as con:
            row = con.execute("SELECT payload FROM settings WHERE id=1").fetchone()
        values = {**DEFAULT_SETTINGS, **json.loads(row["payload"])}
        for name in SECRET_FIELDS:
            env_value = os.environ.get("DAYKEEP_" + name.upper())
            if env_value:
                values[name] = env_value
        if not include_secrets:
            for name in SECRET_FIELDS:
                values[name + "_configured"] = bool(values.pop(name, ""))
        return values

    def update_settings(self, changes):
        with self.lock, self.connection() as con:
            values = json.loads(con.execute("SELECT payload FROM settings WHERE id=1").fetchone()["payload"])
            values.update(changes)
            con.execute("UPDATE settings SET payload=? WHERE id=1", (json.dumps(values),))
        return self.get_settings()

    def notify(self, title, body, kind="reminder", item_id=None, watch_id=None, document_id=None, dedupe_key=None):
        record = {"id": uuid.uuid4().hex, "title": title, "body": body, "kind": kind,
                  "item_id": item_id, "watch_id": watch_id, "document_id": document_id,
                  "created_at": utcnow(), "read": False, "delivered": False}
        with self.connection() as con:
            if dedupe_key is not None:
                cursor = con.execute("INSERT OR IGNORE INTO notification_keys VALUES(?,?)", (str(dedupe_key), record["id"]))
                if not cursor.rowcount:
                    return None
            con.execute("INSERT INTO records VALUES('notifications',?,?)", (record["id"], json.dumps(record)))
        return record

    def has_password(self):
        with self.connection() as con:
            return con.execute("SELECT 1 FROM auth WHERE id=1").fetchone() is not None

    def public_documents(self):
        return [{k: v for k, v in document.items() if k not in {"storage_path", "sha256"}} for document in self.list("documents")]
