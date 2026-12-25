#!/usr/bin/env bash
# Fresh, disposable CI emulator after connectedDebugAndroidTest has uninstalled its APKs.
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "$(adb shell getprop ro.kernel.qemu | tr -d '\r')" = 1
adb shell wm size 1080x1920
adb shell wm density 360
# Hide unrelated emulator notifications without editing the captured app UI.
adb shell settings put global sysui_demo_allowed 1
adb shell am broadcast -a com.android.systemui.demo -e command enter
adb shell am broadcast -a com.android.systemui.demo -e command notifications -e visible false
adb shell am broadcast -a com.android.systemui.demo -e command clock -e hhmm 0941
adb shell settings put global heads_up_notifications_enabled 0
adb shell settings put secure show_ime_with_hard_keyboard 0
adb install -r android/app/build/outputs/apk/debug/app-debug.apk
adb install -r -t android/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
adb shell pm grant uk.daykeep.app android.permission.POST_NOTIFICATIONS
mkdir -p play-screens
adb shell am instrument -w -e captureStore true -e class uk.daykeep.app.PlayScreenTest uk.daykeep.app.test/androidx.test.runner.AndroidJUnitRunner | tee play-capture.log
grep -F 'OK (1 test)' play-capture.log
for name in 01-agenda 02-return 03-receipt 04-bills 05-schedule 06-reminder
do
  adb exec-out run-as uk.daykeep.app cat "cache/$name.jpg" > "play-screens/$name.jpg"
  test -s "play-screens/$name.jpg"
done
