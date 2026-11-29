# Setup and daily use

## Local operation

Start Daykeep and visit http://127.0.0.1:8096 on the same machine. Set a password of at least ten characters. Save it in your own password manager. New installs contain no invented bills or documents.

On Android, use Chrome's **Add to home screen** menu after opening the local app. Availability and wording depend on the browser. The shortcut does not start the Python service; start Termux first or enable the included service. Web installation from another machine generally needs a trusted HTTPS origin.

## First ten minutes

1. Upload a receipt or bill in Inbox. Open it and review the suggested title, amount and deadline against the original. Confirm only the details you know are correct.
2. Create a bill or subscription in Money with its next due date and frequency. Mark a bill paid only when you actually paid it; Daykeep records/advances the schedule but never moves money.
3. Add a return deadline and, if applicable, a separate warranty record linked to the same document. Get dates from the seller's policy rather than assuming a standard return period.
4. Add one public page in Watch. Start with a specific product or job page and a six-hour interval. Use **Check now** and read the resulting status before relying on it.
5. Review Settings and download your first backup.

## OCR

Tesseract is optional. On Termux, install it with `pkg install tesseract poppler`; on Debian/Ubuntu, `sudo apt install tesseract-ocr poppler-utils`. On other systems use the projects' official packages and ensure their commands are on PATH. The Docker image includes these tools. PDFs without extractable text use both tools to OCR at most the first three pages; always check later pages in the original. Unreadable files remain available for manual review.

## Phone notifications

Install an ntfy client on your phone. Use your own server or a suitable ntfy provider. In Daykeep Settings supply a complete topic URL; supply an access token if the topic requires one. The configured provider receives reminder text, which may include document titles and amounts. Prefer an authenticated private topic for personal information. In-app notifications work without this integration.

Notifications link back to their records inside Daykeep. The original document remains in your local app; it is not automatically uploaded to the notification provider. To view it while away from home you must have a secure route back to your server.

## Email ingestion

Create a dedicated mailbox folder for Daykeep or forward selected messages to a mailbox you control. Configure its IMAP host, TLS port, username, folder and supported password/app password in Settings, then enable syncing. Your provider may require IMAP to be enabled or an app password; OAuth-only providers are not handled by this initial integration.

Importing reads messages; it does not delete messages or mark them read. Use the manual sync button to verify setup. Uploaded `.eml` files provide an alternative without connecting a mailbox. Sync preserves the original message and imports supported attachments as documents. Nested or unsupported attachments remain in the original message for manual review.

## Remote access

Default scripts bind to localhost. If you deliberately expose Daykeep to another device, complete initial setup locally first, use trusted HTTPS or a private VPN, and retain authentication. Do not forward the raw HTTP port to the public internet. A reverse proxy needs explicit trusted proxy configuration; do not enable development preview settings in a real deployment.

`DAYKEEP_DATA_DIR` chooses storage. `DAYKEEP_HOST` and `DAYKEEP_PORT` are accepted by `scripts/start.sh`. The command-line options are `--host`, `--port`, and `--data-dir`. When using a hostname other than localhost, set `DAYKEEP_ALLOWED_HOSTS` to a comma-separated list of your exact trusted hostnames. Never use `*` in production. Container users should keep the persistent volume backed up.

## Backups and updates

Download a portable backup in Settings before changing hosts. It includes your records and original files, but excludes login/session/integration secrets. The export may contain sensitive document text; store it privately. The restoration utility validates an archive into a **new, empty data directory** and never overwrites your active installation:

```bash
python scripts/restore-backup.py /path/to/daykeep-backup.zip /path/to/new-daykeep-data
DAYKEEP_DATA_DIR=/path/to/new-daykeep-data bash scripts/start.sh
```

Create a fresh local password after restoration and reconnect optional integrations. Keep the previous data directory until you have checked your records and opened sample originals.

When updating the source, stop Daykeep, install the new requirements and restart. Do not delete your data directory. The Termux service's path points at your app checkout; keep that folder in place or rerun the service installer after moving it.
