#!/bin/bash
# Archives the iOS and Mac apps and uploads them to App Store Connect, where
# they appear in TestFlight once Apple has processed them.
#
# The iOS upload carries everything embedded in the iPhone app: both widget
# extensions, the Apple Watch app and its complications. The Mac upload
# carries the Mac app and its widget.
#
# Usage: bash scripts/testflight/upload_to_testflight.sh [options] [ios] [mac]
#   With neither ios nor mac, does both.
#
# Options:
#   --build N       Build number (CFBundleVersion) for every target. Default:
#                   the current time as YYYYMMDDHHMM, which always increases,
#                   as App Store Connect requires.
#   --export-only   Archive and export the .ipa/.pkg to build/testflight/,
#                   but don't upload.
#   -h, --help      Show this help.
#
# Signing in to App Store Connect: by default, the Apple ID signed in under
# Xcode → Settings → Accounts. To use an App Store Connect API key instead
# (for example on a machine without Xcode signed in), set all three of
# ASC_KEY_PATH (the .p8 file), ASC_KEY_ID and ASC_ISSUER_ID.
#
# The version (CFBundleShortVersionString) comes from MARKETING_VERSION in
# ios/project.yml and macos/project.yml; change it there for a new version.

set -euo pipefail

REPO="$(cd "$(dirname "$0")/../.." && pwd)"

usage() { sed -n '2,/^$/p' "$0" | sed 's/^# \{0,1\}//'; }

BUILD=""
EXPORT_ONLY=false
PLATFORMS=()
while [[ $# -gt 0 ]]; do
    case "$1" in
        --build) BUILD="${2:?--build needs a number}"; shift 2 ;;
        --export-only) EXPORT_ONLY=true; shift ;;
        -h|--help) usage; exit 0 ;;
        ios|mac) PLATFORMS+=("$1"); shift ;;
        *) echo "Unknown argument: $1" >&2; usage >&2; exit 1 ;;
    esac
done
[[ ${#PLATFORMS[@]} -gt 0 ]] || PLATFORMS=(ios mac)
BUILD="${BUILD:-$(date +%Y%m%d%H%M)}"
[[ "$BUILD" =~ ^[0-9]+(\.[0-9]+){0,2}$ ]] || { echo "Build number must be like 42 or 1.2.3: $BUILD" >&2; exit 1; }

OUT="$REPO/build/testflight/$BUILD"
DERIVED="$REPO/build/testflight/derived-data"

# Extra xcodebuild arguments for signing in to App Store Connect, if an API
# key is configured; empty means Xcode's signed-in account.
# (Expanded as ${AUTH_ARGS[@]+...} below: macOS's bash 3.2 treats an empty
# array as unset under set -u.)
AUTH_ARGS=()
if [[ -n "${ASC_KEY_PATH:-}${ASC_KEY_ID:-}${ASC_ISSUER_ID:-}" ]]; then
    [[ -n "${ASC_KEY_PATH:-}" && -n "${ASC_KEY_ID:-}" && -n "${ASC_ISSUER_ID:-}" ]] \
        || { echo "Set all three of ASC_KEY_PATH, ASC_KEY_ID and ASC_ISSUER_ID, or none." >&2; exit 1; }
    AUTH_ARGS=(-authenticationKeyPath "$ASC_KEY_PATH" -authenticationKeyID "$ASC_KEY_ID"
               -authenticationKeyIssuerID "$ASC_ISSUER_ID")
fi

# Uploading uncommitted code makes a build you can't reproduce later.
if [[ -n "$(git -C "$REPO" status --porcelain --untracked-files=no)" ]]; then
    echo "Warning: the working tree has uncommitted changes; they'll be in this build." >&2
fi

# Prints the MARKETING_VERSION set in project file $1.
marketing_version() {
    grep -m1 'MARKETING_VERSION:' "$1" | sed -E 's/.*"([^"]+)".*/\1/'
}

# Archives scheme SenseCAP_Weather of project $1 (ios or macos) for
# destination $2, then exports it with that platform's App Store export
# options, uploading unless --export-only. Prints where things went.
archive_and_send() {
    local platform=$1 destination=$2 name=$3
    local project="$REPO/$platform/SenseCAP_Weather.xcodeproj"
    local archive="$OUT/SenseCAP_Weather-$platform.xcarchive"
    local version
    version=$(marketing_version "$REPO/$platform/project.yml")

    echo "== $name $version ($BUILD)"
    if command -v xcodegen >/dev/null; then
        (cd "$REPO/$platform" && xcodegen generate --quiet)
    fi

    echo "Archiving..."
    xcodebuild -project "$project" -scheme SenseCAP_Weather -configuration Release \
        -destination "$destination" -derivedDataPath "$DERIVED/$platform" \
        -archivePath "$archive" -allowProvisioningUpdates ${AUTH_ARGS[@]+"${AUTH_ARGS[@]}"} \
        CURRENT_PROJECT_VERSION="$BUILD" archive 2>&1 \
        | grep -E '(error|warning: .*[Ss]ign).*:|ARCHIVE (SUCCEEDED|FAILED)' || true
    [[ -d "$archive" ]] || { echo "Archive failed for $name" >&2; exit 1; }

    # The checked-in export options write a file; switch a copy to upload.
    local options="$OUT/ExportOptions-$platform.plist"
    cp "$REPO/$platform/ExportOptions-AppStore.plist" "$options"
    if ! $EXPORT_ONLY; then
        /usr/libexec/PlistBuddy -c "Set :destination upload" "$options"
    fi

    if $EXPORT_ONLY; then echo "Exporting..."; else echo "Uploading to App Store Connect..."; fi
    local log="$OUT/export-$platform.log"
    if ! xcodebuild -exportArchive -archivePath "$archive" -exportOptionsPlist "$options" \
            -exportPath "$OUT/$platform" -allowProvisioningUpdates ${AUTH_ARGS[@]+"${AUTH_ARGS[@]}"} >"$log" 2>&1; then
        grep -E 'error' "$log" | sed 's/^/  /' >&2 || true
        echo "Export/upload failed for $name; full log: $log" >&2
        exit 1
    fi
    if $EXPORT_ONLY; then
        echo "Exported to $OUT/$platform/"
    else
        echo "Uploaded. Apple processes it for a few minutes to an hour before it shows in TestFlight."
    fi
}

mkdir -p "$OUT"
for platform in "${PLATFORMS[@]}"; do
    case "$platform" in
        ios) archive_and_send ios 'generic/platform=iOS' "iOS (with widgets and the Apple Watch app)" ;;
        mac) archive_and_send macos 'generic/platform=macOS' "macOS (with its widget)" ;;
    esac
done

echo
echo "Archives and logs: $OUT"
if ! $EXPORT_ONLY; then
    echo "Next, in App Store Connect → TestFlight for each app: answer the export"
    echo "compliance question for the new build, then add it to a tester group."
fi
