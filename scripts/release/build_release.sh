#!/bin/bash
# Builds the downloads for a GitHub release of the Mac and Windows apps,
# into build/release/<version>/:
#
#   SenseCAP-Weather-<version>-macOS.dmg        the Mac app and its widget,
#                                               Developer ID signed (and
#                                               notarized, see below)
#   SenseCAP-Weather-<version>-Windows-x64.zip  the Windows app for Intel/AMD PCs
#   SenseCAP-Weather-<version>-Windows-arm64.zip  ... and for ARM PCs
#   SHA256SUMS.txt                              checksums of the three
#
# It doesn't publish anything; see scripts/release/README.md for creating
# the GitHub release from these.
#
# Usage: bash scripts/release/build_release.sh [mac] [windows]
#   With neither, builds both.
#
# Notarization: set NOTARY_PROFILE to the name of a notarytool keychain
# profile (created once with `xcrun notarytool store-credentials`) and the
# .dmg is notarized by Apple and stapled. Without it the .dmg is still
# signed but not notarized, and macOS refuses to open the app from it
# ("Apple could not verify..."); fine for testing, not for a release.
#
# The version is MARKETING_VERSION in macos/project.yml, which must match
# <Version> in windows/SenseCAP_Weather/SenseCAP_Weather.csproj.

set -euo pipefail

REPO="$(cd "$(dirname "$0")/../.." && pwd)"

usage() { sed -n '2,/^$/p' "$0" | sed 's/^# \{0,1\}//'; }

PLATFORMS=()
while [[ $# -gt 0 ]]; do
    case "$1" in
        mac|windows) PLATFORMS+=("$1"); shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown argument: $1" >&2; usage >&2; exit 1 ;;
    esac
done
[[ ${#PLATFORMS[@]} -gt 0 ]] || PLATFORMS=(mac windows)

# The version, from both projects, which have to agree.
MAC_VERSION=$(grep -m1 'MARKETING_VERSION:' "$REPO/macos/project.yml" | sed -E 's/.*"([^"]+)".*/\1/')
WIN_VERSION=$(sed -nE 's/.*<Version>([^<]+)<\/Version>.*/\1/p' "$REPO/windows/SenseCAP_Weather/SenseCAP_Weather.csproj")
if [[ "$MAC_VERSION" != "$WIN_VERSION" ]]; then
    echo "Version mismatch: macos/project.yml says $MAC_VERSION, the Windows .csproj says $WIN_VERSION." >&2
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

mkdir -p "$OUT" "$WORK"
for platform in "${PLATFORMS[@]}"; do
    case "$platform" in
        mac) build_mac ;;
        windows) build_windows ;;
    esac
done

# Checksums of everything built so far for this version.
(cd "$OUT" && shasum -a 256 "$NAME"-* > SHA256SUMS.txt)
echo
echo "Downloads and SHA256SUMS.txt are in $OUT"
