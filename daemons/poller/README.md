# SenseCAP Weather Poller Daemon

The purpose of the SenseCAP Poller is to periodically poll the SenseCAP portal for data applicable to a configurable Application ID and EUI, and to write the data to a file for consumption by other daemons.

See [REQUIREMENTS.md](REQUIREMENTS.md) for the formal requirements this implementation satisfies, and the common [daemons requirements](../REQUIREMENTS.md) for what it shares with every other daemon in this repo (logging, status reporting, install/uninstall, etc.).

## Layout

- `src/` — the daemon itself:
  - `poller.py` — entry point and poll loop (scheduling, signal handling, the data file writer).
  - `config.py` — loads/validates `poller.ini` (see "Configuration" below).
  - `sensecap_client.py` — builds and sends the `view_latest_telemetry_data` request, and finds the newest reading timestamp in the response. Mirrors `apache/cgi-bin/_common.py`'s approach to talking to SenseCAP (same auth scheme, same endpoint), reimplemented rather than shared, since the Apache CGI scripts and this daemon are independent runtime targets.
  - `status_report.py` — reads the persisted status file and prints a human-readable report; used by `poller-status.sh`.
- `scripts/` — `poller-start.sh` / `poller-stop.sh` / `poller-restart.sh` / `poller-status.sh`, the control scripts (see "Controlling the daemon" below). Kept separate from `src/` since these aren't part of the daemon process itself — they're operator-facing entry points that call into it.
- `installer/` — install/uninstall scripts and the templates they use:
  - `install.sh` / `uninstall.sh`
  - `config.ini.example` — template `poller.ini`.
  - `sensecap-poller.service` — systemd unit template (placeholders substituted by `install.sh`).

Shared code used by this daemon (and, eventually, other daemons in this repo) lives in [`../include/src`](../include/src) — `daemon_logging.py` (daily-rotating log files), `daemon_status.py` (the persisted status JSON + report formatting), and `http_client.py` (send-and-log-and-track one HTTP request). `poller.py` and `status_report.py` add that directory to `sys.path` relative to their own location, so the `daemons/` tree needs to be deployed as a whole (which `install.sh` does) rather than `poller/` copied out on its own.

No third-party packages are required — everything uses the Python 3 standard library, matching the rest of this repo.

## Configuration

`poller.ini` (installed at `/etc/sensecap-weather/poller.ini`; override the path for local runs with the `SENSECAP_POLLER_CONFIG` environment variable):

```ini
[sensecap]
api_id = YOUR_API_ID
api_key = YOUR_ACCESS_API_KEY
host = https://sensecap.seeed.cc/openapi
device_eui = YOUR_DEVICE_EUI

[poller]
poll_interval_seconds = 360
```

`poll_interval_seconds` must be at least 360 (6 minutes) — `config.py` refuses to start the daemon otherwise, and the installer's prompt enforces the same minimum.

## Installing it

Install it (Ubuntu 26 Server or any systemd-based Debian/Ubuntu host):

```
sudo bash daemons/poller/installer/install.sh
```

This creates an unprivileged `sensecap` system account, deploys `daemons/include` and `daemons/poller` to `/opt/sensecap-weather`, prompts for your Device EUI / API ID / API Key / polling interval, writes `poller.ini`, and installs + starts a systemd service (`sensecap-poller`). Run `sudo bash daemons/poller/installer/uninstall.sh` to remove all of that again (see the comment header in each script for the full list of options, including non-interactive flags for scripted installs).

## Running from the command line

`poller.py` can also be run directly with `python3`, without installing — for local development, for a one-off test of your credentials/connectivity before committing to a full install, or on a platform the installer doesn't target (e.g. macOS: nothing in `poller.py` itself is Linux-specific, it's pure standard library):

```
SENSECAP_POLLER_CONFIG=/path/to/poller.ini \
SENSECAP_POLLER_LOG_DIR=/tmp/sensecap-poller-log \
SENSECAP_POLLER_STATUS_DIR=/tmp/sensecap-poller-status \
python3 daemons/poller/src/poller.py
```

Environment variables `poller.py` (and `status_report.py`, which reads back what it wrote) consult:

