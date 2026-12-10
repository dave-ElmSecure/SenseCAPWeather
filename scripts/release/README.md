# GitHub releases of the Mac and Windows apps

`build_release.sh` builds the downloads for a release. It doesn't publish
anything. You publish them, with the release notes in `notes/`, as below.

| Download | What it is |
|---|---|
| `SenseCAP-Weather-<version>-macOS.dmg` | The Mac app and its widget, signed with the Developer ID certificate and notarized, in a disk image with an Applications shortcut |
| `SenseCAP-Weather-<version>-Windows-x64.zip` | The Windows app as one self-contained `.exe` (no .NET install needed), for Intel/AMD PCs |
| `SenseCAP-Weather-<version>-Windows-arm64.zip` | The same, for ARM PCs |
| `SHA256SUMS.txt` | Their checksums |

They're written to `build/release/<version>/`, which is gitignored. The
version is `MARKETING_VERSION` in `macos/project.yml`, and the script
stops if `<Version>` in the Windows `.csproj` doesn't match it.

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
   targets), `ios/project.yml` and `windows/SenseCAP_Weather/SenseCAP_Weather.csproj`
   (`<Version>`), and commit.
2. Write `notes/v<version>.md`.
3. Build:

   ```
   NOTARY_PROFILE=sensecap-notary bash scripts/release/build_release.sh
   ```

   Pass `mac` or `windows` to build just one. Without `NOTARY_PROFILE`, the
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
