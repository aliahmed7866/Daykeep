# Daykeep for Android

Daykeep 1.3.0 is a self-contained Android app. It bundles its Python engine, SQLite database, interface and Latin-script OCR model. No Termux, separate server, paid AI API or bank connection is needed. The application ID is `uk.daykeep.app`; the personal release APK supports Android 8.0+ on arm64 phones. Source builds also support x86_64 for testing.

## Install and start

1. Download the signed release APK to your phone and open it. If Android asks, allow installation from the app you used to download it.
2. For an existing installation, tap **Update** to keep your records. A fresh installation starts with an empty agenda.
3. Add a receipt, bill or watch. Daykeep offers phone alerts after you save your first confirmed deadline or active watch. You can also enable them from Today or Settings.
4. Use Settings → Save backup regularly, especially before uninstalling or changing phones.

OCR input and recognized text stay on the phone. Google ML Kit may send SDK performance and utilization metrics; see [its privacy information](https://developers.google.com/ml-kit/terms).

Daykeep uses your phone's screen lock and Android app isolation; it does not ask you to create another password. Anyone using your unlocked phone can open it. Uninstalling or clearing app storage removes its records, so keep your own backup.

## Everyday use

- From **Today**, tap **Add reminder**, type a title, choose **Today**, **Tomorrow**, **In a week**, or a calendar date, and save. **More details** carries your entries into the full editor.
- **Scan receipt** opens your phone’s camera. **Choose files** accepts one or several documents from the Android picker. You can also share several receipts from another app. Import results show which files were added, were already saved, or need attention. Tap **Review**, then **File & review next** to work through them. If a receipt needs a deadline, choose **Create a reminder** and **Save & review next**. **Open original** opens the selected file in an installed viewer.
- Tap **Snooze 1 hour** on a deadline notification, or open the reminder and choose **In 1 hour** or **Tomorrow at 09:00**. Tomorrow uses your Daykeep time zone. Your due date and payment schedule stay the same. Android may delay background alerts during power saving.
- Tap the magnifying glass on any main screen to search names, companies, recognised receipt text and watch details. A reminder opens with its due date, linked receipt and completion action.
- Share a single public web link to Daykeep to start a watch with its URL filled in. Review the rules and tap **Save watch**, or choose **Save as text instead**.
- On launchers that support app shortcuts, press and hold Daykeep’s icon to add a reminder, scan a receipt or search.


- **Today** shows overdue and upcoming dates. **Needs review** in the inbox groups unfiled documents and unconfirmed reminders. Choose **File without a reminder** to clear paperwork that has no deadline. You can move it back to review later.
- **30-day schedule** lists each expected payment from today through the following 29 days, grouped by date. Weekly repeats count separately. Totals are shown per currency and omit amounts you have left blank. Recording a payment advances one instalment.
- Use **Inbox** to choose PDFs, photos, text files or exported `.eml` emails. You can also share supported files or text from another Android app to Daykeep.
- Text PDFs are read locally (up to 50 pages). Images and the first three pages of a scanned PDF use bundled on-device OCR. The bundled recognizer is for Latin-script text. Always verify suggested dates against the complete original.
- A receipt can have both a return deadline and a separate warranty record. Confirmed dates generate reminders; unconfirmed suggestions do not.
- **Money** accepts manually entered payments or statement CSVs. The app suggests recurring payments and price changes after at least three observations; you choose what to save. It never moves money or cancels subscriptions.
- **Watch** checks public page text with required/excluded phrases and an optional unambiguous price. Javascript-only or signed-in pages are not supported.
- Optional IMAP import reads a dedicated mailbox/folder without marking messages read. The original email is preserved. Background-imported images/PDFs can be processed using **Extract text** in their document screen, keeping background jobs short.

## Reminders and battery management

Android WorkManager requests a background check about every 15 minutes and after opening the app or enabling notifications. Each watch keeps its own configured interval. Local deadline reminders work offline; website/email checks need internet access.

Android may defer jobs in Doze, battery saver or restricted background mode. Force-stopping the app disables work until you open it again. These are flexible background checks, not exact-time alarms. Settings shows notification access and provides links to Android notification/battery settings. There is no continuously running foreground service.

Tap a phone alert to open its reminder or matching listing. A linked receipt is available from the reminder. Original documents can be saved through Android’s file picker.

## Backup and restore

**Save backup** creates a portable ZIP containing records, original files and reminder preferences. Connection credentials are excluded. Store it privately: the ZIP itself is not encrypted.

**Restore backup** accepts the same validated format as desktop Daykeep. After you choose a backup, Android asks you to confirm replacement of the current records. The app validates the archive and original-file hashes in a temporary directory before switching databases. Invalid backups leave existing records intact. Reconnect optional email accounts after restoration.

## Build and signing

Install JDK 17 or newer, Python 3.12 and Android SDK platform 35/build tools 35.0.0. The Gradle wrapper downloads Gradle 8.13; initial builds download dependencies from their official repositories. The project uses Chaquopy 17.2.0 and bundled ML Kit text recognition 16.0.1.

```bash
cd android
./gradlew assembleDebug lintDebug
```

Debug builds are for development and use a different signing certificate. They cannot replace the personal release APK without uninstalling it. Keep the personal signing backup private; it is intentionally excluded from GitHub.

To produce an upgrade-compatible signed release, set these environment variables from your private signing backup (never put passwords in source or CI logs):

- `DAYKEEP_KEYSTORE`: absolute path to the personal `.p12` file
- `DAYKEEP_STORE_PASSWORD`: its store password
- `DAYKEEP_KEY_ALIAS`: `daykeep`
- `DAYKEEP_KEY_PASSWORD`: its key password
- `DAYKEEP_BUILD_PYTHON`: optional Python 3.12 executable path

Then run `./gradlew -PdaykeepAbis=arm64-v8a assembleRelease` for the phone APK (omit the property for a combined arm64/x86_64 build). The signed APK appears under `app/build/outputs/apk/release/`. Without signing variables, a release build remains unsigned.

## Verification

```bash
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
node tests/test_native_frontend.cjs
cd android
./gradlew assembleDebug lintDebug assembleDebugAndroidTest
# With an emulator or test device attached:
./gradlew connectedDebugAndroidTest
```

Android instrumentation covers the embedded runtime, local records/backup, bundled OCR and loading the real interface through the native bridge. Python tests exercise the shared domain logic, safe backup restoration, mobile API, notification state and background limits. Web-interface simulations cover native transport and navigation. Device manufacturer battery policies still vary.