| Variable | Purpose | Default | Required for an un-installed run? |
|---|---|---|---|
| `SENSECAP_POLLER_CONFIG` | Path to `poller.ini` (see "Configuration" above) | `/etc/sensecap-weather/poller.ini` | Yes, unless you happen to have valid credentials at that exact path already |
| `SENSECAP_POLLER_LOG_DIR` | Directory `sensecap-poller.log` (and its daily-rotated siblings) are written to | `/var/log/sensecap-weather` | Yes — `/var/log` isn't writable by an unprivileged account on Ubuntu *or* macOS, so a non-root, non-installed run needs to point somewhere it can actually write; the directory is created automatically if missing |
| `SENSECAP_POLLER_STATUS_DIR` | Directory `sensecap-poller.status.json` is written to | `/var/tmp` | No — `/var/tmp` is world-writable on both platforms, so overriding this is only for convenience (e.g. keeping a local run's files together in one scratch directory), not a requirement |

None of the three has any effect on an *installed* run — the systemd unit (`sensecap-poller.service`) sets `SENSECAP_POLLER_CONFIG` itself and never sets the other two, so an installed poller always uses the real `/var/log/sensecap-weather` and `/var/tmp`, which `install.sh` has already made writable by the `sensecap` account.

Command-line arguments:

| Argument | Effect |
|---|---|
| `--once` | Poll exactly one time and exit, instead of looping forever. Useful for verifying credentials/connectivity without waiting out a full poll interval. Not used by the systemd unit. |

## Controlling the daemon

Once installed, `daemons/poller/scripts/`'s four control scripts wrap the systemd service:

- `poller-start.sh` / `poller-stop.sh` / `poller-restart.sh` — thin `systemctl start|stop|restart sensecap-poller` wrappers. Stopping sends `SIGTERM`, which `poller.py` catches to shut down promptly rather than waiting out the rest of the current poll interval.
- `poller-status.sh` — prints both `systemctl status` (is the process running right now) and the daemon's own recorded metrics (last started, last error + detail, HTTP request counts, time since the last successful/failed request, and the full paths to the daemon executable, its active log file and its `.ini` config file), the latter via `status_report.py` reading `/var/tmp/sensecap-poller.status.json` directly — so it still reports something useful even if the service isn't currently running.

You can also use `systemctl`/`journalctl` directly (`systemctl status sensecap-poller`, `journalctl -u sensecap-poller -f`) — the control scripts don't replace that, they just also surface the metrics `daemons/REQUIREMENTS.md` asks for that systemd itself has no notion of.

## Output data file

Every poll that finds a *new* reading (see "Scheduling" below) writes `/var/tmp/SenseCAP.data`, world-readable, as a JSON document:

```json
{
  "device_eui": "2CF7F1C0XXXXXXXX",
  "timestamp": "2026-08-17T12:00:00.000Z",
  "timestamp_ms": 1786968000000,
  "polled_at": "2026-08-17T12:00:03Z",
  "station_status": {
    "online": true,
    "battery_low": false,
    "battery_percent": 100,
    "report_interval_minutes": 5
  },
  "data": [ /* SenseCAP's own "data" array, verbatim */ ]
}
```

`timestamp`/`timestamp_ms` is the newest data-point timestamp SenseCAP returned (the same value the poller itself uses to detect an unchanged reading and to schedule the next poll — see below); `polled_at` is when this poller actually made the request. `data` is passed through unmodified from SenseCAP's response, so any other daemon reading this file gets the full, un-reinterpreted set of channels/measurements for the device.

`station_status` is the station's own health as of this poll, from a second request each time a new reading is written: SenseCAP's `view_device_running_status` (`POST`, `{"device_euis": [...]}`), reduced to whether SenseCAP considers it online, whether the battery is low, the battery percentage, and the station's report interval in minutes (`null` when unknown). The [ntfy notifier](../notifier/README.md) uses it for its low-battery alert. The field is optional: if that request fails, the poller logs a WARNING and writes the reading without it.

The file is written atomically (temp file + rename) so a concurrent reader never sees a partial write.

## Scheduling

Each poll attempt schedules the next one per `REQUIREMENTS.md` points 9-12:

- **New reading**: write the file; next poll = *that reading's timestamp* + the polling interval (so the poller tracks SenseCAP's own update cadence, rather than drifting relative to it).
- **Unchanged reading** (same timestamp as last time): don't rewrite the file; next poll = now + the polling interval.
- **Error** (network failure, non-2xx status, unparseable body): next poll = now + the polling interval.

On startup, the poller reads any existing `/var/tmp/SenseCAP.data` to recover the last-known reading timestamp, so a restart doesn't cause it to immediately re-write data it already wrote before the restart.
