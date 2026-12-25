"""Private in-process Android bridge. No HTTP server and no FastAPI dependency.

Only the trusted bundled WebView is allowed to call this module. Native Android
owns device authentication, file pickers, notifications, and background work.
"""
from __future__ import annotations

import base64
import binascii
from datetime import date, datetime, timedelta, timezone
import hashlib
import hmac
import json
import logging
import os
import re
from pathlib import Path
import shutil
import sqlite3
import threading
import time
from urllib.parse import urlsplit
import uuid

from . import __version__ as VERSION
from .db import CompletionConflict, Repository, utcnow
from .domain import (_text, _validate_item, _validate_watch, _validate_settings,
                     _public_document, _calendar_escape, _fold_line)

MAX_UPLOAD = 12 * 1024 * 1024
MAX_JSON = 17 * 1024 * 1024
_lock = threading.RLock()
_background_lock = threading.Lock()
_repo = None
logger = logging.getLogger("daykeep.mobile")


class ApiError(Exception):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _result(body, status=200):
    return _json({"status": status, "body": body})


def _repository():
    if _repo is None:
        raise ApiError(503, "Daykeep is still starting. Try again in a moment.")
    return _repo


def _previous_directory(path):
    return path.parent / ("." + path.name + ".restore-previous")


def _recover_restore(path):
    previous = _previous_directory(path)
    if not path.exists() and previous.is_dir():
        os.rename(previous, path)
    elif path.exists() and previous.is_dir():
        # A crash after the final rename may leave the old directory. Keep the
        # current installation only if its SQLite database is readable.
        try:
            con = sqlite3.connect((path / "daykeep.sqlite3").as_uri() + "?mode=ro", uri=True)
            try:
                good = con.execute("PRAGMA quick_check").fetchone()[0] == "ok"
            finally:
                con.close()
        except sqlite3.Error:
            good = False
        if good:
            shutil.rmtree(previous)
        else:
            failed = path.parent / ("." + path.name + ".failed-restore-" + uuid.uuid4().hex)
            os.rename(path, failed)
            os.rename(previous, path)


def initialize(data_dir):
    global _repo
    try:
        with _lock:
            path = Path(str(data_dir)).expanduser().resolve()
            if not path.is_absolute():
                raise ValueError("The app data directory must be absolute.")
            _recover_restore(path)
            os.environ["DAYKEEP_ANDROID"] = "1"
            if _repo is None or _repo.data_dir != path:
                _repo = Repository(path)
            exports = path / "exports"
            if exports.is_dir():
                cutoff = time.time() - 86400
                for cached in exports.iterdir():
                    try:
                        if not cached.is_symlink() and cached.is_file() and re.fullmatch(r"[0-9a-f]{32}\.(?:json|ics|zip)", cached.name) and cached.stat().st_mtime < cutoff:
                            cached.unlink()
                    except OSError:
                        pass
            return _result({"ready": True, "version": VERSION})
    except (ValueError, OSError, sqlite3.Error) as exc:
        logger.exception("Native initialization failed")
        return _result({"detail": "Daykeep could not open its private data directory."}, 500)


def _record(repo, collection, identifier):
    value = repo.get(collection, identifier)
    if value is None:
        raise ApiError(404, "That record was not found.")
    return value


def _session():
    return {"authenticated": True, "setup_required": False, "csrf_token": "native", "native": True}


def _capabilities():
    runtime = _repository().get("mobile_runtime", "background") or {}
    return {"native": True, "version": VERSION, "pdf": True, "ocr": True,
            "email": True, "background": True, "notifications": "android",
            "worker_last_run": runtime.get("last_run"), "worker_error": runtime.get("error")}


def import_local_document(filename, source):
    """Read a capture or picker result staged by the Android activity."""
    try:
        with open(str(source), "rb") as stream:
            content = stream.read(MAX_UPLOAD + 1)
        with _lock:
            repo = _repository()
            with repo.lock:
                document, created = _ingest_document_unlocked(repo, str(filename), content)
            return _result(_public_document(document), 201 if created else 200)
    except (OSError, ValueError) as exc:
        detail = str(exc) if isinstance(exc, ValueError) else "Daykeep could not read the selected file."
        return _result({"detail": detail}, 400)


