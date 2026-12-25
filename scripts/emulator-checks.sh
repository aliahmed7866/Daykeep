#!/usr/bin/env bash
# Run only on a new, disposable Actions emulator, with no release credentials.
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "$(adb shell getprop ro.kernel.qemu | tr -d '\r')" = 1
api="$(adb shell getprop ro.build.version.sdk | tr -d '\r')"
tmp=$(mktemp -d)
signer="$(find "$ANDROID_HOME/build-tools" -name apksigner -type f | sort -V | tail -1)"
test -x "$signer"
package=uk.daykeep.app

diagnose() {
  adb shell dumpsys activity lastanr | head -90 || true
  adb logcat -d -t 1500 -s ActivityManager:E AndroidRuntime:E chromium:E | tail -80 || true
}
trap diagnose ERR

# Let the system finish provisioning before timing the first interactive launch.
adb shell input keyevent KEYCODE_WAKEUP
adb shell wm dismiss-keyguard
sleep 15
# Exercise the normal release variant using a one-use test identity. This APK is never published.
keytool -genkeypair -keystore "$tmp/ci.p12" -storepass android -keypass android \
  -alias test -dname 'CN=Ephemeral Android CI' -keyalg RSA -keysize 2048 -validity 2
"$signer" sign --ks "$tmp/ci.p12" --ks-pass pass:android \
  --out "$tmp/ci.apk" android/app/build/outputs/apk/release/app-release-unsigned.apk
"$signer" verify "$tmp/ci.apk"
adb install "$tmp/ci.apk"
javac -d "$tmp" scripts/CheckAgenda.java
for attempt in 1 2 3
do
  adb shell am force-stop "$package"
  adb shell am start -W -n "$package/.MainActivity"
  ready=false
  for i in {1..12}
  do
    # Check the actual visible WebView through Android's accessibility tree.
    if adb shell uiautomator dump /sdcard/ui.xml >/dev/null 2>&1 && adb exec-out cat /sdcard/ui.xml >"$tmp/window.xml" && grep -Fq 'Your agenda' "$tmp/window.xml"; then
      ready=true
      break
    fi
    sleep 2
  done
  test "$ready" = true
  # The accessibility tree can advance before an emulator presents its first frame.
  painted=false
  for frame in {1..10}
  do
    adb exec-out screencap -p > "$tmp/start.png"
    if java -Djava.awt.headless=true -cp "$tmp" CheckAgenda "$tmp/start.png"; then
      painted=true
      break
    fi
    sleep 2
  done
  test "$painted" = true
  echo "Release cold start $attempt reached and displayed the agenda on API $api (capture $frame)"
done
if adb logcat -b events -d | grep -E "am_(anr|crash).*uk[.]daykeep[.]app"; then
  diagnose
  exit 1
fi
adb uninstall "$package"
adb shell settings put secure show_ime_with_hard_keyboard 0
android/gradlew -p android --max-workers=2 :app:connectedDebugAndroidTest
if [ "$api" = 35 ]; then
  bash scripts/play-screens.sh
fi
