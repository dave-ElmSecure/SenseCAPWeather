# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project status

The Apache implementation (see below) is the only platform with code so far. The standalone app and iOS app are not yet started.

## Commands (Apache implementation)

All commands assume the repo root as cwd. No third-party packages are required — the CGI scripts use only the Python 3 standard library.

- Set up credentials (once): `cp apache/config/config.ini.example apache/config/config.ini` and fill in your SenseCAP API ID/key. This file is gitignored — never commit it.
- Syntax-check the CGI scripts: `python3 -m py_compile apache/cgi-bin/*.py`
- Run a single endpoint directly (no Apache needed) by setting `QUERY_STRING` and executing it as a script — CGI scripts read params from that env var and write an HTTP-style response (status/header lines, then JSON) to stdout:
  ```
  QUERY_STRING="device_eui=2CF7F1C0XXXXXXXX" python3 apache/cgi-bin/view_latest_telemetry_data.py
  ```
- Full local Apache setup/reload steps (macOS httpd vs Raspberry Pi apache2) are in [apache/README.md](apache/README.md).

## Project purpose

A multi-platform application that pulls weather data from the SenseCap Portal (https://sensecap.seeed.cc/portal/) and displays it, using the SenseCAP HTTP APIs documented at https://sensecap-docs.seeed.cc/introduction.html (device data API: https://sensecap-docs.seeed.cc/device_data.html).

## Planned architecture

Three platform targets are planned, to be implemented in this order:

1. **Apache Web Server** (macOS and Raspberry Pi) — in progress, in `apache/`. See below.
2. **Standalone application** for macOS and Raspberry Pi — later.
3. **Swift app** for iOS (iPhone and iPad) — later.

### Apache implementation (`apache/`)

Each SenseCAP [Device Data API](https://sensecap-docs.seeed.cc/device_data.html) endpoint is a standalone Python 3 CGI script under `apache/cgi-bin/`, run directly by Apache via `mod_cgi` (`apache/conf/weatherstation.conf`) — there is no long-running app process. All three scripts share `apache/cgi-bin/_common.py`, which:

- loads the SenseCAP host/API ID/API key from `apache/config/config.ini` (gitignored; template at `apache/config/config.ini.example`),
- builds the outbound request with HTTP Basic auth and forwards only the recognized query params (rejecting requests missing `device_eui`),
- and passes the upstream JSON response body straight through to the client, translating network/config failures into a `{"error": ...}` JSON body with an appropriate status.

Adding a new device data endpoint means adding one small script that maps incoming query params to the upstream endpoint name/params, then calls `common.run(build_request)` — the auth, error handling, and response plumbing is not duplicated per-endpoint.

## Requirements driving the design

- Raw data is pulled from the SenseCAP portal via the SenseCAP HTTP APIs.
- Data is displayed in JSON format.
- All HTTP APIs documented at https://sensecap-docs.seeed.cc/device_data.html are to be implemented.
- An application ID and API key are read from a config file (do not hardcode credentials).