def _ingest_document(repo, filename, content, extract=True):
    with repo.lock:
        document, _ = _ingest_document_unlocked(repo, filename, content, extract)
        return document


def _ingest_document_unlocked(repo, filename, content, extract=True):
    from .extraction import extract_document
    filename = _text(filename, "filename", 240, True).replace("\\", "/").split("/")[-1]
    extension = Path(filename).suffix.lower()
    if extension not in {".pdf", ".png", ".jpg", ".jpeg", ".txt", ".eml"}:
        raise ValueError("Supported documents: PDF, PNG, JPG, TXT and EML.")
    if not content or len(content) > MAX_UPLOAD:
        raise ValueError("Upload a nonempty document smaller than 12 MiB.")
    signatures = {".pdf": b"%PDF-", ".png": b"\x89PNG\r\n\x1a\n", ".jpg": b"\xff\xd8", ".jpeg": b"\xff\xd8"}
    if extension in signatures and not content.startswith(signatures[extension]):
        raise ValueError("This file does not match its document type.")
    if extension == ".txt":
        try:
            content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValueError("Text files must be UTF-8 encoded.") from None
        if b"\x00" in content:
            raise ValueError("This file contains binary data instead of text.")
    digest = hashlib.sha256(content).hexdigest()
    for document in repo.list("documents"):
        if hmac.compare_digest(document.get("sha256", ""), digest):
            if extract and document.get("deferred_extraction"):
                document = _extract_saved(repo, document)
            return document, False
    identifier = uuid.uuid4().hex
    path = repo.uploads_dir / (identifier + extension)
    path.write_bytes(content)
    path.chmod(0o600)
    try:
        if extract or extension in {".txt", ".eml"}:
            extraction = extract_document(path, filename)
        else:
            mime = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}[extension]
            extraction = {"text": "", "mime": mime, "extraction_status": "manual", "deferred_extraction": True,
                          "extraction_note": "Saved during a background mailbox check. Use Extract text to process this original on your phone.",
                          "suggestions": {"title": Path(filename).stem, "merchant": "", "kind": "document", "amount_minor": None, "currency": "GBP", "due_date": None}}
        document = {"id": identifier, "filename": filename, "storage_path": path.name,
                    "sha256": digest, "created_at": utcnow(), **extraction}
        return repo.save("documents", document), True
    except Exception:
        path.unlink(missing_ok=True)
        raise


def _extract_saved(repo, document):
    from .extraction import extract_document
    path = (repo.uploads_dir / document["storage_path"]).resolve()
    if path.parent != repo.uploads_dir or not path.is_file():
        raise ApiError(404, "The original document could not be found.")
    changes = {**extract_document(path, document["filename"]), "deferred_extraction": False}
    return repo.patch("documents", document["id"], changes)


def _export_data(repo):
    return {"format": "daykeep-export", "version": 1, "exported_at": utcnow(),
            "items": repo.list("items"), "documents": repo.public_documents(), "watches": repo.list("watches"),
            "transactions": repo.list("transactions"), "history": repo.list("history"), "notifications": repo.list("notifications"),
            "settings": {key: repo.get_settings()[key] for key in ("timezone", "reminder_days")}}


def _calendar(repo):
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Daykeep//Personal administration//EN", "CALSCALE:GREGORIAN"]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    for item in repo.list("items"):
        if item.get("status") != "active" or not item.get("confirmed") or not item.get("due_date"):
            continue
        day = date.fromisoformat(item["due_date"])
        lines.extend(["BEGIN:VEVENT", "UID:" + item["id"] + "@daykeep.local", "DTSTAMP:" + stamp,
                      "DTSTART;VALUE=DATE:" + day.strftime("%Y%m%d"),
                      "DTEND;VALUE=DATE:" + (day + timedelta(days=1)).strftime("%Y%m%d"),
                      "SUMMARY:" + _calendar_escape(item["title"]),
                      "DESCRIPTION:" + _calendar_escape(item.get("notes", "")), "END:VEVENT"])
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold_line(line) for line in lines) + "\r\n"


