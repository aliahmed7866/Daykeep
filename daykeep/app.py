"""Authenticated local API and application shell for Daykeep."""
from __future__ import annotations

import base64
import binascii
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
import hashlib
import hmac
import importlib.util
import io
import ipaddress
import json
import logging
import math
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import tempfile
import threading
import time
from urllib.parse import urlsplit
import uuid
import zipfile
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__
from .db import CompletionConflict, Repository, DEFAULT_SETTINGS, utcnow
from .domain import (
    _boolean, _calendar_escape, _currency, _date, _fold_line, _password_hash, _password_matches, _public_document, _public_url, _text, _validate_item, _validate_settings, _validate_watch,
)

logger = logging.getLogger("daykeep")
MAX_UPLOAD = 12 * 1024 * 1024
MAX_REQUEST = 17 * 1024 * 1024
SESSION_AGE = 7 * 86400
COOKIE = "daykeep_session"



class RequestLimitMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") not in {"POST", "PUT", "PATCH"}:
            return await self.app(scope, receive, send)
        size, chunks = 0, []
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            size += len(chunk)
            if size > MAX_REQUEST:
                response = JSONResponse({"detail": "Request is too large. Upload files smaller than 12 MiB."}, status_code=413)
                return await response(scope, receive, send)
            chunks.append(chunk)
            if not message.get("more_body", False):
                break
        body = b"".join(chunks)
        sent = False

        async def limited_receive():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()
        return await self.app(scope, limited_receive, send)




























