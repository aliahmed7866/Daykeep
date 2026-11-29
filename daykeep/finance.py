"""Bank CSV ingestion and transparent recurring-payment suggestions."""
from __future__ import annotations

import calendar
from collections import Counter, defaultdict
import csv
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json
import re


def advance_due_date(due_date, recurrence, anchor_day=None, anchor_month=None):
    current = date.fromisoformat(due_date)
    if recurrence == 'none':
        return due_date
    if recurrence == 'weekly':
        return (current + timedelta(days=7)).isoformat()
    if recurrence == 'monthly':
        year = current.year + (current.month == 12)
        month = current.month % 12 + 1
    elif recurrence == 'yearly':
        year, month = current.year + 1, anchor_month or current.month
    else:
        raise ValueError('Choose none, weekly, monthly or yearly recurrence.')
    anchor = int(anchor_day or current.day)
    if anchor < 1 or anchor > 31:
        raise ValueError('Anchor day must be between 1 and 31.')
    return date(year, month, min(anchor, calendar.monthrange(year, month)[1])).isoformat()


def payment_schedule(items, start, days=30):
    """Project occurrences on [start, start + days), including overdue series."""
    end = start + timedelta(days=days)
    payments = []
    for item in items:
        if (item.get('kind') not in {'bill', 'subscription'} or item.get('status') != 'active'
                or not item.get('confirmed') or not item.get('due_date')):
            continue
        due = date.fromisoformat(item['due_date'])
        recurrence = item.get('recurrence', 'none')
        anchor = item.get('anchor_day') or due.day
        month = item.get('anchor_month') or due.month
        if due < start:
            if recurrence == 'none':
                continue
            if recurrence == 'weekly':
                due += timedelta(weeks=((start - due).days + 6) // 7)
            else:
                first_month = month if recurrence == 'yearly' else start.month
                due = date(start.year, first_month, min(anchor, calendar.monthrange(start.year, first_month)[1]))
                if due < start:
                    due = date.fromisoformat(advance_due_date(due.isoformat(), recurrence, anchor, month))
        while due < end:
            payments.append({'item_id': item['id'], 'date': due.isoformat()})
            if recurrence == 'none':
                break
            due = date.fromisoformat(advance_due_date(due.isoformat(), recurrence, anchor, month))
    return sorted(payments, key=lambda entry: (entry['date'], entry['item_id']))


def _parse_date(value, row_number):
    for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y'):
        try:
            return datetime.strptime(value.strip(), fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError(f'Row {row_number}: use YYYY-MM-DD or DD/MM/YYYY dates.')


def _money(value, row_number):
    raw = value.strip()
    # Decimal punctuation is fixed and explicit; do not guess ambiguous locales.
    if re.fullmatch(r'-?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d{1,2})?', raw) is None:
        raise ValueError(f'Row {row_number}: amount must be a number, for example -12.99; negative values are expenses.')
    try:
        number = Decimal(raw.replace(',', ''))
    except InvalidOperation as exc:
        raise ValueError(f'Row {row_number}: invalid amount.') from exc
    if not number.is_finite() or abs(number) > Decimal('100000000'):
        raise ValueError(f'Row {row_number}: amount is out of range.')
    return int(number * 100)


def _merchant_key(value):
    # Preserve account/card/reference numbers: aggressive stripping merges unrelated purchases.
    return ' '.join(value.casefold().split())


def _recurrence(dates):
    intervals = [(right - left).days for left, right in zip(dates, dates[1:])]
    if not intervals or any(gap <= 0 for gap in intervals):
        return None
    # Require every observation to agree; a shopping habit should not be labelled a subscription.
    if all(6 <= gap <= 8 for gap in intervals):
        return 'weekly'
    if all(26 <= gap <= 33 for gap in intervals):
        return 'monthly'
    if all(360 <= gap <= 370 for gap in intervals):
        return 'yearly'
    return None


def recurring_suggestions(transactions):
    grouped = defaultdict(list)
    for row in transactions:
        if row.get('amount_minor', 0) < 0:
            grouped[(_merchant_key(row['description']), row.get('currency', 'GBP'))].append(row)
    suggestions = []
    for (_, currency), rows in grouped.items():
        rows.sort(key=lambda row: (row['date'], row['id']))
        if len(rows) < 3:
            continue
        # Several payments to a merchant on one day suggest shopping, not one scheduled charge.
        if len({r['date'] for r in rows}) != len(rows):
            continue
        dates = [date.fromisoformat(row['date']) for row in rows]
        recurrence = _recurrence(dates)
        if not recurrence:
            continue
        amounts = [-row['amount_minor'] for row in rows]
        if min(amounts) <= 0 or max(amounts) > min(amounts) * 2:
            continue
        # A price change remains a valid pattern after a second payment at the
        # new rate. Require each established rate to have at least two payments;
        # only the newest rate may be represented by one observation. Repeated
        # reversals look more like variable spending than a fixed subscription.
        regimes = []
        for amount in amounts:
            if regimes and regimes[-1][0] == amount:
                regimes[-1][1] += 1
            else:
                regimes.append([amount, 1])
        if any(count < 2 for _, count in regimes[:-1]):
            continue
        changes = [right[0] - left[0] for left, right in zip(regimes, regimes[1:])]
        if changes and not (all(change > 0 for change in changes) or all(change < 0 for change in changes)):
            continue
        # Report the latest rate change, not the last two individual payments,
        # so the increase stays visible while that new rate remains in effect.
        price_change = changes[-1] if changes else 0
        latest = rows[-1]
        anchor_day = max(day.day for day in dates)
        suggestions.append({'merchant': latest['description'], 'amount_minor': amounts[-1],
                            'currency': currency,
                            'due_date': advance_due_date(latest['date'], recurrence, anchor_day),
                            'recurrence': recurrence, 'evidence_count': len(rows),
                            'price_change_minor': price_change,
                            'anchor_day': anchor_day})
    return sorted(suggestions, key=lambda row: (row['due_date'], row['merchant'].casefold()))


def import_transactions(repo, csv_text):
    if not isinstance(csv_text, str) or not csv_text.strip():
        raise ValueError('Choose a non-empty CSV file.')
    if len(csv_text.encode('utf-8')) > 5 * 1024 * 1024:
        raise ValueError('Transaction CSV must be no larger than 5 MiB.')
    try:
        reader = csv.DictReader(io.StringIO(csv_text.lstrip('\ufeff')), strict=True)
        if not reader.fieldnames:
            raise ValueError('CSV needs a header row: date,description,amount,currency.')
        headers = [field.strip().casefold() for field in reader.fieldnames]
        if len(set(headers)) != len(headers):
            raise ValueError('CSV contains duplicate column headers.')
        if not {'date', 'description', 'amount'}.issubset(headers):
            raise ValueError('CSV needs date, description and amount columns; currency is optional.')
        reader.fieldnames = headers
        parsed = []
        occurrences = Counter()
        timestamp = datetime.now(timezone.utc).isoformat()
        for row_number, row in enumerate(reader, 2):
            if row_number > 10001:
                raise ValueError('Import at most 10,000 transactions at a time.')
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f'Row {row_number}: column count does not match the header.')
            description = row['description'].strip()
            if not description or len(description) > 500:
                raise ValueError(f'Row {row_number}: description must be between 1 and 500 characters.')
            currency = (row.get('currency') or 'GBP').strip().upper()
            if not re.fullmatch('[A-Z]{3}', currency):
                raise ValueError(f'Row {row_number}: currency must be a three-letter code, such as GBP.')
            record = {'date': _parse_date(row['date'], row_number), 'description': description,
                      'amount_minor': _money(row['amount'], row_number), 'currency': currency}
            fingerprint = json.dumps([record['date'], _merchant_key(description), record['amount_minor'], currency],
                                     separators=(',', ':'), ensure_ascii=True)
            ordinal = occurrences[fingerprint]
            occurrences[fingerprint] += 1
            record['id'] = hashlib.sha256(f'{fingerprint}:{ordinal}'.encode()).hexdigest()
            record['created_at'] = timestamp
            parsed.append(record)
    except csv.Error as exc:
        raise ValueError('CSV could not be read. Use comma-separated columns with quoted descriptions where needed.') from exc
    # Parse and validate the entire file before writing, so a malformed final row writes nothing.
    existing = {row['id'] for row in repo.list('transactions')}
    new_records = []
    duplicates = 0
    for row in parsed:
        if row['id'] in existing:
            duplicates += 1
        else:
            new_records.append(row)
            existing.add(row['id'])
    repo.save_many('transactions', new_records)
    return {'imported': len(new_records), 'duplicates': duplicates,
            'suggestions': recurring_suggestions(repo.list('transactions'))}