def _dispatch(method, path, payload):
    repo = _repository()
    parts = path.strip("/").split("/")
    if path == "/api/session" and method == "GET":
        return _session(), 200
    if path in {"/api/login", "/api/setup", "/api/logout"} and method == "POST":
        return _session(), 200
    if path == "/api/health" and method == "GET":
        return {"status": "ok", "version": VERSION}, 200
    if path == "/api/state" and method == "GET":
        return {**repo.agenda_state(), "documents": repo.public_documents(), "watches": repo.list("watches"),
                "notifications": repo.list("notifications"), "capabilities": _capabilities()}, 200
    if path == "/api/items":
        if method == "GET":
            return {"items": repo.list("items")}, 200
        if method == "POST":
            item = _validate_item(payload, repo)
            item.update(id=uuid.uuid4().hex, created_at=utcnow(), updated_at=utcnow())
            return repo.save("items", item), 201
    if len(parts) >= 3 and parts[:2] == ["api", "items"]:
        identifier = parts[2]
        if len(parts) == 4 and parts[3] in {"snooze", "complete", "undo"} and method == "POST":
            try:
                action = {"snooze": repo.snooze_item, "complete": repo.complete_item,
                          "undo": repo.undo_completion}[parts[3]]
                return action(identifier, payload), 200
            except KeyError:
                raise ApiError(404, "That reminder was not found.") from None
            except CompletionConflict as exc:
                raise ApiError(409, str(exc)) from None
        if len(parts) == 3:
            old = _record(repo, "items", identifier)
            if method == "PATCH":
                item = _validate_item(payload, repo, old)
                item["updated_at"] = utcnow()
                if old.get("amount_minor") != item.get("amount_minor"):
                    repo.save("history", {"id": uuid.uuid4().hex, "item_id": identifier, "event": "amount_changed",
                                          "old_amount_minor": old.get("amount_minor"), "amount_minor": item.get("amount_minor"),
                                          "currency": item["currency"], "created_at": utcnow()})
                return repo.save("items", item), 200
            if method == "DELETE":
                repo.delete("items", identifier)
                return {"deleted": True}, 200
    if path == "/api/documents":
        if method == "GET":
            return {"documents": repo.public_documents()}, 200
        if method == "POST":
            if set(payload) != {"filename", "content_base64"}:
                raise ValueError("Provide filename and content_base64.")
            data = payload["content_base64"]
            if not isinstance(data, str) or len(data) > MAX_UPLOAD * 4 // 3 + 4:
                raise ValueError("The document must be smaller than 12 MiB.")
            try:
                content = base64.b64decode(data, validate=True)
            except (binascii.Error, ValueError):
                raise ValueError("The uploaded file is not valid base64.") from None
            return _public_document(_ingest_document(repo, payload["filename"], content)), 201
    if len(parts) == 4 and parts[:2] == ["api", "documents"] and parts[3] == "review" and method == "POST":
        if set(payload) != {"reviewed"} or not isinstance(payload["reviewed"], bool):
            raise ValueError("Choose whether this document has been reviewed.")
        document = repo.patch("documents", parts[2], payload)
        if document is None:
            raise ApiError(404, "That document was not found.")
        return _public_document(document), 200
    if len(parts) == 4 and parts[:2] == ["api", "documents"] and parts[3] == "extract" and method == "POST":
        return _public_document(_extract_saved(repo, _record(repo, "documents", parts[2]))), 200
    if len(parts) == 3 and parts[:2] == ["api", "documents"] and method == "DELETE":
        document = _record(repo, "documents", parts[2])
        if any(item.get("document_id") == parts[2] for item in repo.list("items")):
            raise ApiError(409, "Unlink this document from its items before deleting it.")
        original = (repo.uploads_dir / document["storage_path"]).resolve()
        if original.parent != repo.uploads_dir:
            raise ApiError(409, "Invalid stored document path.")
        repo.delete("documents", parts[2])
        original.unlink(missing_ok=True)
        return {"deleted": True}, 200
    if path == "/api/watches":
        if method == "GET":
            return {"watches": repo.list("watches")}, 200
        if method == "POST":
            watch = _validate_watch(payload)
            watch.update(id=uuid.uuid4().hex, created_at=utcnow(), updated_at=utcnow())
            return repo.save("watches", watch), 201
    if len(parts) >= 3 and parts[:2] == ["api", "watches"]:
        watch = _record(repo, "watches", parts[2])
        if len(parts) == 4 and parts[3] == "check" and method == "POST":
            from .automation import check_watch
            return check_watch(repo, watch), 200
        if len(parts) == 3 and method == "PATCH":
            watch = _validate_watch(payload, watch)
            watch["updated_at"] = utcnow()
            return repo.save("watches", watch), 200
        if len(parts) == 3 and method == "DELETE":
            repo.delete("watches", parts[2])
            return {"deleted": True}, 200
    if path == "/api/import/transactions" and method == "POST":
        from .finance import import_transactions
        if set(payload) != {"csv_text"}:
            raise ValueError("Send CSV data in csv_text.")
        return import_transactions(repo, _text(payload["csv_text"], "csv_text", 5 * 1024 * 1024, True)), 200
    if path == "/api/settings":
        if method == "GET":
            return repo.get_settings(), 200
        if method == "PATCH":
            changes = _validate_settings(payload)
            effective = {**repo.get_settings(include_secrets=True), **changes}
            if effective.get("imap_enabled") and not all(effective.get(key) for key in ("imap_host", "imap_user", "imap_password", "imap_folder")):
                raise ValueError("Enter the mailbox host, username, app password and folder before enabling email import.")
            return repo.update_settings(changes), 200
    if path == "/api/integrations/email/sync" and method == "POST":
        from .mail import sync_email
        return sync_email(repo, lambda filename, content: _ingest_document(repo, filename, content)), 200
    if path == "/api/notifications" and method == "GET":
        return {"notifications": repo.list("notifications")}, 200
    if path == "/api/notifications/read-all" and method == "POST":
        changed = sum(bool(repo.patch("notifications", record["id"], {"read": True})) for record in repo.list("notifications"))
        return {"updated": changed}, 200
    if len(parts) == 4 and parts[:2] == ["api", "notifications"] and parts[3] == "read" and method == "POST":
        _record(repo, "notifications", parts[2])
        return repo.patch("notifications", parts[2], {"read": True}), 200
    if path == "/api/export" and method == "GET":
        return _export_data(repo), 200
    if method == "GET" and (path in {"/api/backup", "/api/calendar.ics"} or (len(parts) == 4 and parts[:2] == ["api", "documents"] and parts[3] == "download")):
        return {"download": True, "export_path": path}, 200
    raise ApiError(404, "This action was not found.")


