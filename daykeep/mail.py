"""Opt-in, read-only IMAP ingestion for a user-selected forwarding folder."""
from __future__ import annotations

import hashlib
import imaplib
import re
import socket
import ssl
import threading
import time
from email import policy
from email.parser import BytesParser
from pathlib import Path

from .network import FetchError, resolve_public_host

MAX_MESSAGE = 12 * 1024 * 1024
_mail_lock = threading.Lock()


class PublicIMAP(imaplib.IMAP4_SSL):
    def _create_socket(self, timeout):
        addresses = resolve_public_host(self.host, self.port)
        raw = socket.create_connection((addresses[0], self.port), timeout=timeout)
        try:
            return self.ssl_context.wrap_socket(raw, server_hostname=self.host)
        except Exception:
            raw.close()
            raise


class _BudgetExpired(Exception):
    pass


def _bytes_response(data) -> bytes:
    return b" ".join(value if isinstance(value, bytes) else b"" for value in data or [])


def sync_email(repo, ingest_callback, max_messages=50, max_attachments=20, budget_seconds=None) -> dict:
    """Import newest pending messages, without changing Seen or deleting mail.

    Mobile callers provide small message/attachment/time budgets and an ingest
    callback which saves originals without OCR. Partial attachment cursors are
    persisted so later runs finish the import; the complete original .eml is
    always retained. Desktop defaults retain the previous batch sizes.
    """
    if not _mail_lock.acquire(blocking=False):
        return {"imported": 0, "skipped": 0, "errors": ["A mailbox sync is already running."]}
    client = None
    deadline = None if budget_seconds is None else time.monotonic() + max(0, budget_seconds)
    result = {"imported": 0, "skipped": 0, "errors": [], "attachments_imported": 0}

    def remaining(limit=15):
        available = float(limit) if deadline is None else min(float(limit), deadline - time.monotonic())
        if available < 0.1:
            raise _BudgetExpired()
        if client is not None and getattr(client, "sock", None):
            client.sock.settimeout(available)
        return available

    def checkpoint(state, document, attachment_total):
        state["pending_attachments"] = max(0, attachment_total - state.get("attachment_offset", 0))
        state["complete"] = state["pending_attachments"] == 0
        repo.save("mail_imports", state)
        saved = repo.get("documents", document["id"])
        if saved is not None:
            note = str(saved.get("extraction_note", "")).partition("\nAttachment import pending:")[0]
            if state["pending_attachments"]:
                note += (f"\nAttachment import pending: {state['pending_attachments']} supported attachment(s) "
                         "will be saved in a later check. All attachments remain in the original email.")
            changes = {"extraction_note": note, "email_attachments_pending": state["pending_attachments"]}
            if hasattr(repo, "patch"):
                repo.patch("documents", document["id"], changes)
            else:
                saved.update(changes)
                repo.save("documents", saved)

    try:
        max_messages = max(0, min(50, int(max_messages)))
        max_attachments = max(1, min(20, int(max_attachments)))
        if max_messages == 0:
            return result
        remaining()
        settings = repo.get_settings(include_secrets=True)
        host = str(settings.get("imap_host", "")).strip()
        user = str(settings.get("imap_user", "")).strip()
        password = settings.get("imap_password", "")
        folder = str(settings.get("imap_folder", "INBOX")).strip()
        try:
            port = int(settings.get("imap_port", 993))
        except (ValueError, TypeError):
            raise ValueError("Enter a valid IMAP port.") from None
        if not host or not user or not password:
            raise ValueError("Add the mailbox host, username and app password in Settings first.")
        if port != 993:
            raise ValueError("Mailbox sync requires IMAP over TLS on port 993.")
        if not folder or any(ord(c) < 32 for c in folder) or len(folder) > 200:
            raise ValueError("Enter a valid mailbox folder name.")
        if any(c in host for c in "/@?#") or len(host) > 253:
            raise ValueError("Enter a hostname, such as imap.example.com.")
        client = PublicIMAP(host, port=port, ssl_context=ssl.create_default_context(), timeout=remaining())
        remaining()
        client.login(user, password)
        quoted = '"' + folder.replace('\\', '\\\\').replace('"', '\\"') + '"'
        remaining()
        status, _ = client.select(quoted, readonly=True)
        if status != "OK":
            raise ValueError("The mailbox folder could not be opened. Check its name.")
        validity_type, validity_data = client.response("UIDVALIDITY")
        validity = _bytes_response(validity_data).decode("ascii", errors="ignore").strip()
        if not validity or not validity.isdigit():
            raise ValueError("The mailbox did not provide a valid UIDVALIDITY value.")
        remaining()
        status, data = client.uid("search", None, "ALL")
        if status != "OK":
            raise ValueError("The mailbox could not be searched.")
        all_uids = [uid for uid in _bytes_response(data).split() if uid.isdigit()]
        account = hashlib.sha256(f"{host}:{port}:{user}:{folder}:{validity}".encode()).hexdigest()
        known = {row["id"] for row in repo.list("mail_imports") if row.get("complete", True)}
        pending = [uid for uid in all_uids if f"{account}:{uid.decode()}" not in known]
        candidates = pending[-max_messages:]
        result["skipped"] = len(all_uids) - len(pending)
        for uid in candidates:
            remaining()
            key = f"{account}:{uid.decode()}"
            previous = repo.get("mail_imports", key)
            if previous and previous.get("complete", True):
                result["skipped"] += 1
                continue
            try:
                status, data = client.uid("fetch", uid, "(RFC822.SIZE)")
                size_match = re.search(rb"RFC822.SIZE\s+(\d+)", _bytes_response(data), re.I)
                if status != "OK" or not size_match:
                    raise ValueError("Could not check message size.")
                if int(size_match.group(1)) > MAX_MESSAGE:
                    result["errors"].append(f"Message {uid.decode()} exceeds the 12 MiB limit and was skipped.")
                    repo.save("mail_imports", {"id": key, "skip_reason": "Message exceeded the 12 MiB limit.", "complete": True})
                    continue
                remaining()
                status, data = client.uid("fetch", uid, "(BODY.PEEK[])")
                raw = next((entry[1] for entry in data or [] if isinstance(entry, tuple) and isinstance(entry[1], bytes)), None)
                if status != "OK" or raw is None or len(raw) > MAX_MESSAGE:
                    raise ValueError("Message content could not be safely downloaded.")
                remaining()
                message = BytesParser(policy=policy.default).parsebytes(raw)
                title = re.sub(r"[^\w .()-]", "_", str(message.get("subject", "Forwarded email")))[:100].strip() or "Forwarded email"
                document = ingest_callback(title + ".eml", raw)
                supported = [part for part in message.walk() if part.get_filename() and not part.is_multipart()
                             and Path(part.get_filename()).suffix.lower() in {".pdf", ".png", ".jpg", ".jpeg", ".txt", ".eml"}]
                state = previous or {"id": key, "document_id": document["id"], "attachments": 0, "attachment_offset": 0}
                state["document_id"] = document["id"]
                checkpoint(state, document, len(supported))
                if previous is None:
                    result["imported"] += 1
                start = int(state.get("attachment_offset", 0))
                for position in range(start, min(len(supported), start + max_attachments)):
                    remaining()
                    part = supported[position]
                    payload = part.get_payload(decode=True)
                    if payload:
                        ingest_callback(part.get_filename(), payload)
                        state["attachments"] = int(state.get("attachments", 0)) + 1
                        result["attachments_imported"] += 1
                    state["attachment_offset"] = position + 1
                    checkpoint(state, document, len(supported))
            except (ValueError, OSError, imaplib.IMAP4.error):
                result["errors"].append(f"Message {uid.decode()} could not be fully imported and will be retried.")
        return result
    except _BudgetExpired:
        result["errors"].append("Mailbox check paused at its time limit. Remaining messages and attachments will continue in a later check.")
        return result
    except (imaplib.IMAP4.error, OSError, ssl.SSLError, FetchError):
        raise ValueError("Mailbox connection failed. Check the host, folder, username and app password.") from None
    finally:
        if client is not None:
            try:
                if deadline is not None and deadline - time.monotonic() < 0.1:
                    client.shutdown()
                else:
                    if getattr(client, "sock", None):
                        client.sock.settimeout(2 if deadline is None else max(0.1, min(2, deadline - time.monotonic())))
                    client.logout()
            except (OSError, imaplib.IMAP4.error):
                pass
        _mail_lock.release()
