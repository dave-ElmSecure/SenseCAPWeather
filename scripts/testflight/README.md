# Uploading to TestFlight

`upload_to_testflight.sh` archives the iOS and Mac apps and uploads them to
App Store Connect, where they appear in TestFlight once Apple has processed
them (a few minutes to an hour).

```
bash scripts/testflight/upload_to_testflight.sh             # both apps
bash scripts/testflight/upload_to_testflight.sh ios         # just iOS
bash scripts/testflight/upload_to_testflight.sh --export-only   # build the .ipa/.pkg, don't upload
bash scripts/testflight/upload_to_testflight.sh --build 7 mac   # choose the build number
```

| Upload | App Store Connect record | Contains |
|---|---|---|
| iOS | `org.davemercer.sensecap-weather.ios` | the iPhone/iPad app, its Home and Lock Screen widgets, the Apple Watch app and its complications |
| Mac | `org.davemercer.sensecap-weather.mac` | the Mac app and its desktop widget |

**Build numbers.** Every upload needs a build number higher than the last
one for that app. The script gives every target the same build number,
passed to `xcodebuild` as `CURRENT_PROJECT_VERSION`, so `project.yml` isn't
edited. By default it's the current time, `YYYYMMDDHHMM` (e.g.
`202612091625`), which always increases. Use `--build N` to choose one
instead; it must still be higher than any build already uploaded.

**Version.** The version users see (`1.0.0`) is `MARKETING_VERSION` in
`ios/project.yml` and `macos/project.yml`. Change it there (in every
target), and regenerate, for a new version.

**Signing in.** The upload uses the Apple ID signed in under Xcode →
Settings → Accounts. To use an App Store Connect API key instead, set
`ASC_KEY_PATH` (the `.p8` file), `ASC_KEY_ID` and `ASC_ISSUER_ID`. Signing
uses the Apple Distribution certificate and App Store profiles, which
automatic signing creates or refreshes as needed.

**After each upload**, in App Store Connect → the app → TestFlight: answer
the export compliance question for the new build (the apps don't set
`ITSAppUsesNonExemptEncryption`; see ios/README.md's "App Store and
TestFlight"), then add the build to a tester group.

The script warns if the working tree has uncommitted changes, since they'd
end up in the build. Archives, export options and logs for each run are
kept in `build/testflight/<build number>/` (gitignored).