def dispatch(method, path, bodyJSON="{}"):
    try:
        method, path = str(method).upper(), str(path)
        if method not in {"GET", "POST", "PATCH", "DELETE"}:
            raise ApiError(405, "This method is not supported.")
        parsed = urlsplit(path)
        if parsed.scheme or parsed.netloc or not parsed.path.startswith("/api/"):
            raise ApiError(404, "This action was not found.")
        bodyJSON = str(bodyJSON or "{}")
        if len(bodyJSON) > MAX_JSON:
            raise ApiError(413, "The request is too large.")
        payload = json.loads(bodyJSON)
        if not isinstance(payload, dict):
            raise ValueError("Request data must be a JSON object.")
        with _lock:
            body, status = _dispatch(method, parsed.path, payload)
            return _result(body, status)
    except ApiError as exc:
        return _result({"detail": exc.detail}, exc.status)
    except (ValueError, TypeError, KeyError) as exc:
        return _result({"detail": str(exc) or "Invalid request data."}, 422)
    except Exception:
        logger.exception("Native operation failed")
        return _result({"detail": "Daykeep could not complete that action. Your saved data has been kept."}, 500)


def export_file(path):
    try:
        with _lock:
            repo = _repository()
            path = str(path)
            parts = path.strip("/").split("/")
            if len(parts) == 4 and parts[:2] == ["api", "documents"] and parts[3] == "download":
                document = _record(repo, "documents", parts[2])
                original = (repo.uploads_dir / document["storage_path"]).resolve()
                if original.parent != repo.uploads_dir or not original.is_file():
                    raise ApiError(404, "The original document could not be found.")
                return _json({"path": str(original), "filename": document["filename"], "mime": document.get("mime", "application/octet-stream")})
            exports = repo.data_dir / "exports"
            exports.mkdir(exist_ok=True, mode=0o700)
            if path == "/api/export":
                filename, mime = "daykeep-export.json", "application/json"
                target = exports / (uuid.uuid4().hex + ".json")
                target.write_text(json.dumps(_export_data(repo), ensure_ascii=False, indent=2), encoding="utf-8")
            elif path == "/api/calendar.ics":
                filename, mime = "daykeep.ics", "text/calendar"
                target = exports / (uuid.uuid4().hex + ".ics")
                target.write_text(_calendar(repo), encoding="utf-8", newline="")
            elif path == "/api/backup":
                from .backup import create_archive
                filename, mime = "daykeep-backup.zip", "application/zip"
                target = create_archive(repo, exports / (uuid.uuid4().hex + ".zip"))
            else:
                raise ApiError(404, "That download was not found.")
            target.chmod(0o600)
            return _json({"path": str(target), "filename": filename, "mime": mime})
    except (ApiError, ValueError, OSError) as exc:
        return _json({"error": str(exc)})
    except Exception:
        logger.exception("Native export failed")
        return _json({"error": "Daykeep could not prepare this file."})


