"""Portable validation and formatting shared by web and native Android runtimes.

This module deliberately depends only on the Python standard library.
"""
from datetime import date
import hashlib
import hmac
import ipaddress
import math
import re
import secrets
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from .db import DEFAULT_SETTINGS

ITEM_FIELDS = {"kind", "title", "merchant", "amount_minor", "currency", "due_date", "recurrence", "status", "notes", "document_id", "confirmed"}
WATCH_FIELDS = {"title", "url", "include_terms", "exclude_terms", "price_below", "currency", "interval_minutes", "enabled"}

def _password_hash(password):
    salt = secrets.token_bytes(16)
    value = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000)
    return f"pbkdf2-sha256$600000${salt.hex()}${value.hex()}"


def _password_matches(password, stored):
    try:
        _, iterations, salt, expected = stored.split("$")
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iterations))
        return hmac.compare_digest(actual, bytes.fromhex(expected))
    except (TypeError, ValueError):
        return False


def _text(value, field, maximum=200, required=False):
    if not isinstance(value, str):
        raise ValueError(f"{field} must be text.")
    value = value.strip()
    if len(value) > maximum or (required and not value):
        raise ValueError(f"{field} must contain {'1–' if required else 'no more than '}{maximum} characters.")
    return value


def _boolean(value, field):
    if not isinstance(value, bool):
        raise ValueError(f"{field} must be true or false.")
    return value


def _date(value, field="due_date"):
    if value is None or value == "":
        return None
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError(f"{field} must use YYYY-MM-DD.")
    try:
        date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"{field} is not a valid date.") from None
    return value


def _currency(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z]{3}", value):
        raise ValueError("currency must be a three-letter currency code.")
    return value.upper()


def _public_url(value, field="url"):
    value = _text(value, field, 2048, True)
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        raise ValueError(f"{field} is not a valid URL.") from None
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
        raise ValueError(f"{field} must be a public HTTP or HTTPS URL without credentials.")
    if port is not None and port not in {80, 443}:
        raise ValueError(f"{field} may only use ports 80 or 443.")
    host = parts.hostname.lower().rstrip(".")
    if host in {"localhost", "localhost.localdomain"} or host.endswith((".localhost", ".local", ".internal")):
        raise ValueError(f"{field} must point to a public website.")
    try:
        address = ipaddress.ip_address(host)
        if not address.is_global:
            raise ValueError(f"{field} must point to a public website.")
    except ValueError as exc:
        if "public website" in str(exc):
            raise
    if any(ord(char) < 32 for char in value) or "\\" in value:
        raise ValueError(f"{field} contains invalid characters.")
    return value


def _validate_item(payload, repo, old=None):
    if not isinstance(payload, dict) or set(payload) - ITEM_FIELDS:
        raise ValueError("Unknown item fields.")
    value = {"kind": "task", "title": "", "merchant": "", "amount_minor": None,
             "currency": "GBP", "due_date": None, "recurrence": "none", "status": "active",
             "notes": "", "document_id": None, "confirmed": True, **(old or {}), **payload}
    for field, maximum, required in [("title", 200, True), ("merchant", 200, False), ("notes", 20000, False)]:
        value[field] = _text(value[field], field, maximum, required)
    if not isinstance(value["kind"], str) or value["kind"] not in {"document", "bill", "subscription", "return", "warranty", "task"}:
        raise ValueError("Choose a valid item kind.")
    if not isinstance(value["status"], str) or value["status"] not in {"active", "completed", "cancelled"}:
        raise ValueError("Choose a valid item status.")
    if not isinstance(value["recurrence"], str) or value["recurrence"] not in {"none", "weekly", "monthly", "yearly"}:
        raise ValueError("Choose a valid recurrence.")
    value["currency"] = _currency(value["currency"])
    value["due_date"] = _date(value["due_date"])
    value["confirmed"] = _boolean(value["confirmed"], "confirmed")
    amount = value["amount_minor"]
    if amount is not None and (isinstance(amount, bool) or not isinstance(amount, int) or amount < 0 or amount > 100_000_000_000):
        raise ValueError("amount_minor must be a nonnegative integer in minor currency units.")
    if value["recurrence"] != "none" and not value["due_date"]:
        raise ValueError("A recurring item needs a due date.")
    document_id = value["document_id"]
    if document_id is not None and (not isinstance(document_id, str) or not repo.get("documents", document_id)):
        raise ValueError("The linked document does not exist.")
    # Any explicit edit supersedes the previous completion, even in the same second.
    value.pop("last_completion_id", None)
    if old and (value["due_date"] != old.get("due_date") or value["status"] != "active" or not value["confirmed"]):
        value.pop("snoozed_until", None)
    if old is None or ("due_date" in payload and payload["due_date"] != old.get("due_date")):
        value["anchor_day"] = date.fromisoformat(value["due_date"]).day if value["due_date"] else None
        value["anchor_month"] = date.fromisoformat(value["due_date"]).month if value["due_date"] else None
    return value