def create_app(data_dir=None, start_worker=True):
    repo = Repository(data_dir)
    stop = threading.Event()
    worker_status = {"last_run": None, "error": None}
    email_lock = threading.Lock()
    static_dir = Path(__file__).parent / "static"

    def ingest_document(filename, content):
        from .extraction import extract_document
        filename = _text(filename, "filename", 240, True).replace("\\", "/").split("/")[-1]
        extension = Path(filename).suffix.lower()
        allowed = {".pdf", ".png", ".jpg", ".jpeg", ".txt", ".eml"}
        if extension not in allowed:
            raise ValueError("Supported documents: PDF, PNG, JPG, TXT and EML.")
        if not content or len(content) > MAX_UPLOAD:
            raise ValueError("Upload a nonempty document smaller than 12 MiB.")
        if extension == ".pdf" and not content.startswith(b"%PDF-"):
            raise ValueError("This file is not a PDF.")
        if extension == ".png" and not content.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("This file is not a PNG image.")
        if extension in {".jpg", ".jpeg"} and not content.startswith(b"\xff\xd8"):
            raise ValueError("This file is not a JPEG image.")
        if extension == ".txt":
            try:
                content.decode("utf-8-sig")
            except UnicodeDecodeError:
                raise ValueError("Text files must be UTF-8 encoded.") from None
            if b"\x00" in content:
                raise ValueError("This file contains binary data instead of text.")
        digest = hashlib.sha256(content).hexdigest()
        with repo.lock:
            for document in repo.list("documents"):
                if hmac.compare_digest(document.get("sha256", ""), digest):
                    return document
            identifier = uuid.uuid4().hex
            path = repo.uploads_dir / (identifier + extension)
            path.write_bytes(content)
            path.chmod(0o600)
            try:
                extraction = extract_document(path, filename)
                document = {"id": identifier, "filename": filename, "storage_path": path.name,
                            "sha256": digest, "created_at": utcnow(), **extraction}
                repo.save("documents", document)
            except Exception:
                path.unlink(missing_ok=True)
                raise
            return document

    repo.ingest_document = ingest_document

    def worker():
        last_mail = 0
        while not stop.is_set():
            try:
                from .automation import run_cycle
                run_cycle(repo)
                worker_status.update(last_run=utcnow(), error=None)
                if repo.get_settings().get("imap_enabled") and time.monotonic() - last_mail >= 900:
                    last_mail = time.monotonic()
                    if email_lock.acquire(blocking=False):
                        try:
                            from .mail import sync_email
                            sync_email(repo, ingest_document)
                        finally:
                            email_lock.release()
            except Exception:
                logger.exception("A background automation cycle failed")
                worker_status["error"] = "The last automation cycle failed. Check the server log."
            stop.wait(60)

    @asynccontextmanager
    async def lifespan(app):
        thread = None
        if start_worker:
            thread = threading.Thread(target=worker, daemon=True, name="daykeep-worker")
            thread.start()
        yield
        stop.set()
        if thread:
            thread.join(timeout=2)

    app = FastAPI(title="Daykeep", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.repo = repo
    app.add_middleware(RequestLimitMiddleware)

    @app.middleware("http")
    async def security_headers(request, call_next):
        # Prevent DNS rebinding against a localhost service. LAN/reverse-proxy
        # deployments must explicitly name their hosts; '*' is for isolated QA.
        configured_hosts = os.environ.get("DAYKEEP_ALLOWED_HOSTS", "localhost,127.0.0.1,::1")
        allowed_hosts = {host.strip().lower().rstrip(".") for host in configured_hosts.split(",") if host.strip()}
        try:
            hostname = urlsplit("//" + request.headers.get("host", "")).hostname
            valid_host = hostname and ("*" in allowed_hosts or hostname.lower().rstrip(".") in allowed_hosts)
        except ValueError:
            valid_host = False
        if not valid_host:
            response = JSONResponse({"detail": "This hostname is not allowed. Configure DAYKEEP_ALLOWED_HOSTS for a trusted LAN or proxy address."}, status_code=400)
        else:
            response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; worker-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        if request.url.path == "/sw.js":
            response.headers["Cache-Control"] = "no-cache"
            response.headers["Service-Worker-Allowed"] = "/"
        return response

    @app.exception_handler(ValueError)
    async def validation_error(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=422)

    def origin_check(request):
        origin = request.headers.get("origin")
        if origin:
            try:
                incoming = urlsplit(origin)
                expected_scheme = request.url.scheme
                if os.environ.get("DAYKEEP_TRUST_PROXY") == "1":
                    expected_scheme = request.headers.get("x-forwarded-proto", expected_scheme).split(",")[0].strip()
                if incoming.netloc != request.headers.get("host") or incoming.scheme != expected_scheme:
                    raise HTTPException(403, "This request came from a different origin.")
            except ValueError:
                raise HTTPException(403, "Invalid request origin.") from None

    def session_record(request):
        raw = request.cookies.get(COOKIE)
        if not raw or len(raw) > 200:
            return None
        token_hash = hashlib.sha256(raw.encode()).hexdigest()
        with repo.connection() as con:
            row = con.execute("SELECT * FROM sessions WHERE token_hash=? AND expires>?", (token_hash, time.time())).fetchone()
        return dict(row) if row else None

    def authenticated(request: Request):
        session = session_record(request)
        if not session:
            raise HTTPException(401, "Please unlock Daykeep.")
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin_check(request)
            if not hmac.compare_digest(request.headers.get("x-csrf-token", ""), session["csrf"]):
                raise HTTPException(403, "Your session changed. Refresh and try again.")
        return session

    def new_session(request):
        raw, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        with repo.connection() as con:
            con.execute("DELETE FROM sessions WHERE expires<?", (time.time(),))
            con.execute("INSERT INTO sessions VALUES(?,?,?)", (hashlib.sha256(raw.encode()).hexdigest(), csrf, time.time() + SESSION_AGE))
        response = JSONResponse({"authenticated": True, "setup_required": False, "csrf_token": csrf})
        secure = request.url.scheme == "https" or (os.environ.get("DAYKEEP_TRUST_PROXY") == "1" and request.headers.get("x-forwarded-proto", "").split(",")[0].strip() == "https")
        response.set_cookie(COOKIE, raw, httponly=True, secure=secure, samesite="strict", max_age=SESSION_AGE, path="/")
        return response

    def check_login_rate(request):
        client = request.client.host if request.client else "unknown"
        now = time.time()
        with repo.connection() as con:
            row = con.execute("SELECT * FROM login_attempts WHERE client=?", (client,)).fetchone()
            if row and row["reset_at"] > now and row["failures"] >= 10:
                raise HTTPException(429, "Too many attempts. Please try again in 15 minutes.")
            if not row or row["reset_at"] <= now:
                con.execute("INSERT INTO login_attempts VALUES(?,1,?) ON CONFLICT(client) DO UPDATE SET failures=1, reset_at=excluded.reset_at", (client, now + 900))
            else:
                con.execute("UPDATE login_attempts SET failures=failures+1 WHERE client=?", (client,))
        return client

    def get_record(kind, identifier):
        value = repo.get(kind, identifier)
        if not value:
            raise HTTPException(404, "That record was not found.")
        return value

    @app.get("/api/health")
    def health():
        return {"status": "ok", "version": __version__}

    @app.get("/api/session")
    def session(request: Request):
        value = session_record(request)
        response = {"authenticated": bool(value), "setup_required": not repo.has_password()}
        if value:
            response["csrf_token"] = value["csrf"]
        return response

    @app.post("/api/setup")
    async def setup(request: Request):
        origin_check(request)
        client = request.client.host if request.client else ""
        try:
            local = ipaddress.ip_address(client).is_loopback
        except ValueError:
            local = client == "testclient"
        if not local and os.environ.get("DAYKEEP_ALLOW_REMOTE_SETUP") != "1":
            raise HTTPException(403, "Create your password from this computer first, or explicitly enable remote setup.")
        payload = await request.json()
        if not isinstance(payload, dict) or set(payload) != {"password"}:
            raise ValueError("Provide a password.")
        password = _text(payload.get("password"), "password", 1024, True)
        if len(password) < 10:
            raise ValueError("Use a password with at least 10 characters.")
        if repo.has_password():
            raise HTTPException(409, "Daykeep already has a password. Please sign in.")
        password_hash = _password_hash(password)
        with repo.connection() as con:
            try:
                con.execute("INSERT INTO auth VALUES(1,?)", (password_hash,))
            except sqlite3.IntegrityError:
                raise HTTPException(409, "Daykeep already has a password. Please sign in.") from None
        return new_session(request)

    @app.post("/api/login")
    async def login(request: Request):
        origin_check(request)
        client = check_login_rate(request)
        payload = await request.json()
        if not isinstance(payload, dict) or set(payload) != {"password"}:
            raise ValueError("Provide a password.")
        password = _text(payload.get("password"), "password", 1024, True)
        with repo.connection() as con:
            row = con.execute("SELECT password_hash FROM auth WHERE id=1").fetchone()
        if not row or not _password_matches(password, row["password_hash"]):
            raise HTTPException(401, "The password is incorrect.")
        with repo.connection() as con:
            con.execute("DELETE FROM login_attempts WHERE client=?", (client,))
        return new_session(request)

    @app.post("/api/logout")
    def logout(session=Depends(authenticated)):
        with repo.connection() as con:
            con.execute("DELETE FROM sessions WHERE token_hash=?", (session["token_hash"],))
        response = JSONResponse({"authenticated": False, "setup_required": False})
        response.delete_cookie(COOKIE, path="/", samesite="strict")
        return response

    @app.get("/api/state")
    def state(_=Depends(authenticated)):
        return {**repo.agenda_state(), "documents": repo.public_documents(),
                "watches": repo.list("watches"), "notifications": repo.list("notifications"), "capabilities": {
                    "pdf": bool(importlib.util.find_spec("pypdf") or shutil.which("pdftotext")),
                    "ocr": bool(shutil.which("tesseract")), "email": True,
                    "background": start_worker, "notifications": "in-app", "version": __version__,
                    "worker_last_run": worker_status["last_run"], "worker_error": worker_status["error"]}}

    @app.get("/api/items")
    def items(_=Depends(authenticated)):
        return {"items": repo.list("items")}

    @app.post("/api/items", status_code=201)
    def add_item(payload: dict, _=Depends(authenticated)):
        item = _validate_item(payload, repo)
        item.update(id=uuid.uuid4().hex, created_at=utcnow(), updated_at=utcnow())
        return repo.save("items", item)

    @app.patch("/api/items/{identifier}")
    def update_item(identifier: str, payload: dict, _=Depends(authenticated)):
        with repo.lock:
            old = get_record("items", identifier)
            item = _validate_item(payload, repo, old)
            item["updated_at"] = utcnow()
            if old.get("amount_minor") != item.get("amount_minor"):
                repo.save("history", {"id": uuid.uuid4().hex, "item_id": identifier, "event": "amount_changed", "old_amount_minor": old.get("amount_minor"), "amount_minor": item.get("amount_minor"), "currency": item["currency"], "created_at": utcnow()})
            return repo.save("items", item)

    @app.delete("/api/items/{identifier}")
    def delete_item(identifier: str, _=Depends(authenticated)):
        get_record("items", identifier)
        repo.delete("items", identifier)
        return {"deleted": True}

    @app.post("/api/items/{identifier}/snooze")
    def snooze_item(identifier: str, payload: dict, _=Depends(authenticated)):
        try:
            return repo.snooze_item(identifier, payload)
        except KeyError:
            raise HTTPException(404, "That reminder was not found.") from None
        except CompletionConflict as exc:
            raise HTTPException(409, str(exc)) from None

    @app.post("/api/items/{identifier}/complete")
    def complete_item(identifier: str, payload: dict | None = None, _=Depends(authenticated)):
        try:
            return repo.complete_item(identifier, payload or {})
        except KeyError:
            raise HTTPException(404, "That reminder was not found.") from None
        except CompletionConflict as exc:
            raise HTTPException(409, str(exc)) from None

    @app.post("/api/items/{identifier}/undo")
    def undo_completion(identifier: str, payload: dict, _=Depends(authenticated)):
        try:
            return repo.undo_completion(identifier, payload)
        except KeyError:
            raise HTTPException(404, "That reminder was not found.") from None
        except CompletionConflict as exc:
            raise HTTPException(409, str(exc)) from None

    @app.post("/api/documents/{identifier}/review")
    def review_document(identifier: str, payload: dict, _=Depends(authenticated)):
        if set(payload) != {"reviewed"} or not isinstance(payload["reviewed"], bool):
            raise ValueError("Choose whether this document has been reviewed.")
        document = repo.patch("documents", identifier, payload)
        if document is None:
            raise HTTPException(404, "That document was not found.")
        return _public_document(document)

    @app.get("/api/documents")
    def documents(_=Depends(authenticated)):
        return {"documents": repo.public_documents()}

    @app.post("/api/documents", status_code=201)
    def upload_document(payload: dict, _=Depends(authenticated)):
        if set(payload) - {"filename", "content_base64"}:
            raise ValueError("Unknown upload fields.")
        data = payload.get("content_base64")
        if not isinstance(data, str) or len(data) > (MAX_UPLOAD * 4 // 3 + 4):
            raise ValueError("The document must be smaller than 12 MiB.")
        try:
            content = base64.b64decode(data, validate=True)
        except (binascii.Error, ValueError):
            raise ValueError("The uploaded file is not valid base64.") from None
        return _public_document(ingest_document(payload.get("filename"), content))

    @app.get("/api/documents/{identifier}/download")
    def download_document(identifier: str, _=Depends(authenticated)):
        document = get_record("documents", identifier)
        path = (repo.uploads_dir / document["storage_path"]).resolve()
        if path.parent != repo.uploads_dir or not path.is_file():
            raise HTTPException(404, "The original file could not be found.")
        return FileResponse(path, media_type="application/octet-stream", filename=document["filename"], content_disposition_type="attachment")

    @app.delete("/api/documents/{identifier}")
    def delete_document(identifier: str, _=Depends(authenticated)):
        with repo.lock:
            document = get_record("documents", identifier)
            if any(item.get("document_id") == identifier for item in repo.list("items")):
                raise HTTPException(409, "Unlink this document from its items before deleting it.")
            path = (repo.uploads_dir / document["storage_path"]).resolve()
            if path.parent != repo.uploads_dir:
                raise HTTPException(409, "Invalid stored document path.")
            repo.delete("documents", identifier)
            path.unlink(missing_ok=True)
        return {"deleted": True}

    @app.get("/api/watches")
    def watches(_=Depends(authenticated)):
        return {"watches": repo.list("watches")}

    @app.post("/api/watches", status_code=201)
    def add_watch(payload: dict, _=Depends(authenticated)):
        watch = _validate_watch(payload)
        watch.update(id=uuid.uuid4().hex, created_at=utcnow(), updated_at=utcnow())
        return repo.save("watches", watch)

    @app.patch("/api/watches/{identifier}")
    def update_watch(identifier: str, payload: dict, _=Depends(authenticated)):
        with repo.lock:
            watch = _validate_watch(payload, get_record("watches", identifier))
            watch["updated_at"] = utcnow()
            return repo.save("watches", watch)

    @app.delete("/api/watches/{identifier}")
    def delete_watch(identifier: str, _=Depends(authenticated)):
        with repo.lock:
            get_record("watches", identifier)
            repo.delete("watches", identifier)
        return {"deleted": True}

    @app.post("/api/watches/{identifier}/check")
    def check(identifier: str, _=Depends(authenticated)):
        from .automation import check_watch
        watch = get_record("watches", identifier)
        return check_watch(repo, watch)

    @app.post("/api/import/transactions")
    def import_csv(payload: dict, _=Depends(authenticated)):
        from .finance import import_transactions
        if set(payload) != {"csv_text"}:
            raise ValueError("Send CSV data in csv_text.")
        csv_text = _text(payload["csv_text"], "csv_text", 5 * 1024 * 1024, True)
        with repo.lock:
            return import_transactions(repo, csv_text)

    @app.get("/api/settings")
    def settings(_=Depends(authenticated)):
        return repo.get_settings()

    @app.patch("/api/settings")
    def update_settings(payload: dict, _=Depends(authenticated)):
        changes = _validate_settings(payload)
        effective = {**repo.get_settings(include_secrets=True), **changes}
        if effective.get("imap_enabled") and not all(effective.get(key) for key in ("imap_host", "imap_user", "imap_password", "imap_folder")):
            raise ValueError("Enter the mailbox host, username, app password and folder before enabling email import.")
        return repo.update_settings(changes)

    @app.post("/api/integrations/email/sync")
    def sync_mail(_=Depends(authenticated)):
        from .mail import sync_email
        if not email_lock.acquire(blocking=False):
            raise HTTPException(409, "An email import is already running.")
        try:
            return sync_email(repo, ingest_document)
        finally:
            email_lock.release()

    @app.get("/api/notifications")
    def notifications(_=Depends(authenticated)):
        return {"notifications": repo.list("notifications")}

    @app.post("/api/notifications/read-all")
    def mark_all_read(_=Depends(authenticated)):
        updated = 0
        for record in repo.list("notifications"):
            if repo.patch("notifications", record["id"], {"read": True}):
                updated += 1
        return {"updated": updated}

    @app.post("/api/notifications/{identifier}/read")
    def mark_read(identifier: str, _=Depends(authenticated)):
        get_record("notifications", identifier)
        record = repo.patch("notifications", identifier, {"read": True})
        if record is None:
            raise HTTPException(404, "That notification was not found.")
        return record

    def export_data():
        return {"format": "daykeep-export", "version": 1, "exported_at": utcnow(),
                "items": repo.list("items"), "documents": repo.public_documents(), "watches": repo.list("watches"),
                "transactions": repo.list("transactions"), "history": repo.list("history"),
                "notifications": repo.list("notifications"),
                "settings": {key: repo.get_settings()[key] for key in ("timezone", "reminder_days")}}

    @app.get("/api/export")
    def export(_=Depends(authenticated)):
        body = json.dumps(export_data(), ensure_ascii=False, indent=2).encode()
        return Response(body, media_type="application/json", headers={"Content-Disposition": 'attachment; filename="daykeep-export.json"'})

    @app.get("/api/backup")
    def backup(_=Depends(authenticated)):
        # Build a clean database instead of copying authentication and connection secrets.
        with repo.lock, tempfile.TemporaryDirectory(prefix="daykeep-backup-") as directory:
            clean = Repository(Path(directory) / "safe")
            for collection in ("items", "documents", "watches", "transactions", "history", "notifications", "mail_imports"):
                clean.save_many(collection, repo.list(collection))
            clean.update_settings({key: repo.get_settings()[key] for key in ("timezone", "reminder_days")})
            with repo.connection() as source, clean.connection() as destination:
                keys = source.execute("SELECT key,notification_id FROM notification_keys").fetchall()
                destination.executemany("INSERT INTO notification_keys VALUES(?,?)", [(row[0], row[1]) for row in keys])
            with clean.connection() as connection:
                connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            output = io.BytesIO()
            with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.write(clean.db_path, "daykeep.sqlite3")
                manifest = {"format": "daykeep-backup", "version": 1, "created_at": utcnow(), "authentication_included": False, "connection_secrets_included": False}
                archive.writestr("manifest.json", json.dumps(manifest, indent=2))
                for document in repo.list("documents"):
                    path = (repo.uploads_dir / document["storage_path"]).resolve()
                    if path.parent != repo.uploads_dir or not path.is_file():
                        raise HTTPException(409, f"Original file missing for {document['filename']}; backup was not completed.")
                    archive.write(path, "uploads/" + path.name)
            return Response(output.getvalue(), media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="daykeep-backup.zip"'})

    @app.get("/api/calendar.ics")
    def export_calendar(_=Depends(authenticated)):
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
        return Response("\r\n".join(_fold_line(line) for line in lines) + "\r\n", media_type="text/calendar; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="daykeep.ics"'})

    @app.get("/")
    def index():
        path = static_dir / "index.html"
        if not path.is_file():
            return Response("Daykeep is starting. The application assets are not installed.", media_type="text/plain", status_code=503)
        return FileResponse(path, media_type="text/html", headers={"Cache-Control": "no-cache"})

    @app.get("/manifest.webmanifest")
    def manifest():
        return FileResponse(static_dir / "manifest.webmanifest", media_type="application/manifest+json")

    @app.get("/sw.js")
    def service_worker():
        return FileResponse(static_dir / "sw.js", media_type="application/javascript")

    @app.get("/icon.svg")
    def icon():
        return FileResponse(static_dir / "icon.svg", media_type="image/svg+xml")

    if static_dir.is_dir():
        app.mount("/static", StaticFiles(directory=static_dir), name="static")
    return app