def release_export(path):
    try:
        with _lock:
            exports = _repository().data_dir / "exports"
            target = Path(str(path)).resolve()
            if target.parent != exports or not re.fullmatch(r"[0-9a-f]{32}\.(?:json|ics|zip)", target.name):
                return _json({"released": False})
            existed = target.is_file()
            target.unlink(missing_ok=True)
            return _json({"released": existed})
    except (OSError, ApiError):
        return _json({"released": False})


def _pending(repo, identifier=None, include_delivered=False):
    # notification_keys also identifies the original due date for 1.0 backups.
    # Only the newest stage for a given deadline is appropriate for delivery.
    query = """SELECT n.payload, k.key FROM records n
               LEFT JOIN notification_keys k ON k.notification_id = n.id
               WHERE n.collection = 'notifications' ORDER BY n.rowid DESC"""
    pending = []
    newest = set()
    items = {item["id"]: item for item in repo.list("items")}
    watches = {watch["id"]: watch for watch in repo.list("watches")}
    with repo.connection() as con:
        for row in con.execute(query):
            note = json.loads(row["payload"])
            item_id = note.get("item_id")
            if item_id:
                item = items.get(item_id)
                if not item or item["status"] != "active" or not item.get("confirmed"):
                    continue
                key = row["key"] or ""
                if key.startswith("due:"):
                    if not key.startswith(f"due:{item_id}:{item.get('due_date')}:") or item_id in newest:
                        continue
                    newest.add(item_id)
                    note["due_date"] = item["due_date"]
            if note.get("watch_id") and not watches.get(note["watch_id"], {}).get("enabled"):
                continue
            if (identifier is None or identifier == note["id"]) and not note.get("read") and (include_delivered or not note.get("native_delivered")):
                pending.append(note)
            if identifier == note["id"] or len(pending) >= 50:
                break
    return pending


