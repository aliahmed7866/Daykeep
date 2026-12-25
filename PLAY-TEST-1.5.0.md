# Daykeep 1.5.0 for Google Play testing

The package stays `uk.daykeep.app`, with version code `10500`, minimum API 26 and target API 36. The two 64-bit ABIs are `arm64-v8a` and `x86_64`. This is a free Android build with no ads, backend setup or account requirement.

## Upload

Use [Internal testing](https://support.google.com/googleplay/android-developer/answer/9845334) in the existing Google Play Console entry for this package. Check that the package, available version code and upload certificate match before submitting. Use the signed `.aab` from the release build. Keep the upload key and its passwords out of source control and Actions. The APK in the development workflow is only for development.

Set the release name to `Daykeep 1.5.0`. Paste the following lines inside your locale tags.

- Tap a day to see what’s due or add a reminder for that date.
- Set weekly, monthly or yearly repeats from the quick reminder screen.
- Undo a payment or completed reminder if you tapped by mistake.
- Review receipt details at a glance, with better handling of decimal commas and unclear totals.
- Find bills and receipts by shop or amount, and get a warning before losing unsaved edits.

Choose testers, review the release, roll it out on the internal track and share the opt-in link privately. [Release setup](https://support.google.com/googleplay/android-developer/answer/9859348) explains the distinction between the release name and public app name.

## Suggested English (UK) listing

**Daykeep: Bills & Receipts**

Scan receipts, set bill reminders and track subscriptions and return dates.

Remember the last day to return a jacket, the date your broadband bill is due or when a free trial renews. Daykeep keeps each reminder with the receipt or document you’ll need when the day comes.

Plan your week
See what’s overdue, what’s due today and what’s coming up. Tap a day to see its reminders or add a new one for that date. Set a weekly, monthly or yearly repeat, or snooze an alert when you’re busy.

Turn a receipt into a reminder
Scan a receipt or share a photo or PDF from another app. Daykeep reads the text on your phone and suggests details such as the shop, amount and date. Check the suggestions against the original, then add a return deadline or warranty expiry. You can link both to the same receipt.

See upcoming bills and subscriptions
Check the next 30 days of payments, with totals shown separately for each currency. Mark a bill paid to move its next due date forward. Tapped by mistake? Undo the last payment or completion. Daykeep never connects to your bank or moves money.

Find the original
Search by shop, amount or words on a receipt. Open the original from its reminder when you’re at the returns desk or need proof of purchase.

Keep control of your records
The agenda, receipt scanner and reminders work offline. No Daykeep account, ads or subscription required. Export a backup with your original files before changing phones. Optional website checks and email imports use the internet.

The scanner recognises Latin-script text. Google ML Kit processes images on your phone and collects technical diagnostics and usage data. Android notification and battery settings can delay alerts. Check important dates against your documents.

Support is available at totastudiosupport@gmail.com.

## Acceptance checks

The [Android guide](docs/android.md) explains local build and test commands. The emulator workflow uses synthetic data. It checks the release UI with a disposable test key, runs the integration suite with the Android test runner and captures screenshots for review. It never needs access to the real upload key.

Before wider distribution, test a Play install and upgrade on a real device. Check a cold start, a camera scan, receipt sharing, a repeating bill and undo, notification delivery after a reboot, and a backup restore on a spare installation. A direct-install APK can have a different signing certificate from a Play-delivered app. Back up before switching install sources.

Before a public release, host the privacy policy at a public URL and verify disclosures against [ML Kit’s Android guidance](https://developers.google.com/ml-kit/android-data-disclosure). Recognition runs on the phone, but the SDK collects technical metrics. Keep private app screens excluded from web search.
