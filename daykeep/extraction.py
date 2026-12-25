"""Local document text extraction and deliberately conservative review suggestions.

No document is sent to an external service. Suggestions are candidates, never a
reason to create a confirmed deadline automatically.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from email import policy
from email.parser import BytesParser
from html.parser import HTMLParser
from pathlib import Path
import re
import os
import shutil
import subprocess
import sys
import tempfile
import time

MAX_FILE_BYTES = 12 * 1024 * 1024
MAX_TEXT_CHARS = 200_000
_MIMES = {'.txt': 'text/plain', '.eml': 'message/rfc822', '.pdf': 'application/pdf',
          '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg'}


class _PlainHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style', 'head'):
            self.hidden += 1
        elif tag in ('br', 'p', 'div', 'li', 'tr') and not self.hidden:
            self.parts.append('\n')

    def handle_endtag(self, tag):
        if tag in ('script', 'style', 'head') and self.hidden:
            self.hidden -= 1
        elif tag in ('p', 'div', 'li', 'tr') and not self.hidden:
            self.parts.append('\n')

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def _html_text(text):
    parser = _PlainHTML()
    parser.feed(text[:MAX_TEXT_CHARS * 4])
    return ''.join(parser.parts)[:MAX_TEXT_CHARS]


def _email_text(data):
    msg = BytesParser(policy=policy.default).parsebytes(data)
    prefix = [f"Subject: {msg.get('Subject', '')}", f"From: {msg.get('From', '')}"]
    part = msg.get_body(preferencelist=('plain', 'html'))
    if part is None:
        body = ''
    else:
        try:
            body = part.get_content()
        except (LookupError, UnicodeError):
            body = (part.get_payload(decode=True) or b'').decode('utf-8', errors='replace')
        if not isinstance(body, str):
            body = ''
        if part.get_content_type() == 'text/html':
            body = _html_text(body)
    return '\n'.join(prefix) + '\n\n' + body


def _run_text(command, timeout=25):
    """Bound processing time and avoid buffering unbounded command output in RAM."""
    with tempfile.TemporaryFile() as output:
        result = subprocess.run(command, stdout=output, stderr=subprocess.DEVNULL,
                                timeout=timeout, check=False, shell=False)
        if result.returncode:
            raise ValueError('The local text extractor could not read this file.')
        output.seek(0)
        return output.read(MAX_TEXT_CHARS * 4).decode('utf-8', errors='replace')[:MAX_TEXT_CHARS]


def _android():
    return os.environ.get('DAYKEEP_ANDROID') == '1'


def _native_ocr_text(path):
    """Bundled Android ML Kit; Java enforces private storage and bounded pages."""
    try:
        from java import jclass
        result = jclass('uk.daykeep.app.NativeOcr').extract(str(path))
        return str(result or '')[:MAX_TEXT_CHARS]
    except Exception as exc:
        # Never fall through to subprocesses: Android application sandboxes do
        # not provide external Python, Poppler or Tesseract executables.
        raise ValueError('On-device recognition could not read this document.') from exc


def _pdf_text_android(path):
    from pypdf import PdfReader, filters
    # Current pypdf exposes decompression guards. Lower supported guards for a
    # phone process; oversized content falls back to manual review/native OCR.
    for name in ('ZLIB_MAX_OUTPUT_LENGTH', 'LZW_MAX_OUTPUT_LENGTH',
                 'RUN_LENGTH_MAX_OUTPUT_LENGTH', 'MAX_ARRAY_BASED_STREAM_OUTPUT_LENGTH'):
        if hasattr(filters, name):
            setattr(filters, name, min(getattr(filters, name), 5 * 1024 * 1024))
    text = []
    size = 0
    started = time.monotonic()
    reader = PdfReader(str(path))
    for page in reader.pages[:50]:
        if time.monotonic() - started > 20:
            break
        contents = page.get_contents()
        # Avoid expanding unusually large page streams for in-process text
        # extraction. The native three-page OCR path remains available.
        if contents is not None and len(contents.get_data()) > 5 * 1024 * 1024:
            continue
        part = (page.extract_text() or '')[:MAX_TEXT_CHARS - size]
        text.append(part)
        size += len(part)
        if size >= MAX_TEXT_CHARS:
            break
    return '\n'.join(text)[:MAX_TEXT_CHARS]


def _pdf_text(path):
    if _android():
        return _pdf_text_android(path)
    # A subprocess also isolates malformed/expensive PDFs from the web process.
    script = (
        "from pypdf import PdfReader; import sys; "
        "r=PdfReader(sys.argv[1]); "
        "parts=[]; size=0; "
        "\nfor p in r.pages[:50]:\n"
        " t=(p.extract_text() or '')[:200000]; parts.append(t); size+=len(t)\n"
        " if size>=200000: break\n"
        "print('\\n'.join(parts)[:200000])"
    )
    return _run_text([sys.executable, '-c', script, str(path)])


def _scanned_pdf_text(path, timeout=35):
    """OCR at most three scaled PDF pages, within one shared time budget."""
    renderer, tesseract = shutil.which('pdftoppm'), shutil.which('tesseract')
    limit_note = ('Only up to the first 3 scanned pages are processed. '
                  'Verify all suggested dates and amounts against the complete original, including later pages.')
    if not renderer or not tesseract:
        return '', ('Scanned-PDF OCR needs Poppler (pdftoppm) and Tesseract. '
                    'The original is saved; enter details manually. ' + limit_note)
    deadline = time.monotonic() + timeout

    def remaining(maximum):
        value = deadline - time.monotonic()
        if value <= 0:
            raise subprocess.TimeoutExpired('scanned PDF OCR', timeout)
        return min(maximum, value)

    try:
        with tempfile.TemporaryDirectory(prefix='daykeep-ocr-') as directory:
            prefix = Path(directory) / 'page'
            # Cap both the page count and the longest image edge, independently
            # of page size/DPI declarations in the input PDF.
            result = subprocess.run(
                [renderer, '-f', '1', '-l', '3', '-scale-to', '1800', '-png', str(path), str(prefix)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=remaining(15), check=False, shell=False,
            )
            if result.returncode:
                raise ValueError('Unable to render scanned PDF.')
            pages = sorted(Path(directory).glob('page-*.png'))[:3]
            if not pages:
                raise ValueError('No scanned PDF pages were rendered.')
            parts = []
            for page in pages:
                parts.append(_run_text([tesseract, str(page), 'stdout', '--psm', '3'], timeout=remaining(10)))
            text = '\n'.join(parts)[:MAX_TEXT_CHARS].strip()
            if not text:
                return '', 'Scanned-PDF OCR found no readable text. The original is saved; enter details manually. ' + limit_note
            return text, limit_note
    except subprocess.TimeoutExpired:
        return '', 'Scanned-PDF OCR timed out. The original is saved; enter details manually. ' + limit_note
    except (OSError, ValueError):
        return '', 'Scanned-PDF OCR could not read this file. The original is saved; enter details manually. ' + limit_note


_DATE_PATTERN = re.compile(
    r'\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}[/.]\d{1,2}[/.]\d{4}|'
    r'\d{1,2}(?:st|nd|rd|th)?\s+(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|'
    r'May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+\d{4})\b',
    re.I,
)
_DEADLINE = re.compile(r'\b(?:payment\s+due|due(?:\s+(?:date|on|by))?|renew(?:s|al)?(?:\s+(?:date|on|by))?|'
                       r'expir(?:es|y|ation)(?:\s+(?:date|on))?|return\s+(?:by|before)|warranty ends|deadline)\b', re.I)


def _parse_date(value):
    value = re.sub(r'(\d)(st|nd|rd|th)\b', r'\1', value, flags=re.I)
    for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d.%m.%Y', '%d %B %Y', '%d %b %Y'):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            pass
    return None


def _receipt_total(value):
    """Accept clear cents and grouped amounts, never silently remove a decimal comma."""
    if re.fullmatch(r'[0-9]+(?:[.,][0-9]{1,2})?', value):
        normalized = value.replace(',', '.')
    elif re.fullmatch(r'[0-9]{1,3}(?:,[0-9]{3})+\.[0-9]{1,2}', value):
        normalized = value.replace(',', '')
    elif re.fullmatch(r'[0-9]{1,3}(?:\.[0-9]{3})+,[0-9]{1,2}', value):
        normalized = value.replace('.', '').replace(',', '.')
    else:
        return None
    if len(normalized) > 14:
        return None
    amount = Decimal(normalized)
    return int(amount * 100) if amount <= Decimal('100000000') else None


def suggest_fields(text, filename):
    """Only one unambiguous deadline/total is suggested; review remains required."""
    compact = text[:MAX_TEXT_CHARS]
    lower = compact.lower()
    if re.search(r'\breturn\s+(by|before)\b', lower):
        kind = 'return'
    elif 'warranty' in lower:
        kind = 'warranty'
    elif re.search(r'\bsubscription|\brenewal|\brenews\b', lower):
        kind = 'subscription'
    elif re.search(r'\binvoice\b|\bpayment due\b|\bbill\b', lower):
        kind = 'bill'
    else:
        kind = 'document'
    dates = set()
    for match in _DEADLINE.finditer(compact):
        # Keep the association tight: the first date within the next 55 chars.
        nearby = compact[match.end():match.end() + 55]
        found = _DATE_PATTERN.search(nearby)
        if found and re.fullmatch(r'[\s:–—-]*(?:(?:is|on|by|before)\s+)?', nearby[:found.start()], re.I):
            date_value = _parse_date(found.group())
            if date_value:
                dates.add(date_value)
    totals = set()
    for match in re.finditer(r'\b(?:grand total|amount due|total due|total|amount payable|balance due)\b\s*:?\s*'
                             r'(GBP|EUR|USD|CAD|AUD|AED|PKR|£|€|\$)\s*([0-9]+(?:[.,][0-9]+)*)(?![0-9A-Za-z]|[.,][0-9]|\s+[0-9]{3}\b)', compact, re.I):
        marker, value = match.groups()
        currency = {'£': 'GBP', '€': 'EUR', '$': 'USD'}.get(marker, marker.upper())
        totals.add((currency, _receipt_total(value)))
    currency, amount = next(iter(totals)) if len(totals) == 1 else ('GBP', None)
    title = Path(filename).stem.replace('_', ' ').replace('-', ' ').strip()[:160] or 'Uploaded document'
    subject = re.search(r'^Subject:\s*(.+)$', compact, re.M)
    if subject:
        title = subject.group(1).strip()[:160] or title
    merchant = ''
    merchant_match = re.search(r'^(?:merchant|retailer|supplier|company):\s*(.+)$', compact, re.I | re.M)
    if merchant_match:
        merchant = merchant_match.group(1).strip()[:160]
    return {'title': title, 'merchant': merchant, 'amount_minor': amount, 'currency': currency,
            'due_date': next(iter(dates)) if len(dates) == 1 else None, 'kind': kind}


def extract_document(path, filename):
    path = Path(path)
    suffix = Path(filename).suffix.lower()
    if suffix not in _MIMES:
        raise ValueError('Upload a PDF, PNG, JPEG, TXT or EML file.')
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError('Documents must be no larger than 12 MiB.')
    status, note, text = 'ready', 'Check suggested details against the original before saving a reminder.', ''
    try:
        if suffix == '.txt':
            text = path.read_bytes().decode('utf-8-sig', errors='replace')[:MAX_TEXT_CHARS]
        elif suffix == '.eml':
            text = _email_text(path.read_bytes())[:MAX_TEXT_CHARS]
        elif suffix == '.pdf':
            if not path.read_bytes()[:8].startswith(b'%PDF-'):
                raise ValueError('This file is not a readable PDF.')
            text = _pdf_text(path)
            if text.strip():
                note += ' PDF text extraction reads up to 50 pages; verify any later pages manually.'
            else:
                if _android():
                    note = ('On-device OCR processes only up to the first 3 scanned pages. '
                            'Verify all suggested dates and amounts against the complete original, including later pages.')
                    text = _native_ocr_text(path)
                    if not text.strip():
                        note = 'No readable text was found. The original is saved; enter details manually. ' + note
                else:
                    # Desktop subprocess extraction has its own bounded OCR fallback.
                    text, note = _scanned_pdf_text(path)
                if not text.strip():
                    status = 'manual'
        elif _android():
            text = _native_ocr_text(path)
            note = 'Recognised on your device. Check dates and amounts against the original before saving.'
        else:
            tesseract = shutil.which('tesseract')
            if not tesseract:
                status, note = 'unavailable', 'Image OCR is not installed. The original is saved; enter details manually or install Tesseract.'
            else:
                # Reject decompression bombs and invalid formats before OCR when Pillow exists.
                try:
                    from PIL import Image
                    try:
                        with Image.open(path) as image:
                            if image.width * image.height > 30_000_000:
                                raise ValueError('Image is too large for local OCR; upload an image below 30 megapixels.')
                            image.verify()
                    except Image.DecompressionBombError as exc:
                        raise ValueError('Image dimensions are too large for local OCR.') from exc
                except ImportError:
                    pass
                text = _run_text([tesseract, str(path), 'stdout', '--psm', '3'])
        text = text.replace('\x00', '').strip()[:MAX_TEXT_CHARS]
        if status == 'ready' and not text:
            status, note = 'manual', 'No readable text was found. The original is saved; enter details manually.'
    except (subprocess.TimeoutExpired, OSError, ValueError, SyntaxError, RecursionError) as exc:
        status = 'manual'
        note = ('Text extraction timed out. The original is saved; enter details manually.'
                if isinstance(exc, subprocess.TimeoutExpired) else
                'Text extraction could not read this file. The original is saved; enter details manually.')
    return {'text': text, 'extraction_status': status, 'extraction_note': note,
            'suggestions': suggest_fields(text, filename), 'mime': _MIMES[suffix]}