def snooze_notification(identifier):
    with _lock:
        repo = _repository()
        with repo.lock:
            notices = _pending(repo, str(identifier), include_delivered=True)
            if not notices or not notices[0].get("due_date"):
                return _json(None)
            note = notices[0]
            item = repo.snooze_item(note["item_id"], {"preset": "hour", "expected_due_date": note["due_date"]})
            return _json({"id": item["id"], "snoozed_until": item["snoozed_until"]})


def pending_notification(identifier):
    with _lock:
        values = _pending(_repository(), str(identifier))
        return _json(values[0] if values else None)


def background_tick():
    from .automation import run_cycle
    # Network calls must not hold the UI dispatch lock. Restore waits for the
    # background lock so the Repository cannot change while this tick is active.
    with _background_lock:
        with _lock:
            repo = _repository()
        started = time.monotonic()
        try:
            run_cycle(repo, max_watch_checks=2, max_delivery_attempts=1, budget_seconds=35)
            runtime = repo.get("mobile_runtime", "background") or {}
            last_email = runtime.get("last_email")
            now = datetime.now(timezone.utc)
            mail_due = not last_email
            if last_email:
                try:
                    mail_due = (now - datetime.fromisoformat(last_email)).total_seconds() >= 900
                except ValueError:
                    mail_due = True
            remaining = 60 - (time.monotonic() - started)
            if remaining > 3 and mail_due and repo.get_settings().get("imap_enabled"):
                from .mail import sync_email
                sync_email(repo, lambda filename, content: _ingest_document(repo, filename, content, extract=False),
                           max_messages=2, max_attachments=2, budget_seconds=min(20, remaining))
                runtime["last_email"] = now.isoformat()
            repo.save("mobile_runtime", {**runtime, "id": "background", "last_run": utcnow(), "error": None})
        except Exception:
            logger.exception("Native background cycle failed")
            repo.save("mobile_runtime", {"id": "background", "last_run": utcnow(), "error": "The last background check failed. Open the app to review your watches."})
        return _json(_pending(repo)[:50])


def ack_notification(identifier):
    with _lock:
        repo = _repository()
        value = repo.patch("notifications", str(identifier), {"native_delivered": True, "native_delivered_at": utcnow()})
        return _json({"ok": value is not None})


def restore_backup_file(archive_path):
    global _repo
    from .backup import restore
    try:
        with _background_lock, _lock:
            repo = _repository()
            archive = Path(str(archive_path))
            if archive.is_symlink() or not archive.is_file():
                raise ValueError("Select a readable Daykeep backup file.")
            if archive.stat().st_size > 1024 * 1024 * 1024:
                raise ValueError("This backup exceeds the supported size.")
            current = repo.data_dir
            staging = current.parent / ("." + current.name + ".restore-new-" + uuid.uuid4().hex)
            previous = _previous_directory(current)
            if previous.exists():
                raise ValueError("A previous restore needs recovery. Restart Daykeep before trying again.")
            try:
                result = restore(archive, staging)
                # Validate imported items and watches against current rules before
                # replacing any live data. Original files were already verified.
                candidate = Repository(staging)
                for item in candidate.list("items"):
                    _validate_item({}, candidate, item)
                for watch in candidate.list("watches"):
                    _validate_watch({}, watch)
                with repo.connection() as con:
                    con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                os.rename(current, previous)
                try:
                    os.rename(staging, current)
                    _repo = Repository(current)
                except Exception:
                    if current.exists():
                        shutil.rmtree(current)
                    os.rename(previous, current)
                    _repo = Repository(current)
                    raise
                shutil.rmtree(previous, ignore_errors=True)
                result.pop("destination", None)
                return _result({"restored": True, **result, "detail": "Backup restored. Optional mailbox and notification connections need to be configured again."})
            finally:
                shutil.rmtree(staging, ignore_errors=True)
    except (ValueError, OSError, sqlite3.Error) as exc:
        return _result({"detail": str(exc)}, 422)
    except Exception:
        logger.exception("Native restore failed")
        return _result({"detail": "The backup could not be restored. Your existing data has been kept."}, 500)
