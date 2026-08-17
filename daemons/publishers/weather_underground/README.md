# SenseCAP Weather Underground Publisher

The purpose of the SenseCAP Weather Underground Publisher is to consume data from the file produced by the [SenseCAP Poller](../../poller/) and publish it to Weather Underground using the [PWS Upload Protocol](https://support.weather.com/s/article/PWS-Upload-Protocol?language=en_US).

See [REQUIREMENTS.md](REQUIREMENTS.md) for the formal requirements this implementation satisfies, and the common [daemons requirements](../../REQUIREMENTS.md) for what it shares with every other daemon in this repo (logging, status reporting, install/uninstall, etc.).

## Layout

- `src/` — the daemon itself:
  - `publisher.py` — entry point and check loop (data-file watching, signal handling, the last-published marker).
  - `config.py` — loads/validates `wu_publisher.ini` (see "Configuration" below).
  - `unit_conversion.py` — converts each SenseCAP measurement in a polled reading to the PWS Upload Protocol field/unit it corresponds to (see "Unit conversion" below).
  - `wunderground_client.py` — builds and sends the PWS upload request, and interprets Weather Underground's response.
  - `status_report.py` — reads the persisted status file and prints a human-readable report; used by `wu-publisher-status.sh`.
- `scripts/` — `wu-publisher-start.sh` / `wu-publisher-stop.sh` / `wu-publisher-restart.sh` / `wu-publisher-status.sh`, the control scripts (see "Controlling the daemon" below).
- `installer/` — install/uninstall scripts and the templates they use:
  - `install.sh` / `uninstall.sh`
  - `config.ini.example` — template `wu_publisher.ini`.
  - `sensecap-wu-publisher.service` — systemd unit template (placeholders substituted by `install.sh`).

Shared code used by this daemon (and the SenseCAP Poller) lives in [`../../include/src`](../../include/src) — `daemon_logging.py` (daily-rotating log files), `daemon_status.py` (the persisted status JSON + report formatting), and `http_client.py` (send-and-log-and-track one HTTP request, used here for the PWS upload the same way the poller uses it for its SenseCAP call). `publisher.py` and `status_report.py` add that directory to `sys.path` relative to their own location, so the `daemons/` tree needs to be deployed as a whole (which `install.sh` does), same as the poller.

No third-party packages are required — everything uses the Python 3 standard library.

## Configuration

`wu_publisher.ini` (installed at `/etc/sensecap-weather/wu_publisher.ini` — the same shared config root the poller's `poller.ini` lives in, just a different file; override the path for local runs with the `SENSECAP_WU_PUBLISHER_CONFIG` environment variable):

```ini
[weather_underground]
station_id = YOUR_STATION_ID
station_key = YOUR_STATION_KEY
host = https://weatherstation.wunderground.com/weatherstation/updateweatherstation.php

[publisher]
check_interval_seconds = 60
```

`station_id`/`station_key` come from your Weather Underground PWS dashboard (register a station, then see its Station ID/Station Key under https://www.wunderground.com/member/devices). `check_interval_seconds` must be at least 10 — `config.py` refuses to start the daemon otherwise. Unlike the poller's 360-second minimum (a real upstream-API rate-limiting concern), this is just a sanity floor: checking the data file is a cheap local file read, not a network call, so it can safely run far more often than the poller itself ever writes a new reading — a check simply finds nothing new most of the time.

## Running it

Install it (Ubuntu 26 Server or any systemd-based Debian/Ubuntu host):

```
sudo bash daemons/publishers/weather_underground/installer/install.sh
```

This creates an unprivileged `sensecap` system account, deploys `daemons/include` and `daemons/publishers/weather_underground` to `/opt/sensecap-weather`, prompts for your Weather Underground Station ID / Station Key / check interval, writes `wu_publisher.ini`, and installs + starts a systemd service (`sensecap-wu-publisher`). If the SenseCAP Poller is already installed on this host, its shared resources (the `sensecap` account, `/opt/sensecap-weather`, `/etc/sensecap-weather`, `/var/log/sensecap-weather`) are reused rather than duplicated — see "Sharing a host with the poller" below. Run `sudo bash daemons/publishers/weather_underground/installer/uninstall.sh` to remove all of that again (see the comment header in each script for the full list of options, including non-interactive flags for scripted installs).

Run it in the foreground without installing (e.g. for local development, or on macOS — nothing in `publisher.py` itself is Linux-specific, it's pure standard library), from a checkout of this repo:

```
SENSECAP_WU_PUBLISHER_CONFIG=/path/to/wu_publisher.ini \
SENSECAP_WU_PUBLISHER_LOG_DIR=/tmp/sensecap-wu-publisher-log \
SENSECAP_WU_PUBLISHER_STATUS_DIR=/tmp/sensecap-wu-publisher-status \
python3 daemons/publishers/weather_underground/src/publisher.py
```

Same reasoning as the poller's equivalent env vars: `SENSECAP_WU_PUBLISHER_LOG_DIR` is required for any non-root/non-installed run (the default, `/var/log/sensecap-weather`, is only writable once `install.sh` has created and `chown`ed it as root); `SENSECAP_WU_PUBLISHER_STATUS_DIR` defaults to the world-writable `/var/tmp`, so overriding it isn't required, just convenient for keeping a local run's files together. There's no equivalent override for the data file it watches — `/var/tmp/SenseCAP.data` is a fixed path shared with the poller (see "What it watches" below), so a local test run needs an actual file there (e.g. run the poller against the same `/var/tmp`, or drop a hand-written file in that shape).

Add `--once` to check the data file exactly one time and exit, instead of looping forever — useful for verifying credentials/connectivity without waiting out a full check interval.

## Controlling the daemon

Once installed, `daemons/publishers/weather_underground/scripts/`'s four control scripts wrap the systemd service, identically to the poller's own scripts:

- `wu-publisher-start.sh` / `wu-publisher-stop.sh` / `wu-publisher-restart.sh` — thin `systemctl start|stop|restart sensecap-wu-publisher` wrappers. Stopping sends `SIGTERM`, which `publisher.py` catches to shut down promptly rather than waiting out the rest of the current check interval.
- `wu-publisher-status.sh` — prints both `systemctl status` and the daemon's own recorded metrics (last started, last error + detail, HTTP request counts, time since the last successful/failed publish attempt), the latter via `status_report.py` reading `/var/tmp/sensecap-wu-publisher.status.json` directly.

## What it watches

This daemon only *reads* `/var/tmp/SenseCAP.data` (see [the poller's README](../../poller/README.md#output-data-file) for its shape) — it never writes or deletes that file, since it belongs to the poller. Each check compares the file's `timestamp_ms` against the timestamp of the reading it last successfully published (persisted to `/var/tmp/sensecap-wu-publisher.published.json` so a restart doesn't immediately re-publish a reading already sent):

- **New reading** (different `timestamp_ms`): convert it (see "Unit conversion" below) and publish it to Weather Underground.
- **Unchanged reading**, or the file is missing/unreadable: skip this check, try again next interval.
- **Publish failure** (network error, or Weather Underground rejects the upload): log it and leave the last-published marker untouched, so the same reading is retried on the next check rather than being silently dropped.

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
| Dew Point Temperature (`4202`) | °C | `dewptf` | °F |
| Rain Accumulation (`4213`) | mm | `dailyrainin` | in |

A measurement missing from this table (Light Intensity, most notably — Lux has no reliable fixed conversion to PWS's `solarradiation`, which is W/m²) is simply left out of the upload rather than published with a guessed value, matching this codebase's existing degrade-by-omission approach elsewhere (e.g. the Air Quality tile omitting itself rather than showing fabricated data when the station has no registered position). A reading missing an individual measurement this cycle (SenseCAP didn't report it) is handled the same way — only the fields with real values get published.

## Sharing a host with the poller

`/opt/sensecap-weather`, `/etc/sensecap-weather`, and `/var/log/sensecap-weather` are host-wide, shared by every daemon in `daemons/` (daemons/REQUIREMENTS.md's log/config directories are "well known," not per-daemon — see [`../../README.md`](../../README.md)), and this daemon's installer defaults to the same `sensecap` service account the poller's installer uses. Installing both on the same host is expected and safe: whichever installer runs re-syncs the same `daemons/` tree and reuses the shared account/directories rather than creating a second, conflicting copy. `uninstall.sh` is the corresponding careful half of that: it only ever deletes this daemon's *own* files (its code subtree, `wu_publisher.ini`, its own log/status/state files) unconditionally; the shared account and directories are only removed entirely if no other `sensecap-*.service` systemd unit is still installed — otherwise a still-installed poller would be left without its config, logs, or service account out from under it.