def _validate_watch(payload, old=None):
    if not isinstance(payload, dict) or set(payload) - WATCH_FIELDS:
        raise ValueError("Unknown watch fields.")
    value = {"title": "", "url": "", "include_terms": "", "exclude_terms": "", "price_below": None,
             "currency": "GBP", "interval_minutes": 360, "enabled": True, "last_checked": None,
             "last_changed": None, "last_status": "Not checked", "last_excerpt": "", "last_price": None,
             "error": None, "next_check": None, **(old or {}), **payload}
    value["title"] = _text(value["title"], "title", 200, True)
    value["url"] = _public_url(value["url"])
    for name in ("include_terms", "exclude_terms"):
        value[name] = _text(value[name], name, 2000)
    value["currency"] = _currency(value["currency"])
    interval = value["interval_minutes"]
    if isinstance(interval, bool) or not isinstance(interval, int) or not 15 <= interval <= 10080:
        raise ValueError("Check interval must be between 15 minutes and 7 days.")
    value["enabled"] = _boolean(value["enabled"], "enabled")
    price = value["price_below"]
    if price is not None and (isinstance(price, bool) or not isinstance(price, (int, float)) or not math.isfinite(price) or price < 0 or price > 1e9):
        raise ValueError("Price threshold must be a valid nonnegative number.")
    if old and any(value.get(key) != old.get(key) for key in ("url", "include_terms", "exclude_terms", "price_below", "currency")):
        # A changed condition is a new baseline, and should be checked promptly.
        for key in list(value):
            if key.startswith("last_") or key in {"snapshot_hash", "last_hash", "content_hash", "failure_count", "error", "next_check"}:
                value.pop(key, None)
        value.update(last_checked=None, last_changed=None, last_status="Not checked", last_excerpt="", last_price=None, error=None, next_check=None)
    if old and payload.get("enabled") is True and not old.get("enabled"):
        value["next_check"] = None
    return value


def _validate_settings(payload):
    if not isinstance(payload, dict) or set(payload) - set(DEFAULT_SETTINGS):
        raise ValueError("Unknown settings fields.")
    value = dict(payload)
    if "timezone" in value:
        value["timezone"] = _text(value["timezone"], "timezone", 100, True)
        try:
            ZoneInfo(value["timezone"])
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("Choose a valid IANA timezone, for example Europe/London.") from None
    if "reminder_days" in value:
        days = value["reminder_days"]
        if not isinstance(days, list) or len(days) > 15 or any(isinstance(x, bool) or not isinstance(x, int) or not 0 <= x <= 365 for x in days):
            raise ValueError("Reminder days must be a list of whole numbers between 0 and 365.")
        value["reminder_days"] = sorted(set(days), reverse=True)
    for name in ("ntfy_url", "ntfy_token", "imap_host", "imap_user", "imap_password", "imap_folder"):
        if name in value:
            value[name] = _text(value[name], name, 2048)
            if any(ord(c) < 32 for c in value[name]):
                raise ValueError(f"{name} contains invalid control characters.")
    if value.get("ntfy_url"):
        value["ntfy_url"] = _public_url(value["ntfy_url"], "ntfy_url")
        if urlsplit(value["ntfy_url"]).scheme != "https":
            raise ValueError("Phone notification URLs must use HTTPS.")
    if "imap_port" in value and (isinstance(value["imap_port"], bool) or not isinstance(value["imap_port"], int) or value["imap_port"] != 993):
        raise ValueError("This release supports IMAP over TLS on port 993.")
    if value.get("imap_host"):
        host = value["imap_host"]
        if not re.fullmatch(r"[A-Za-z0-9.-]+", host) or "." not in host:
            raise ValueError("Enter a public IMAP hostname, without a URL or port.")
        _public_url("https://" + host, "imap_host")
    if "imap_enabled" in value:
        _boolean(value["imap_enabled"], "imap_enabled")
    return value


def _public_document(document):
    return {key: value for key, value in document.items() if key not in {"storage_path", "sha256"}}


def _calendar_escape(text):
    return str(text).replace("\\", "\\\\").replace("\n", "\\n").replace(";", "\\;").replace(",", "\\,").replace("\r", "")


def _fold_line(line):
    # RFC5545 folds at 75 octets without splitting a UTF-8 code point.
    pieces, current, length = [], "", 0
    for char in line:
        char_size = len(char.encode("utf-8"))
        if length + char_size > 75:
            pieces.append(current)
            current, length = " ", 1
        current += char
        length += char_size
    pieces.append(current)
    return "\r\n".join(pieces)
