# Architecture

Daykeep serves a single responsive interface from a Python process. A SQLite repository stores records, documents, watch state and notification history. Original files live in a restricted uploads directory outside the source checkout. A background loop handles eligible watch checks, reminders, optional mailbox ingestion and queued notification delivery.

## Boundaries

- The browser handles navigation, forms and presentation. It never receives integration passwords in settings responses.
- The API validates records and owns authentication, CSRF, uploads, file downloads, exports and backups.
- Local extraction produces **suggestions**. Confirmed records, not raw OCR guesses, drive reminders.
- Opportunity checks fetch public web content through a bounded network client. Private/reserved addresses, embedded credentials and unsafe redirects are rejected. Text is displayed as text, never injected as trusted HTML.
- Notification history and deduplication live in SQLite. Missed deadlines are surfaced after restart; checks do not run while the host is off.
- The service worker only caches the app shell. It must not cache authenticated API responses, receipt files, exports or backups.

## Why a small integrated app

Paperless-ngx, changedetection.io and Actual Budget inspired the workflows, but running all three plus an integration stack would be heavy on a phone. This release implements the requested subset directly with a shared data model. It is not a fork, a full replacement for those mature projects, or an integration that requires them installed.

No generative model is required. Optional OCR is local. Scheduled jobs are deterministic and failures are visible. There are no automated purchases, bank transfers, subscription cancellations or outgoing customer emails.

## Initial release limits

Single owner; no household account sharing, native Android background service, live banking, OAuth email login, browser-rendered scraping or automatic legal interpretation of return/warranty policies. Advanced extraction needs installed OCR tools. Phone delivery needs an explicitly configured notification channel. The browser home-screen shortcut relies on the Python service remaining alive.

## Verification

The test suite covers the application boundary and automation logic using temporary databases and mocked external systems. Live provider authentication and device-specific Android background behaviour require testing with the owner's selected account/device. GitHub CI runs the suite across supported Python versions when the repository is available.
