#!/bin/bash
# Builds the downloads for a GitHub release of the Mac, Windows and Android
# apps and the SenseCAP Indicator firmware, into build/release/<version>/:
#
#   SenseCAP-Weather-<version>-macOS.dmg        the Mac app and its widget,
#                                               Developer ID signed (and
#                                               notarized, see below)
#   SenseCAP-Weather-<version>-Windows-x64.zip  the Windows app for Intel/AMD PCs
#   SenseCAP-Weather-<version>-Windows-arm64.zip  ... and for ARM PCs
#   SenseCAP-Weather-<version>-Android.apk      the Android app, signed with
#                                               the release key
#   SenseCAP-Weather-<version>-Indicator-full.bin  the Indicator firmware as
#                                               one image for a first install
#                                               (flash at 0x0; also wipes the
#                                               device's settings/credentials)
#   SenseCAP-Weather-<version>-Indicator-app.bin   just the app, to update a
#                                               device running it (flash at
#                                               0x10000; keeps its settings)
#   SHA256SUMS.txt                              checksums of all of these
#
# It doesn't publish anything; see scripts/release/README.md for creating
# the GitHub release from these.
#
# Usage: bash scripts/release/build_release.sh [mac] [windows] [android] [indicator]
#   With none, builds all four.
#
# Notarization: set NOTARY_PROFILE to the name of a notarytool keychain
# profile (created once with `xcrun notarytool store-credentials`) and the
# .dmg is notarized by Apple and stapled. Without it the .dmg is still
# signed but not notarized, and macOS refuses to open the app from it
# ("Apple could not verify..."); fine for testing, not for a release.
#
# Android: needs the Android SDK (android/local.properties or ANDROID_HOME)
# and a JDK (JAVA_HOME, default Android Studio's bundled one), and the
# release key described in android/keystore.properties (gitignored; see
# android/README.md's "Release signing"). Without that file it stops rather
# than ship a debug-signed APK.
#
# Indicator: needs ESP-IDF (IDF_PATH, default ~/esp/esp-idf) and Seeed's
# SenseCAP_Indicator_ESP32 board-support repo (SENSECAP_INDICATOR_BSP_DIR,
# default: cloned beside this repo); see indicator/README.md's "Toolchain".
# The firmware is built from scratch in build/release/<version>/work, with
# an sdkconfig generated from the committed indicator/sdkconfig.defaults,
# never your local indicator/sdkconfig, so a release can be reproduced from
# its tag. If your default python3 is newer than the one ESP-IDF's Python
# environment was installed for, set IDF_PYTHON to that older python3.
#
# The version is MARKETING_VERSION in macos/project.yml, which must match
# <Version> in windows/SenseCAP_Weather/SenseCAP_Weather.csproj, versionName
# in android/app/build.gradle.kts and PROJECT_VER in indicator/CMakeLists.txt.

set -euo pipefail

REPO="$(cd "$(dirname "$0")/../.." && pwd)"

usage() { sed -n '2,/^$/p' "$0" | sed 's/^# \{0,1\}//'; }

