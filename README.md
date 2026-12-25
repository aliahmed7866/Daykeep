# Daykeep

Scan receipts, set bill reminders and track return dates and warranties.

Daykeep is a private, single-user app combining a document inbox, bill and subscription reminders, return and warranty tracking, and website opportunity monitoring.

The **Android app** bundles everything it needs on your phone: local storage, document scanning, reminders and background page checks. No Termux or separate server is required. See the [Android guide](docs/android.md) and [1.5.0 Play testing notes](PLAY-TEST-1.5.0.md).

The **desktop/Termux edition** remains available as a local web app. Its setup is below. Android and desktop share the same records and portable backup format; they do not automatically sync.

## What you can do

- **See what matters today:** tap a day in the seven-day agenda to filter reminders or start a new one on that date. Set repeats, snooze alerts or undo an accidental completion.
- **Keep documents together:** upload PDF, image, text or exported email files. Extract text locally, review suggested dates and amounts, and create linked records. The same receipt can support a return, warranty and payment.
- **Track bills and subscriptions:** add recurring payments, mark a payment complete to advance its due date, and import statement CSVs to identify possible subscriptions and price changes. Nothing connects to your bank or cancels a subscription automatically.
- **Watch opportunities:** monitor public web pages with required/excluded terms and an optional price threshold. Pause checks, inspect the last result and see failures rather than an inaccurate success status.
- **Remember deadlines:** confirmed dates create in-app reminders. The Android app schedules phone notifications locally. The desktop edition can use optional ntfy delivery while its server is running.
- **Bring your email:** optionally connect a dedicated IMAP mailbox or folder using your provider's supported credentials, then forward documents there. Daykeep doesn't create an email address or alter your mailbox forwarding rules.
- **Take your data with you:** export metadata, download a calendar and make an archive containing original documents. Authentication and integration secrets are excluded from the portable backup.

## Start on Linux, macOS or Termux

You need Python 3.11 or newer. Extract the release ZIP and open its `daykeep` folder, or clone this repository.

```bash
bash scripts/install.sh
bash scripts/start.sh
```

Open **http://127.0.0.1:8096** and create your local password. No online account or paid API key is required. The first dependency installation needs internet access. On Termux the installer also installs the native build tools needed by Python dependencies; this can take a while on a phone.

To run continuously in Termux:

```bash
bash scripts/install-termux-service.sh
```

Then use `sv status daykeep`, `sv down daykeep`, and `sv up daykeep`. Android may still stop background work under battery restrictions. Allow Termux to run in the background; an always-on PC is preferable for time-critical checks. See [the setup guide](docs/setup.md).

## Start on Windows

Install Python 3.11+ from its official source. Extract the app, run `scripts\install-windows.cmd`, then `scripts\start-windows.cmd`. Open **http://127.0.0.1:8096**. Keep the running window open for reminders and checks.

## Docker

```bash
docker compose up -d --build
```

The supplied Compose configuration only publishes the port on localhost. Set up the password there before configuring remote access. Your data persists in the `daykeep-data` volume.

## What is free, and what needs setup

The app uses Python, SQLite, FastAPI and local extraction. It does not require a paid AI service, bank API, Paperless-ngx server or changedetection.io instance. These four workflows are implemented together in a lightweight app. Hosting, storage and power are your own; an optional notification provider may have its own limits or charges.

Image OCR needs **Tesseract** installed locally. For PDFs without extractable text, Daykeep can OCR the first **three pages** when both **Poppler** and Tesseract are installed. Check the complete original for dates on later pages. Without the optional tools, Daykeep still stores your originals and lets you enter confirmed details manually. See Settings for detected capabilities. Extraction is a suggestion, not confirmation of a contractual deadline.

Website checking supports text returned by public HTTP(S) pages. Login-only pages, CAPTCHAs and sites whose content only appears after JavaScript are not reliably supported. Daykeep does not bypass those restrictions. A price rule requires an unambiguous supported price; otherwise the result explains why no match could be established.

## Privacy and operation

- Data stays in `~/.local/share/daykeep` unless `DAYKEEP_DATA_DIR` is set. It is separate from the app source and updates.
- Local passwords are hashed. Sessions use HttpOnly, SameSite cookies and mutations require a CSRF token.
- Documents and saved integration credentials are not encrypted at rest by Daykeep. Use your device's disk encryption and protect its account.
- No advertising or Daykeep analytics. Android OCR processes documents on-device; Google ML Kit may send SDK performance/utilization metrics, without sending document images or recognized text. The desktop edition does not include ML Kit. Watches contact your chosen websites; IMAP and ntfy are only used when configured.
- Reminder dates use the timezone chosen in Settings, defaulting to Europe/London. The server must be running for scheduled work.
- Run one server process for a data directory. Backups and scheduled job state survive normal restarts.

## Development

```bash
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
node --check daykeep/static/app.js
node --check daykeep/static/sw.js
```

Read [architecture](docs/architecture.md), [setup](docs/setup.md), and [CSV format](docs/statement-import.md). Source is under the MIT license; dependencies retain their respective licenses. Android includes the bundled ML Kit model; see [third-party notices](docs/third-party-notices.md).
