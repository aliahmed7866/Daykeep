"""Durable reminders and public website checks; no paid services required."""
from __future__ import annotations

import hashlib
import re
import threading
import time
from contextlib import nullcontext
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .network import FetchError, safe_request

_cycle_lock = threading.Lock()
_watch_locks: dict[str, threading.Lock] = {}
_watch_locks_guard = threading.Lock()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def stamp(value: datetime | None = None) -> str:
    return (value or utcnow()).isoformat()


def parse_stamp(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return result if result.tzinfo else result.replace(tzinfo=timezone.utc)
    except (ValueError, AttributeError):
        return None


class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0
        self.hidden_tags = {"script", "style", "noscript", "svg", "template"}
        self.in_title = False
        self.title_parts = []

    def handle_starttag(self, tag, attrs):
        if tag in self.hidden_tags:
            self.hidden += 1
        if tag == "title":
            self.in_title = True
        if tag in {"p", "div", "li", "br", "tr", "h1", "h2", "article"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.hidden_tags and self.hidden:
            self.hidden -= 1
        if tag == "title":
            self.in_title = False
        if tag in {"p", "div", "li", "tr", "article"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)
            if self.in_title:
                self.title_parts.append(data)


def page_text(body: bytes, content_type: str = "text/html") -> tuple[str, str]:
    allowed = ("text/", "application/xhtml+xml", "application/rss+xml", "application/atom+xml", "application/xml", "application/json")
    if content_type and not any(content_type.lower().startswith(t) for t in allowed):
        raise FetchError("This address does not return a readable web page or feed.")
    charset = re.search(r"charset=([\w-]+)", content_type, re.I)
    encoding = charset.group(1) if charset else "utf-8"
    try:
        source = body.decode(encoding, errors="replace")
    except LookupError:
        source = body.decode("utf-8", errors="replace")
    parser = VisibleText()
    parser.feed(source)
    text = "\n".join(line.strip() for line in "".join(parser.parts).splitlines() if line.strip())
    text = re.sub(r"[ \t]+", " ", text).strip()
    title = " ".join(parser.title_parts).strip()
    if len(text) < 10:
        raise FetchError("No readable page text found. JavaScript-only or sign-in pages need another source.")
    if re.search(r"^(just a moment|access denied|attention required|verify you are human)", title, re.I):
        raise FetchError("This website blocks automated access. Use a public feed or a different source.")
    return text[:500000], title


def terms(value: str) -> list[str]:
    return [part.strip().casefold() for part in re.split(r"[,\n]", value or "") if part.strip()]


def unique_price(text: str, currency: str) -> tuple[float | None, str | None]:
    symbols = {"GBP": "£", "USD": "$", "EUR": "€"}
    symbol = symbols.get(currency.upper())
    prefixes = [re.escape(currency.upper())]
    if symbol:
        prefixes.append(re.escape(symbol))
    money = r"(\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)(?![\d.,])"
    matches = re.findall(r"(?:" + "|".join(prefixes) + r")\s*" + money, text, re.I)
    values = set()
    for raw in matches:
        try:
            amount = Decimal(raw.replace(",", ""))
            if amount.is_finite() and amount >= 0:
                values.add(amount)
        except InvalidOperation:
            pass
    if len(values) == 1:
        return float(next(iter(values))), None
    if not values:
        return None, "No clear price in the selected currency was found."
    return None, "Multiple different prices were found; no price alert was generated."


def check_watch(repo, watch: dict, timeout: float | None = None) -> dict:
    with _watch_locks_guard:
        lock = _watch_locks.setdefault(watch["id"], threading.Lock())
    with lock:
        current = repo.get("watches", watch["id"])
        if current is None:
            return watch
        watch = dict(current)
        configuration_fields = ("url", "include_terms", "exclude_terms", "price_below", "currency", "interval_minutes")
        original_configuration = tuple(watch.get(field) for field in configuration_fields)
        now = utcnow()
        watch["last_checked"] = stamp(now)
        interval = max(15, int(watch.get("interval_minutes", 360)))
        watch["next_check"] = stamp(now + timedelta(minutes=interval))
        try:
            response = safe_request(watch["url"], **({"timeout": timeout} if timeout is not None else {}))
            text, _title = page_text(response.body, response.headers.get("content-type", "text/html"))
            lowered = text.casefold()
            include = terms(watch.get("include_terms", ""))
            exclude = terms(watch.get("exclude_terms", ""))
            matches = all(term in lowered for term in include) and not any(term in lowered for term in exclude)
            price, price_note = unique_price(text, watch.get("currency", "GBP"))
            previous_price = watch.get("last_price")
            watch["last_price"] = price
            if watch.get("price_below") is not None:
                matches = matches and price is not None and Decimal(str(price)) <= Decimal(str(watch["price_below"]))
            digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
            changed = watch.get("content_hash") != digest
            # For requested phrases compare the matching lines. A footer or page
            # clock changing should not repeat the same listing notification.
            if include:
                relevant = "\n".join(line for line in lowered.splitlines() if any(term in line for term in include))
                match_hash = hashlib.sha256(relevant.encode("utf-8")).hexdigest()
                notice_changed = watch.get("last_match_hash") not in (None, match_hash)
                watch["last_match_hash"] = match_hash
            else:
                notice_changed = changed
            if watch.get("price_below") is not None:
                notice_changed = price is not None and previous_price is not None and price < previous_price
            previous_match = watch.get("last_match", False)
            if changed:
                watch["last_changed"] = stamp(now)
            anchor = lowered.find(include[0]) if include else 0
            watch["last_excerpt"] = text[max(0, anchor - 80):max(0, anchor - 80) + 700]
            watch["error"] = None
            watch["failure_count"] = 0
            watch["last_status"] = "Match found" if matches else "No match"
            if watch.get("price_below") is not None and price_note:
                watch["last_status"] = "Price needs review"
                watch["error"] = price_note
            watch["content_hash"] = digest
            watch["last_match"] = matches
            if changed:
                watch["change_sequence"] = int(watch.get("change_sequence", 0)) + 1
            # Never resurrect a deleted watch or overwrite configuration changed
            # while the network request was in flight.
            with getattr(repo, "lock", nullcontext()):
                latest = repo.get("watches", watch["id"])
                if latest is None:
                    return watch
                if tuple(latest.get(field) for field in configuration_fields) != original_configuration:
                    return latest
                for field in ("title", "enabled", "updated_at"):
                    if field in latest:
                        watch[field] = latest[field]
                # A match on the first observation is useful. Unchanged matching text
                # never creates another alert, even after restarting the server.
                if matches and watch.get("enabled", True) and (notice_changed or not previous_match):
                    condition_hash = hashlib.sha256((watch.get("include_terms", "") + "|" + watch.get("exclude_terms", "") + "|" + str(watch.get("price_below")) + "|" + watch.get("currency", "GBP")).encode()).hexdigest()[:12]
                    repo.notify("Opportunity: " + watch["title"], watch["last_excerpt"], kind="opportunity",
                                watch_id=watch["id"], dedupe_key=f"watch:{watch['id']}:{watch.get('change_sequence', 0)}:{digest}:{condition_hash}")
                repo.save("watches", watch)
        except (FetchError, ValueError, OSError) as exc:
            watch["error"] = str(exc)[:400]
            watch["last_status"] = "Check failed"
            watch["failure_count"] = min(12, int(watch.get("failure_count", 0)) + 1)
            delay = min(24 * 60, interval * (2 ** min(6, watch["failure_count"] - 1)))
            watch["next_check"] = stamp(now + timedelta(minutes=delay))
            with getattr(repo, "lock", nullcontext()):
                latest = repo.get("watches", watch["id"])
                if latest is not None and tuple(latest.get(field) for field in configuration_fields) == original_configuration:
                    for field in ("title", "enabled", "updated_at"):
                        if field in latest:
                            watch[field] = latest[field]
                    repo.save("watches", watch)
                elif latest is not None:
                    return latest
        return watch


def due_reminders(repo, now: datetime | None = None) -> None:
    with getattr(repo, "lock", nullcontext()):
        _create_due_reminders(repo, now or utcnow())


def _create_due_reminders(repo, now: datetime) -> None:
    settings = repo.get_settings()
    try:
        local = now.astimezone(ZoneInfo(settings.get("timezone", "Europe/London"))).date()
    except ZoneInfoNotFoundError:
        local = now.date()
    offsets = sorted({int(v) for v in settings.get("reminder_days", [7, 3, 1, 0]) if isinstance(v, int) and 0 <= v <= 365}, reverse=True)
    for item in repo.list("items"):
        if item.get("status") != "active" or not item.get("confirmed") or not item.get("due_date"):
            continue
        try:
            due = date.fromisoformat(item["due_date"])
        except ValueError:
            continue
        days = (due - local).days
        # Catch up after offline time: pick the nearest reached reminder stage;
        # one overdue stage per due date prevents noisy daily overdue alerts.
        reached = [n for n in offsets if days <= n]
        snoozed = parse_stamp(item.get("snoozed_until"))
        if snoozed and now < snoozed:
            continue
        if not reached and not snoozed:
            continue
        stage = ("overdue" if days < 0 else min(reached)) if reached else "followup"
        if snoozed:
            stage = f"{stage}:after:{snoozed.isoformat()}"
        if days < 0:
            label = f"Overdue by {-days} day{'s' if days != -1 else ''}"
        elif days == 0:
            label = "Due today"
        else:
            label = f"Due in {days} day{'s' if days != 1 else ''}"
        body = f"{label}: {item['title']} ({due.isoformat()})."
        if item.get("amount_minor") is not None:
            body += f" {item.get('currency', 'GBP')} {item['amount_minor'] / 100:,.2f}."
        repo.notify(item["title"], body, kind="reminder", item_id=item["id"],
                    document_id=item.get("document_id"), dedupe_key=f"due:{item['id']}:{due.isoformat()}:{stage}")


def deliver_notifications(repo, now: datetime | None = None, max_attempts: int = 20, deadline: float | None = None) -> None:
    now = now or utcnow()
    settings = repo.get_settings(include_secrets=True)
    endpoint = settings.get("ntfy_url", "").strip()
    if not endpoint:
        return
    # Financial and personal content is only transmitted after the owner
    # explicitly configures their notification endpoint in Settings.
    attempted = 0
    for notification in sorted(repo.list("notifications"), key=lambda n: n.get("created_at", "")):
        if attempted >= max(0, max_attempts):
            break
        if deadline is not None and deadline - time.monotonic() < 0.5:
            break
        if notification.get("delivered") or notification.get("read"):
            continue
        retry_at = parse_stamp(notification.get("delivery_next_retry"))
        if retry_at and retry_at > now:
            continue
        attempted += 1
        headers = {"Content-Type": "text/plain; charset=utf-8", "Title": "Daykeep reminder"}
        if settings.get("ntfy_token"):
            headers["Authorization"] = "Bearer " + settings["ntfy_token"]
        payload = f"{notification['title']}\n{notification['body']}".encode("utf-8")[:12000]
        try:
            timeout = 12.0 if deadline is None else max(0.1, min(12.0, (deadline - time.monotonic()) / 2))
            safe_request(endpoint, method="POST", body=payload, headers=headers, max_bytes=32768, timeout=timeout)
            changes = {"delivered": True, "delivered_at": stamp(now),
                       "delivery_error": None, "delivery_next_retry": None}
        except (ValueError, OSError):
            count = int(notification.get("delivery_attempts", 0)) + 1
            changes = {"delivery_attempts": count,
                       "delivery_error": "Phone delivery failed; reminder remains in the app. Will retry.",
                       "delivery_next_retry": stamp(now + timedelta(minutes=min(1440, 2 ** min(count, 10))))}
        # Apply delivery fields atomically to the current record. A user can
        # mark the notice read while the outbound request is in flight.
        repo.patch("notifications", notification["id"], changes)


def run_cycle(repo, max_watch_checks: int | None = None, max_delivery_attempts: int = 20, budget_seconds: float | None = None) -> None:
    if not _cycle_lock.acquire(blocking=False):
        return
    try:
        deadline = None if budget_seconds is None else time.monotonic() + max(0, budget_seconds)
        now = utcnow()
        due_reminders(repo, now)
        checked = 0
        for watch in sorted(repo.list("watches"), key=lambda w: w.get("next_check") or ""):
            if max_watch_checks is not None and checked >= max(0, max_watch_checks):
                break
            if deadline is not None and deadline - time.monotonic() < 0.5:
                break
            next_check = parse_stamp(watch.get("next_check"))
            if watch.get("enabled", True) and (not next_check or next_check <= now):
                timeout = None if deadline is None else max(0.1, min(12.0, (deadline - time.monotonic()) / 2))
                check_watch(repo, watch, timeout=timeout)
                checked += 1
        deliver_notifications(repo, now, max_attempts=max_delivery_attempts, deadline=deadline)
    finally:
        _cycle_lock.release()
