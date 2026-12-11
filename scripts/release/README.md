# GitHub releases of the Mac, Windows and Android apps and the Indicator firmware

`build_release.sh` builds the downloads for a release. It doesn't publish
anything. You publish them, with the release notes in `notes/`, as below.

| Download | What it is |
|---|---|
| `SenseCAP-Weather-<version>-macOS.dmg` | The Mac app and its widget, signed with the Developer ID certificate and notarized, in a disk image with an Applications shortcut |
| `SenseCAP-Weather-<version>-Windows-x64.zip` | The Windows app as one self-contained `.exe` (no .NET install needed), for Intel/AMD PCs |
| `SenseCAP-Weather-<version>-Windows-arm64.zip` | The same, for ARM PCs |
| `SenseCAP-Weather-<version>-Android.apk` | The Android app (Android 10 or later), signed with the release key from `android/keystore.properties`. Install it by opening it on the phone, or with `adb install` |
| `SenseCAP-Weather-<version>-Indicator-full.bin` | The SenseCAP Indicator firmware as one image for a first install, flashed at `0x0`. It also blanks the NVS partition, wiping the device's Wi-Fi settings, SenseCAP credentials and records |
| `SenseCAP-Weather-<version>-Indicator-app.bin` | Just the Indicator app, flashed at `0x10000`, to update a device already running it without losing its settings |
| `SHA256SUMS.txt` | Their checksums |

They're written to `build/release/<version>/`, which is gitignored. The
version is `MARKETING_VERSION` in `macos/project.yml`, and the script
stops if `<Version>` in the Windows `.csproj`, `versionName` in
`android/app/build.gradle.kts` or `PROJECT_VER` in
`indicator/CMakeLists.txt` doesn't match it.

## One-time setup: the Android release key

The APK must be signed with the same key in every release, or phones refuse
to install it as an update. Create the key and `android/keystore.properties`
once, as in [android/README.md](../../android/README.md)'s "Release
signing", and back both up somewhere safe. Both are gitignored. The script
stops if `keystore.properties` is missing, and checks that the APK isn't
debug-signed and reports the release version. It needs the Android SDK
(`android/local.properties` or `ANDROID_HOME`) and a JDK (`JAVA_HOME`,
defaulting to Android Studio's bundled one).

## One-time setup: the Indicator toolchain

The Indicator build needs ESP-IDF v5.3.5 and Seeed's
`SenseCAP_Indicator_ESP32` board-support repo, set up as in
[indicator/README.md](../../indicator/README.md)'s "Toolchain". The
script looks for ESP-IDF at `IDF_PATH` (default `~/esp/esp-idf`) and the
board-support components at `SENSECAP_INDICATOR_BSP_DIR` (default: that
repo cloned beside this one). You don't need to source `export.sh`
yourself.

It builds from scratch in `build/release/<version>/work/indicator-build`,
with an `sdkconfig` generated from the committed
`indicator/sdkconfig.defaults` rather than your local
`indicator/sdkconfig`, so a release can be rebuilt from its tag. If
`export.sh` fails because your default `python3` is newer than the one
ESP-IDF's Python environment was installed for, point `IDF_PYTHON` at the
older one, e.g. `IDF_PYTHON=/opt/homebrew/bin/python3.14`. Or run
ESP-IDF's `install.sh` again to set it up for the new Python.

## One-time setup: notarization

macOS only opens a downloaded app if Apple has notarized it. The script
notarizes the `.dmg` with a `notarytool` keychain profile. To create one:

1. At [account.apple.com](https://account.apple.com) → **Sign-In and
   Security** → **App-Specific Passwords**, create a password named, say,
   "notarytool".
2. Run this, entering your Apple ID and that password when asked:

   ```
   xcrun notarytool store-credentials sensecap-notary --team-id 439DFSB44F
   ```

   This saves them in your login keychain as the profile `sensecap-notary`.

The Mac app is built with the hardened runtime (`ENABLE_HARDENED_RUNTIME`
in `macos/project.yml`), which notarization requires. The export uses
`macos/ExportOptions-DeveloperID.plist`.

## Making a release

1. Set the new version in `macos/project.yml` (`MARKETING_VERSION`, both
   targets), `ios/project.yml`, `windows/SenseCAP_Weather/SenseCAP_Weather.csproj`
   (`<Version>`), `android/app/build.gradle.kts` (`versionName`, and raise
   `versionCode` by one) and `indicator/CMakeLists.txt` (`PROJECT_VER`), and
   commit.
2. Write `notes/v<version>.md`.
3. Build:

   ```
   NOTARY_PROFILE=sensecap-notary bash scripts/release/build_release.sh
   ```

   Pass `mac`, `windows`, `android` or `indicator` to build only those. Without `NOTARY_PROFILE`, the
   `.dmg` is signed but not notarized, and macOS won't open the app from it.
   That's fine for a test build, but not for a release.
4. Tag the commit and create the release with the downloads (from the repo
   root):

   ```
   V=1.0.0
   git tag -a v$V -m "SenseCAP Weather $V" && git push origin v$V
   gh release create v$V --title "SenseCAP Weather $V" \
       --notes-file scripts/release/notes/v$V.md \
       build/release/$V/SenseCAP-Weather-$V-* build/release/$V/SHA256SUMS.txt
   ```

   Add `--draft` to check the release on GitHub before publishing it.

## Signing on Windows

The Windows `.exe` isn't code-signed: that needs a code-signing
certificate from a certificate authority, which costs money. Until it's
signed, Windows SmartScreen warns on first run ("Windows protected your
PC" → **More info** → **Run anyway**), and the release notes say so.
