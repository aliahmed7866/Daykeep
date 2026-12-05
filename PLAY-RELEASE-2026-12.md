# Daykeep 1.4.0 release candidate — 5 December 2026

Targets API 36 with Android 16 Back handling, in-app getting-started help and a full privacy notice. Keeps existing application ID, data layout and release signing identity. Support: totastudiosupport@gmail.com. Free, no ads.

Validation: 94 Python tests; native JavaScript transport/UI assertions; Chromium against the real Python mobile bridge for create/save/reload, help/privacy/Back and responsive layout; assembleRelease/bundleRelease/lintRelease. Lint has no errors and nine warnings (platform-version, dependency update, WebView JavaScript and localisation). Release signatures and 16 KB ZIP/ELF alignment verified.

Actual Android acceptance is pending. Test shares/camera/OCR, notifications/snooze/reboot, battery restrictions and backup picker/restore on phones. ML Kit telemetry must be reflected in Data safety; never declare no data collection solely because OCR runs on-device. Host the supplied policy before public release.

Browser regression: install Python Playwright, set CHROMIUM_PATH if needed, run `python tests/check_native_browser.py`. This exercises the real Python mobile bridge but stubs native permissions/pickers; it is not device evidence.
