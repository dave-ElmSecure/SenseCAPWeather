# SenseCAP PWSWeather Publisher

The purpose of the SenseCAP PWSWeather Publisher is to consume data from the file produced by the [SenseCAP Poller](../../poller/) and publish it to [PWSWeather](https://www.pwsweather.com). PWSWeather accepts the same upload as Weather Underground's [PWS Upload Protocol](https://support.weather.com/s/article/PWS-Upload-Protocol?language=en_US) — same parameters, field names, and units — so this daemon is a copy of the [Weather Underground publisher](../weather_underground/) that differs only in the endpoint, the credentials, and how it reads PWSWeather's response (see "How it differs from the Weather Underground publisher" below).

See [REQUIREMENTS.md](REQUIREMENTS.md) for the formal requirements this implementation satisfies, and the common [daemons requirements](../../REQUIREMENTS.md) for what it shares with every other daemon in this repo (logging, status reporting, install/uninstall, etc.).

## Layout

- `src/` — the daemon itself:
  - `publisher.py` — entry point and check loop (data-file watching, signal handling, the last-published marker).
  - `config.py` — loads/validates `pwsweather_publisher.ini` (see "Configuration" below).
  - `unit_conversion.py` — converts each SenseCAP measurement in a polled reading to the PWS Upload Protocol field/unit it corresponds to (see "Unit conversion" below).
  - `daily_rain_tracker.py` — derives PWS's local-midnight-scoped `dailyrainin` from SenseCAP's since-last-reset Rain Accumulation counter, with its own persisted state (see "Unit conversion" below).
  - `pwsweather_client.py` — builds and sends the PWS upload request, and interprets PWSWeather's response.
  - `status_report.py` — reads the persisted status file and prints a human-readable report; used by `pwsweather-publisher-status.sh`.
- `scripts/` — `pwsweather-publisher-start.sh` / `pwsweather-publisher-stop.sh` / `pwsweather-publisher-restart.sh` / `pwsweather-publisher-status.sh`, the control scripts (see "Controlling the daemon" below).
- `installer/` — install/uninstall scripts and the templates they use:
  - `install.sh` / `uninstall.sh`
  - `config.ini.example` — template `pwsweather_publisher.ini`.
  - `sensecap-pwsweather-publisher.service` — systemd unit template (placeholders substituted by `install.sh`).

Shared code used by this daemon (and the SenseCAP Poller) lives in [`../../include/src`](../../include/src) — `daemon_logging.py` (daily-rotating log files), `daemon_status.py` (the persisted status JSON + report formatting), and `http_client.py` (send-and-log-and-track one HTTP request, used here for the PWS upload the same way the poller uses it for its SenseCAP call). `publisher.py` and `status_report.py` add that directory to `sys.path` relative to their own location, so the `daemons/` tree needs to be deployed as a whole (which `install.sh` does), same as the poller.

No third-party packages are required — everything uses the Python 3 standard library.

## Configuration

`pwsweather_publisher.ini` (installed at `/etc/sensecap-weather/pwsweather_publisher.ini` — the same shared config root the poller's `poller.ini` lives in, just a different file; override the path for local runs with the `SENSECAP_PWSWEATHER_PUBLISHER_CONFIG` environment variable):

```ini
[pwsweather]
station_id = YOUR_STATION_ID
station_key = YOUR_STATION_KEY
host = https://www.pwsweather.com/pwsupdate/pwsupdate.php

[publisher]
check_interval_seconds = 60
```

`station_id`/`station_key` are your PWSWeather Station ID and API Key — register a station at https://www.pwsweather.com, then find both on its station page. (The `station_key` name is kept from the Weather Underground publisher's config so the two files stay comparable; PWSWeather's own name for it is "API Key".) `check_interval_seconds` must be at least 10 — `config.py` refuses to start the daemon otherwise. Unlike the poller's 360-second minimum (a real upstream-API rate-limiting concern), this is just a sanity floor: checking the data file is a cheap local file read, not a network call, so it can safely run far more often than the poller itself ever writes a new reading — a check simply finds nothing new most of the time.

## Installing it

Install it (Ubuntu 26 Server or any systemd-based Debian/Ubuntu host):

```
sudo bash daemons/publishers/pwsweather/installer/install.sh
```

This creates an unprivileged `sensecap` system account, deploys `daemons/include` and `daemons/publishers/pwsweather` to `/opt/sensecap-weather`, prompts for your PWSWeather Station ID / API Key / check interval, writes `pwsweather_publisher.ini`, and installs + starts a systemd service (`sensecap-pwsweather-publisher`). If the SenseCAP Poller is already installed on this host, its shared resources (the `sensecap` account, `/opt/sensecap-weather`, `/etc/sensecap-weather`, `/var/log/sensecap-weather`) are reused rather than duplicated — see "Sharing a host with the poller" below. Run `sudo bash daemons/publishers/pwsweather/installer/uninstall.sh` to remove all of that again (see the comment header in each script for the full list of options, including non-interactive flags for scripted installs).

## Running from the command line

`publisher.py` can also be run directly with `python3`, without installing — for local development, for a one-off test of your PWSWeather credentials before committing to a full install, or on a platform the installer doesn't target (e.g. macOS: nothing in `publisher.py` itself is Linux-specific, it's pure standard library):

```
SENSECAP_PWSWEATHER_PUBLISHER_CONFIG=/path/to/pwsweather_publisher.ini \
SENSECAP_PWSWEATHER_PUBLISHER_LOG_DIR=/tmp/sensecap-pwsweather-publisher-log \
SENSECAP_PWSWEATHER_PUBLISHER_STATUS_DIR=/tmp/sensecap-pwsweather-publisher-status \
python3 daemons/publishers/pwsweather/src/publisher.py
```

Environment variables `publisher.py` (and `status_report.py`, which reads back what it wrote) consult:

| Variable | Purpose | Default | Required for an un-installed run? |
|---|---|---|---|
| `SENSECAP_PWSWEATHER_PUBLISHER_CONFIG` | Path to `pwsweather_publisher.ini` (see "Configuration" above) | `/etc/sensecap-weather/pwsweather_publisher.ini` | Yes, unless you happen to have valid credentials at that exact path already |
| `SENSECAP_PWSWEATHER_PUBLISHER_LOG_DIR` | Directory `sensecap-pwsweather-publisher.log` (and its daily-rotated siblings) are written to | `/var/log/sensecap-weather` | Yes — same reasoning as the poller's equivalent variable: `/var/log` isn't writable by an unprivileged account on Ubuntu *or* macOS, so a non-root, non-installed run needs to point somewhere it can actually write; the directory is created automatically if missing |
| `SENSECAP_PWSWEATHER_PUBLISHER_STATUS_DIR` | Directory `sensecap-pwsweather-publisher.status.json`, `sensecap-pwsweather-publisher.published.json` (the last-published-reading marker — see "What it watches" below), *and* `sensecap-pwsweather-publisher.dailyrain.json` (the daily-rain running total — see "Unit conversion" below) are written to | `/var/tmp` | No — `/var/tmp` is world-writable on both platforms, so overriding this is only for convenience (e.g. keeping a local run's files together in one scratch directory), not a requirement |

None of the three has any effect on an *installed* run — the systemd unit (`sensecap-pwsweather-publisher.service`) sets `SENSECAP_PWSWEATHER_PUBLISHER_CONFIG` itself and never sets the other two, so an installed publisher always uses the real `/var/log/sensecap-weather` and `/var/tmp`, which `install.sh` has already made writable by the `sensecap` account.

There is deliberately **no** environment variable to override the data file this daemon watches — unlike the three variables above, `/var/tmp/SenseCAP.data` is a fixed path shared with the poller (see "What it watches" below and `publisher.py`'s `DATA_FILE_PATH`), so the contract between the two daemons can't drift apart via a local override on just one side. A local test run without a real poller running needs an actual file at that path (e.g. run the poller against the same host, or drop a hand-written file of that shape into `/var/tmp/SenseCAP.data` yourself).

Command-line arguments:

| Argument | Effect |
|---|---|
| `--once` | Check the data file exactly one time and exit, instead of looping forever. Useful for verifying credentials/connectivity without waiting out a full check interval. Not used by the systemd unit. |

## Controlling the daemon

Once installed, `daemons/publishers/pwsweather/scripts/`'s four control scripts wrap the systemd service, identically to the poller's own scripts:

- `pwsweather-publisher-start.sh` / `pwsweather-publisher-stop.sh` / `pwsweather-publisher-restart.sh` — thin `systemctl start|stop|restart sensecap-pwsweather-publisher` wrappers. Stopping sends `SIGTERM`, which `publisher.py` catches to shut down promptly rather than waiting out the rest of the current check interval.
- `pwsweather-publisher-status.sh` — prints both `systemctl status` and the daemon's own recorded metrics (last started, last error + detail, HTTP request counts, time since the last successful/failed publish attempt, and the full paths to the daemon executable, its active log file and its `.ini` config file), the latter via `status_report.py` reading `/var/tmp/sensecap-pwsweather-publisher.status.json` directly.

## What it watches

This daemon only *reads* `/var/tmp/SenseCAP.data` (see [the poller's README](../../poller/README.md#output-data-file) for its shape) — it never writes or deletes that file, since it belongs to the poller. Each check compares the file's `timestamp_ms` against the timestamp of the reading it last successfully published (persisted to `/var/tmp/sensecap-pwsweather-publisher.published.json` so a restart doesn't immediately re-publish a reading already sent):

- **New reading** (different `timestamp_ms`): convert it (see "Unit conversion" below) and publish it to PWSWeather.
- **Unchanged reading**, or the file is missing/unreadable: skip this check, try again next interval.
- **Publish failure** (network error, or PWSWeather rejects the upload): log it and leave the last-published marker untouched, so the same reading is retried on the next check rather than being silently dropped.

## Unit conversion

`unit_conversion.py`'s `MEASUREMENT_TO_PWS_FIELD` maps each SenseCAP `measurement_id` this daemon knows how to publish to a PWS Upload Protocol field and a converter function:

| SenseCAP measurement | SenseCAP unit | PWS field | PWS unit |
|---|---|---|---|
| Air Temperature (`4097`) | °C | `tempf` | °F |
| Air Humidity (`4098`) | % | `humidity` | % |
| Barometric Pressure (`4101`) | Pa | `baromin` | inHg |
| Wind Direction (`4104`) | ° | `winddir` | ° |
| Wind Speed (`4105`) | m/s | `windspeedmph` | mph |
| Rainfall, hourly (`4113`) | mm | `rainin` | in |
| UV Index (`4190`) | (index) | `UV` | (index) |
| Peak Wind Gust (`4191`) | m/s | `windgustmph` | mph |

A measurement missing from this table (Light Intensity, most notably — Lux has no reliable fixed conversion to PWS's `solarradiation`, which is W/m²) is simply left out of the upload rather than published with a guessed value, matching this codebase's existing degrade-by-omission approach elsewhere (e.g. the Air Quality tile omitting itself rather than showing fabricated data when the station has no registered position). A reading missing an individual measurement this cycle (SenseCAP didn't report it) is handled the same way — only the fields with real values get published.

**`dewptf` and `dailyrainin` are the two exceptions to the "one row, one measurement" table above** — neither can be produced by a stateless per-value converter:

- `dewptf`: rather than relaying SenseCAP's own Dew Point Temperature measurement (`4202`), `unit_conversion.dewpoint_fahrenheit()` computes it directly from Air Temperature (`4097`) and Air Humidity (`4098`) using the Magnus-Tetens approximation — the standard formula for deriving dew point from temperature/humidity when it isn't measured directly. This keeps the figure independent of whatever SenseCAP's own pipeline does internally, and degrades the same way as everything else here: if either input is missing this cycle (or humidity is zero, which the formula can't handle), `dewptf` is simply omitted from that upload.
- `dailyrainin`: SenseCAP's Rain Accumulation measurement (`4213`, mm) is a running total *since the station was last reset* — it does not reset itself at local midnight the way PWS's `dailyrainin` ("rain since local midnight") is defined to. Relaying it straight through would overstate `dailyrainin` more and more the longer the station goes between resets. Instead, `daily_rain_tracker.DailyRainTracker` watches the raw counter across checks and sums only the increments that fall within the current local calendar day (local system time, same convention `daemon_logging.py` uses for log rotation), resetting its running total at each local-midnight rollover. It also copes with the station's own counter being reset independently mid-day (a reboot or manual reset shows up as the raw value dropping without a day rollover) by counting the whole post-reset reading as new rain rather than losing it, and the total it hands back is always clamped to be non-negative. This state — today's running total, the local day it belongs to, and the last raw counter value seen — is persisted to `sensecap-pwsweather-publisher.dailyrain.json` (see the `SENSECAP_PWSWEATHER_PUBLISHER_STATUS_DIR` table above) after every update, so a restart (a reboot, or re-running `install.sh` to deploy a code update) resumes today's total exactly where it left off rather than losing partial credit for rain that already fell today. Only `uninstall.sh` deletes this file — `install.sh` never touches `/var/tmp`.

## How it differs from the Weather Underground publisher

- **Endpoint:** `https://www.pwsweather.com/pwsupdate/pwsupdate.php` (`config.DEFAULT_HOST`).
- **Credentials:** the PWSWeather Station ID and API Key, sent as `ID`/`PASSWORD` like Weather Underground's. `http_client.redact_url` masks `PASSWORD` in every logged URL.
- **Response:** PWSWeather sends no `success` confirmation. An HTTP 200 counts as accepted unless a body line starts with `ERROR` (a bad station ID/API key) or contains `invalid` (a rejected upload) — see `pwsweather_client.response_rejection()`.

PWSWeather publishes no formal API specification. The endpoint and the response rules above follow WeeWX's PWSWeather uploader (`weewx/restx.py`'s `StdPWSWeather`/`AmbientThread`), the most widely deployed client of this API. They haven't been verified against a live PWSWeather station from this repo — run `publisher.py --once` against yours (see "Running from the command line") and check the log before relying on it.

## Sharing a host with the poller

`/opt/sensecap-weather`, `/etc/sensecap-weather`, and `/var/log/sensecap-weather` are host-wide, shared by every daemon in `daemons/` (daemons/REQUIREMENTS.md's log/config directories are "well known," not per-daemon — see [`../../README.md`](../../README.md)), and this daemon's installer defaults to the same `sensecap` service account the poller's installer uses. Installing both on the same host is expected and safe: whichever installer runs re-syncs the same `daemons/` tree and reuses the shared account/directories rather than creating a second, conflicting copy. `uninstall.sh` is the corresponding careful half of that: it only ever deletes this daemon's *own* files (its code subtree, `pwsweather_publisher.ini`, its own log/status/state files) unconditionally; the shared account and directories are only removed entirely if no other `sensecap-*.service` systemd unit is still installed — otherwise a still-installed poller would be left without its config, logs, or service account out from under it.