PLATFORMS=()
while [[ $# -gt 0 ]]; do
    case "$1" in
        mac|windows|android|indicator) PLATFORMS+=("$1"); shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown argument: $1" >&2; usage >&2; exit 1 ;;
    esac
done
[[ ${#PLATFORMS[@]} -gt 0 ]] || PLATFORMS=(mac windows android indicator)

# The version, from all four projects, which have to agree.
MAC_VERSION=$(grep -m1 'MARKETING_VERSION:' "$REPO/macos/project.yml" | sed -E 's/.*"([^"]+)".*/\1/')
WIN_VERSION=$(sed -nE 's/.*<Version>([^<]+)<\/Version>.*/\1/p' "$REPO/windows/SenseCAP_Weather/SenseCAP_Weather.csproj")
if [[ "$MAC_VERSION" != "$WIN_VERSION" ]]; then
    echo "Version mismatch: macos/project.yml says $MAC_VERSION, the Windows .csproj says $WIN_VERSION." >&2
    exit 1
fi
INDICATOR_VERSION=$(sed -nE 's/^set\(PROJECT_VER "([^"]+)"\).*/\1/p' "$REPO/indicator/CMakeLists.txt")
if [[ "$MAC_VERSION" != "$INDICATOR_VERSION" ]]; then
    echo "Version mismatch: macos/project.yml says $MAC_VERSION, indicator/CMakeLists.txt says $INDICATOR_VERSION." >&2
    exit 1
fi
ANDROID_VERSION=$(sed -nE 's/^ *versionName = "([^"]+)".*/\1/p' "$REPO/android/app/build.gradle.kts")
if [[ "$MAC_VERSION" != "$ANDROID_VERSION" ]]; then
    echo "Version mismatch: macos/project.yml says $MAC_VERSION, android/app/build.gradle.kts says $ANDROID_VERSION." >&2
    exit 1
fi
VERSION=$MAC_VERSION
NAME="SenseCAP-Weather-$VERSION"
OUT="$REPO/build/release/$VERSION"
WORK="$OUT/work"

# A release should be built from committed code, so it can be reproduced
# from the tag.
if [[ -n "$(git -C "$REPO" status --porcelain --untracked-files=no)" ]]; then
    echo "Warning: the working tree has uncommitted changes; they'll be in this build." >&2
fi

# The Developer ID certificate, by its SHA-1 (the name has spaces, and
# there may be more than one Apple certificate in the keychain).
developer_id() {
    security find-identity -v -p codesigning \
        | awk '/"Developer ID Application: .*\(439DFSB44F\)"/ { print $2; exit }'
}

# Builds the Mac .dmg: archive, export signed with Developer ID, put the app
# in a .dmg beside an Applications shortcut, sign the .dmg, and notarize and
# staple it when NOTARY_PROFILE is set.
build_mac() {
    echo "== macOS $VERSION"
    local identity
    identity=$(developer_id)
    [[ -n "$identity" ]] || { echo "No 'Developer ID Application' certificate for team 439DFSB44F in the keychain." >&2; exit 1; }

    if command -v xcodegen >/dev/null; then
        (cd "$REPO/macos" && xcodegen generate --quiet)
    fi
    local archive="$WORK/SenseCAP_Weather-macos.xcarchive"
    echo "Archiving..."
    xcodebuild -project "$REPO/macos/SenseCAP_Weather.xcodeproj" -scheme SenseCAP_Weather \
        -configuration Release -destination 'generic/platform=macOS' \
        -derivedDataPath "$WORK/derived-data-macos" -archivePath "$archive" \
        -allowProvisioningUpdates archive 2>&1 \
        | grep -E '(error|warning: .*[Ss]ign).*:|ARCHIVE (SUCCEEDED|FAILED)' || true
    [[ -d "$archive" ]] || { echo "Archive failed" >&2; exit 1; }

    echo "Exporting with Developer ID signing..."
    local export_dir="$WORK/macos-export" log="$WORK/export-macos.log"
    rm -rf "$export_dir"
    if ! xcodebuild -exportArchive -archivePath "$archive" \
            -exportOptionsPlist "$REPO/macos/ExportOptions-DeveloperID.plist" \
            -exportPath "$export_dir" -allowProvisioningUpdates >"$log" 2>&1; then
        grep -E 'error' "$log" | sed 's/^/  /' >&2 || true
        echo "Export failed; full log: $log" >&2
        exit 1
    fi
    local app="$export_dir/SenseCAP Weather.app"
    codesign --verify --deep --strict "$app"

    # The .dmg's contents: the app, and a shortcut to drag it onto.
    echo "Making the disk image..."
    local stage="$WORK/dmg"
    rm -rf "$stage" && mkdir -p "$stage"
    ditto "$app" "$stage/SenseCAP Weather.app"
    ln -s /Applications "$stage/Applications"
    local dmg="$OUT/$NAME-macOS.dmg"
    rm -f "$dmg"
    hdiutil create -quiet -volname "SenseCAP Weather $VERSION" -srcfolder "$stage" \
        -fs HFS+ -format UDZO "$dmg"
    codesign --sign "$identity" --timestamp "$dmg"

    if [[ -n "${NOTARY_PROFILE:-}" ]]; then
        echo "Notarizing (usually a few minutes)..."
        xcrun notarytool submit "$dmg" --keychain-profile "$NOTARY_PROFILE" --wait \
            | tee "$WORK/notarize-macos.log" | grep -E 'status:|id:' | sed 's/^ */  /'
        grep -q 'status: Accepted' "$WORK/notarize-macos.log" \
            || { echo "Notarization failed; see: xcrun notarytool log <id> --keychain-profile $NOTARY_PROFILE" >&2; exit 1; }
        xcrun stapler staple -q "$dmg"
        spctl --assess --type open --context context:primary-signature -v "$dmg" 2>&1 | sed 's/^/  /'
    else
        echo "  NOT notarized (NOTARY_PROFILE isn't set): macOS will refuse to open it."
    fi
    echo "  $dmg"
}

# Builds one Windows zip: a self-contained single-file .exe (no .NET
# install needed) for runtime $1 (win-x64 or win-arm64).
build_windows_one() {
    local rid=$1 arch=${1#win-}
    local publish="$WORK/windows-$rid"
    rm -rf "$publish"
    # EnableWindowsTargeting lets the WPF app build on macOS/Linux.
    # The .pdb is left out (DebugType=none); the single file is compressed.
    dotnet publish "$REPO/windows/SenseCAP_Weather/SenseCAP_Weather.csproj" \
        -c Release -r "$rid" --self-contained true \
        -p:PublishSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true \
        -p:EnableCompressionInSingleFile=true -p:DebugType=none \
        -p:EnableWindowsTargeting=true -o "$publish" 2>&1 \
        | grep -E ' error |warning MSB|-> ' | sed 's/^ */  /' || true
    [[ -f "$publish/SenseCAP_Weather.exe" ]] || { echo "Windows $arch build failed" >&2; exit 1; }
    # Named for people, not the assembly.
    mv "$publish/SenseCAP_Weather.exe" "$publish/SenseCAP Weather.exe"
    local zip="$OUT/$NAME-Windows-$arch.zip"
    rm -f "$zip"
    (cd "$publish" && zip -q -X "$zip" "SenseCAP Weather.exe")
    echo "  $zip"
}

# Builds both Windows zips.
build_windows() {
    echo "== Windows $VERSION"
    build_windows_one win-x64
    build_windows_one win-arm64
}

# Builds the Android APK from clean, signed with the release key from
# android/keystore.properties, and checks its signer and version.
build_android() {
    echo "== Android $VERSION"
    [[ -f "$REPO/android/keystore.properties" ]] \
        || { echo "No android/keystore.properties; a release APK must be signed with the release key (see android/README.md)." >&2; exit 1; }
    local jbr="/Applications/Android Studio.app/Contents/jbr/Contents/Home"
    if [[ -z "${JAVA_HOME:-}" && -d "$jbr" ]]; then export JAVA_HOME="$jbr"; fi
    (cd "$REPO/android" && ./gradlew --quiet clean assembleRelease) >"$WORK/android-build.log" 2>&1 \
        || { grep -E '^e: |error|FAILED' "$WORK/android-build.log" | sed 's/^/  /' >&2; echo "Build failed; full log: $WORK/android-build.log" >&2; exit 1; }
    local apk="$REPO/android/app/build/outputs/apk/release/app-release.apk"
    # The SDK's newest build-tools, for apksigner and aapt2.
    local sdk="${ANDROID_HOME:-$(sed -nE 's/^sdk\.dir=(.*)/\1/p' "$REPO/android/local.properties" 2>/dev/null)}"
    local tools
    tools=$(ls -d "$sdk"/build-tools/* 2>/dev/null | sort -V | tail -1)
    [[ -n "$tools" ]] || { echo "No Android build-tools under $sdk (set ANDROID_HOME)." >&2; exit 1; }
    # Each tool's output is captured before grepping: under pipefail, `tool | grep -q`
    # fails when grep exits early and the tool dies of SIGPIPE.
    local certs badging
    certs=$("$tools/apksigner" verify --print-certs "$apk" 2>/dev/null) \
        || { echo "The APK's signature doesn't verify." >&2; exit 1; }
    if grep -q "Signer #1 certificate DN: CN=Android Debug" <<<"$certs"; then
        echo "The APK is signed with the debug key, not the release key." >&2; exit 1
    fi
    badging=$("$tools/aapt2" dump badging "$apk")
    grep -q "versionName='$VERSION'" <<<"$badging" \
        || { echo "The built APK doesn't report version $VERSION." >&2; exit 1; }
    cp "$apk" "$OUT/$NAME-Android.apk"
    echo "  $OUT/$NAME-Android.apk"
}

# Builds the Indicator firmware from scratch and writes the two .bin files:
# the full image (bootloader, partition table and app merged from 0x0, with
# the NVS partition between them left blank) and the app on its own.
build_indicator() {
    echo "== Indicator $VERSION"
    local idf="${IDF_PATH:-$HOME/esp/esp-idf}"
    [[ -f "$idf/export.sh" ]] || { echo "No ESP-IDF at $idf (set IDF_PATH)." >&2; exit 1; }
    local bsp="${SENSECAP_INDICATOR_BSP_DIR:-$REPO/../SenseCAP_Indicator_ESP32/components}"
    [[ -d "$bsp" ]] || { echo "No SenseCAP_Indicator_ESP32 components at $bsp (set SENSECAP_INDICATOR_BSP_DIR)." >&2; exit 1; }

    local build="$WORK/indicator-build"
    rm -rf "$build"
    mkdir -p "$build"
    # A subshell, so export.sh's environment doesn't leak into the rest of
    # this script (and its unset variables don't trip `set -u`).
    (
        set +u
        if [[ -n "${IDF_PYTHON:-}" ]]; then
            mkdir -p "$build/python"
            ln -sf "$IDF_PYTHON" "$build/python/python3"
            ln -sf "$IDF_PYTHON" "$build/python/python"
            PATH="$build/python:$PATH"
        fi
        # shellcheck disable=SC1091
        source "$idf/export.sh" >"$WORK/indicator-export.log" 2>&1 \
            || { echo "ESP-IDF's export.sh failed; see $WORK/indicator-export.log" >&2; exit 1; }
        export SENSECAP_INDICATOR_BSP_DIR="$bsp"
        echo "Building (a few minutes)..."
        idf.py -C "$REPO/indicator" -B "$build" -D SDKCONFIG="$build/sdkconfig" build \
            >"$WORK/indicator-build.log" 2>&1 \
            || { grep -E 'error' "$WORK/indicator-build.log" | sed 's/^/  /' >&2; echo "Build failed; full log: $WORK/indicator-build.log" >&2; exit 1; }
        cd "$build"
        python -m esptool --chip esp32s3 merge_bin -o "$OUT/$NAME-Indicator-full.bin" @flash_args >/dev/null
        python -m esptool image_info --version 2 sensecap_weather_indicator.bin | grep -q "App version: $VERSION" \
            || { echo "The built app doesn't report version $VERSION." >&2; exit 1; }
    )
    cp "$build/sensecap_weather_indicator.bin" "$OUT/$NAME-Indicator-app.bin"
    echo "  $OUT/$NAME-Indicator-full.bin"
    echo "  $OUT/$NAME-Indicator-app.bin"
}

mkdir -p "$OUT" "$WORK"
for platform in "${PLATFORMS[@]}"; do
    case "$platform" in
        mac) build_mac ;;
        windows) build_windows ;;
        android) build_android ;;
        indicator) build_indicator ;;
    esac
done

# Checksums of everything built so far for this version.
(cd "$OUT" && shasum -a 256 "$NAME"-* > SHA256SUMS.txt)
echo
echo "Downloads and SHA256SUMS.txt are in $OUT"
