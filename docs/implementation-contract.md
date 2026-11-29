# Daykeep implementation contract

Portable single-user local web app: Python 3.11+, FastAPI/uvicorn, SQLite; vanilla JS PWA. No paid API required. Default listener 127.0.0.1:8096, data outside code under DAYKEEP_DATA_DIR or ~/.local/share/daykeep. All dates YYYY-MM-DD, UTC timestamps, local calendar date using configured timezone Europe/London default. Amounts integer minor units; currency GBP default.

## API

JSON envelopes: collections `{items:[]}` / `{documents:[]}` / `{watches:[]}` / `{notifications:[]}`. Single object directly. Errors `{detail:"message"}`.

Unauthenticated GET /api/session -> {authenticated, setup_required, csrf_token (when authenticated)}; POST /api/setup and /api/login {password}; POST /api/logout. Login/setup return session response. Cookie HttpOnly SameSite Strict. All authenticated mutations require X-CSRF-Token from session response. Initial setup only on loopback by default; proxy/LAN launch explicitly configurable. Password minimum 10 chars. Limit login attempts.

GET /api/state -> {items,documents,watches,notifications,settings,capabilities}; records contain fields below. Frontend derives summaries, groups totals by currency. GET /api/health -> {status:"ok",version:"0.1.0"}, no sensitive data.

GET/POST /api/items; PATCH/DELETE /api/items/{id}; POST /api/items/{id}/complete advances recurring due date once (monthly uses anchor day), one-off completed. POST accepts fields below. Updates validate all inputs. Deleting linked item never deletes document.

Item: {id,kind:"document|bill|subscription|return|warranty|task",title,merchant:"",amount_minor:null,currency:"GBP",due_date:null,recurrence:"none|weekly|monthly|yearly",status:"active|completed|cancelled",notes:"",document_id:null,confirmed:true,created_at,updated_at,anchor_day}. UI labels kinds clearly. Draft/unconfirmed items never send reminders. Completed history/price changes stored backend as needed.

POST /api/documents {filename,content_base64}; returns document. GET /api/documents/{id}/download protected. DELETE /api/documents/{id} requires no linked items. Document public fields {id,filename,mime,text,extraction_status,extraction_note,suggestions:{title,merchant,amount_minor,currency,due_date,kind},created_at}; excludes internal path. Upload PDF/PNG/JPEG/TXT/EML max 12MiB. Deduplicate by SHA256. No arbitrary upload served inline.

GET/POST /api/watches; PATCH/DELETE /api/watches/{id}; POST /api/watches/{id}/check executes safely and returns watch. Watch {id,title,url,include_terms:"",exclude_terms:"",price_below:null,currency:"GBP",interval_minutes:360,enabled:true,last_checked:null,last_changed:null,last_status:"Not checked",last_excerpt:"",last_price:null,error:null,next_check:null}. Optional numeric price filter only matches unambiguous detected price. First matching observation creates notification; unchanged pages don't repeat. Public HTTP(S) only, no credentials/private networks, validate DNS and each redirect, bounded sizes/timeouts. interval min 15 min. No JS page support claimed. Watch failures visible, retry backoff.

POST /api/import/transactions {csv_text}; returns {imported,duplicates,suggestions:[{merchant,amount_minor,currency,due_date,recurrence,evidence_count,price_change_minor}]}. CSV header date,description,amount,currency optional; ISO or UK day-first date; negative amount expense. Deduplicate without dropping multiple identical rows from same import. Suggestions require >=3 recurring observations and positive expense validation. User explicitly adds a subscription; no automatic item creation.

PATCH /api/settings {timezone,reminder_days:[7,3,1,0],ntfy_url:"",ntfy_token:"",imap_host:"",imap_port:993,imap_user:"",imap_password:"",imap_folder:"INBOX",imap_enabled:false}; GET settings never returns secrets, return *_configured flags. SMTP unnecessary; use local notifications, ntfy optional. POST /api/integrations/email/sync returns {imported,skipped,errors}. IMAP TLS only, optional env-based config, dedup by message UID and UIDVALIDITY. No deletion or Seen mutations. UI clearly states connect own mailbox/forwarding folder manually.

POST /api/notifications/{id}/read; POST /api/notifications/read-all; GET /api/export downloads JSON metadata incl extracted text (no auth secrets); GET /api/backup downloads ZIP including database (sanitized settings/password/session excluded) and originals. POST /api/restore optional not required first version; provide documented CLI safe restore. GET /api/calendar.ics authenticated dated active confirmed records with stable UID, escaped content, download.

Notification {id,title,body,kind,item_id:null,watch_id:null,document_id:null,created_at,read:false,delivered:false}. Source original document accessible via linked record. In-app notifications guaranteed while server running; phone delivery requires configured ntfy. Do not ask browser notification permission automatically.

## Module ownership / integration

Backend agent owns daykeep/app.py, daykeep/db.py, daykeep/__main__.py, tests/test_api.py. `create_app(data_dir=None, start_worker=True)` returns FastAPI app. Schema can store JSON records for compactness. Expose Repository class with connect(), list(kind), get(kind,id), save(kind,record), delete(kind,id), get_settings(include_secrets=False), update_settings(dict), notify(title,body,kind='reminder',item_id=None,watch_id=None,document_id=None,dedupe_key=None) and transactions helpers as needed. Document kind collection is 'documents', item 'items', watch 'watches', notification 'notifications'. notify returns dict or None if deduped. Repository has data_dir Path and uploads_dir Path.

Automation agent owns daykeep/automation.py, daykeep/extraction.py, daykeep/finance.py, daykeep/mail.py, tests/test_automation.py. Export extract_document(path,filename)-> {text,extraction_status,extraction_note,suggestions,mime}; import_transactions(repo,csv_text)-> response; check_watch(repo,watch)->updated watch; run_cycle(repo)->None; sync_email(repo, ingest_callback)-> response, ingest_callback(filename,bytes)->document. Coordinate exceptions with backend as ValueError. Background thread calls run_cycle every 60s, periodic email sync if enabled. Root owns security-aware outbound utility if agent needs. Communicate API changes.

Frontend agent owns daykeep/static/*: index.html, app.js, styles.css, manifest.webmanifest, sw.js, icon.svg. Interface exact API above. SW cache static shell only NEVER /api or sensitive attachments; explicit offline status, no fake persistence. No seeded user data; optional separate clearly labelled in-memory demo allowed but not required. Mobile bottom nav Today/Inbox/Money/Watch; returns accessible Today and Inbox filter, Settings via header. Screens need meaningful empty states, fast add flows, editable records, review extracted document, archive/completed, notifications, settings, upload, CSV suggestions, accessible dialogs, keyboard, narrow mobile at 360px. Do not use external CDN or fonts.

Root owns README, packaging, requirements, Docker, Termux scripts, .github CI, review and QA. No credentials or runtime data in repo.
