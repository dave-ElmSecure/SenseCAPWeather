# SenseCAP CWOP Publisher

The purpose of the SenseCAP CWOP Publisher is to consume data from the file produced by the [SenseCAP Poller](../../poller/) and publish it to the [Citizen Weather Observer Program](http://www.wxqa.com/) over APRS-IS, the same way the [`weather_underground`](../weather_underground/) publisher does for Weather Underground.

See [REQUIREMENTS.md](REQUIREMENTS.md) for the formal requirements this implementation satisfies, and the common [daemons requirements](../../REQUIREMENTS.md) for what it shares with every other daemon in this repo (logging, status reporting, install/uninstall, etc.).

## Layout

- `src/` — the daemon itself:
  - `publisher.py` — entry point and check loop (data-file watching, signal handling, the last-published marker).
  - `config.py` — loads/validates `cwop_publisher.ini` (see "Configuration" below); also has `calc_passcode()`, the standard APRS-IS passcode algorithm, exposed via `publisher.py --calc-passcode CALLSIGN`.
  - `unit_conversion.py` — converts each SenseCAP measurement in a polled reading to the internal field it corresponds to (see "Unit conversion" below).
  - `aprs_client.py` — builds and sends the APRS weather report over a raw APRS-IS TCP connection (see "Publishing protocol" below).
  - `status_report.py` — reads the persisted status file and prints a human-readable report; used by `cwop-publisher-status.sh`.
- `scripts/` — `cwop-publisher-start.sh` / `cwop-publisher-stop.sh` / `cwop-publisher-restart.sh` / `cwop-publisher-status.sh`, the control scripts (see "Controlling the daemon" below).
- `installer/` — install/uninstall scripts and the templates they use:
  - `install.sh` / `uninstall.sh`
  - `config.ini.example` — template `cwop_publisher.ini`.
  - `sensecap-cwop-publisher.service` — systemd unit template (placeholders substituted by `install.sh`).

Shared code used by this daemon (and every other daemon in this repo) lives in [`../../include/src`](../../include/src) — `daemon_logging.py` (daily-rotating log files) and `daemon_status.py` (the persisted status JSON + report formatting). Unlike the poller and the WU publisher, this daemon does **not** use `../../include/src/http_client.py` — that helper is built around `urllib.request.Request`, which has no meaning for the raw TCP socket APRS-IS uses instead of HTTP; `aprs_client.py` implements its own send-and-log-and-track logic directly, following the same SUCCESS/FAILURE/ERROR vocabulary and status-tracker bookkeeping. `publisher.py` and `status_report.py` add `../../include/src` to `sys.path` relative to their own location, so the `daemons/` tree needs to be deployed as a whole (which `install.sh` does), same as the other daemons.

No third-party packages are required — everything uses the Python 3 standard library.

## Configuration

`cwop_publisher.ini` (installed at `/etc/sensecap-weather/cwop_publisher.ini` — the same shared config root the poller and WU publisher use, just a different file; override the path for local runs with the `SENSECAP_CWOP_PUBLISHER_CONFIG` environment variable):

```ini
[cwop]
station_id = YOUR_STATION_ID
passcode = -1
latitude = 0.0
longitude = 0.0
host = cwop.aprs.net
port = 14580

[publisher]
check_interval_seconds = 60
```

`check_interval_seconds` must be at least 10 — `config.py` refuses to start the daemon otherwise. Same reasoning as the WU publisher's identical setting: checking the data file is a cheap local file read, not a network call, so it can run far more often than the poller itself ever writes a new reading.

### Station ID and passcode

CWOP accepts reports from two kinds of stations:

- **Non-ham station IDs** — register one for free at [wxqa.com](https://www.wxqa.com/) (a `CW`/`DW`/`EW`/`FW`-prefixed ID, e.g. `CW1234`). CWOP's own documented convention for these is to log in with passcode `-1` — there's no secret to configure, `-1` is the intended value, and `config.ini.example` defaults to it.
- **Amateur-radio callsigns** — if `station_id` is a real FCC callsign, APRS-IS expects the standard APRS-IS passcode computed from it (the same widely-published checksum algorithm every APRS client uses — `config.calc_passcode()`), not `-1`. Compute yours with:
  ```
  python3 daemons/publishers/cwop/src/publisher.py --calc-passcode YOURCALL
  ```

Either way, a station whose passcode doesn't check out still connects and its reports still get sent — the APRS-IS server just marks the login "unverified" in its response, which `aprs_client.publish` logs as a WARNING (see "Publishing protocol" below) rather than treating it as a failure.

### Station position

Unlike Weather Underground (which looks a station's location up server-side from its registered `station_id`), every APRS weather report carries its position (`latitude`/`longitude`) inline — see "Publishing protocol" below — so this daemon needs it locally, in config. This daemon has no independent access to SenseCAP's own device-position API the way the Apache/iOS/macOS platforms do (per `daemons/README.md`, a publisher only ever reads the poller's shared data file — it isn't a SenseCAP API client itself), so fill in `latitude`/`longitude` here to match wherever you registered this same physical station's position on CWOP's own site.

## Installing it

Install it (Ubuntu 26 Server or any systemd-based Debian/Ubuntu host):

```
sudo bash daemons/publishers/cwop/installer/install.sh
```

This creates an unprivileged `sensecap` system account, deploys `daemons/include` and `daemons/publishers/cwop` to `/opt/sensecap-weather`, prompts for your CWOP station ID / passcode / latitude / longitude / check interval, writes `cwop_publisher.ini`, and installs + starts a systemd service (`sensecap-cwop-publisher`). If the SenseCAP Poller and/or the WU publisher are already installed on this host, their shared resources (the `sensecap` account, `/opt/sensecap-weather`, `/etc/sensecap-weather`, `/var/log/sensecap-weather`) are reused rather than duplicated — see "Sharing a host with other daemons" below. Run `sudo bash daemons/publishers/cwop/installer/uninstall.sh` to remove all of that again (see the comment header in each script for the full list of options, including non-interactive flags for scripted installs).

## Running from the command line

`publisher.py` can also be run directly with `python3`, without installing — for local development, for a one-off test of your CWOP station details before committing to a full install, or on a platform the installer doesn't target (e.g. macOS: nothing in `publisher.py` itself is Linux-specific, it's pure standard library):

```
SENSECAP_CWOP_PUBLISHER_CONFIG=/path/to/cwop_publisher.ini \
SENSECAP_CWOP_PUBLISHER_LOG_DIR=/tmp/sensecap-cwop-publisher-log \
SENSECAP_CWOP_PUBLISHER_STATUS_DIR=/tmp/sensecap-cwop-publisher-status \
python3 daemons/publishers/cwop/src/publisher.py
```

Environment variables `publisher.py` (and `status_report.py`, which reads back what it wrote) consult:

| Variable | Purpose | Default | Required for an un-installed run? |
|---|---|---|---|
| `SENSECAP_CWOP_PUBLISHER_CONFIG` | Path to `cwop_publisher.ini` (see "Configuration" above) | `/etc/sensecap-weather/cwop_publisher.ini` | Yes, unless you happen to have valid station details at that exact path already |
| `SENSECAP_CWOP_PUBLISHER_LOG_DIR` | Directory `sensecap-cwop-publisher.log` (and its daily-rotated siblings) are written to | `/var/log/sensecap-weather` | Yes — same reasoning as every other daemon's equivalent variable: `/var/log` isn't writable by an unprivileged account on Ubuntu *or* macOS, so a non-root, non-installed run needs to point somewhere it can actually write; the directory is created automatically if missing |
| `SENSECAP_CWOP_PUBLISHER_STATUS_DIR` | Directory `sensecap-cwop-publisher.status.json` *and* `sensecap-cwop-publisher.published.json` (the last-published-reading marker — see "What it watches" below) are written to | `/var/tmp` | No — `/var/tmp` is world-writable on both platforms, so overriding this is only for convenience, not a requirement |

None of the three has any effect on an *installed* run — the systemd unit (`sensecap-cwop-publisher.service`) sets `SENSECAP_CWOP_PUBLISHER_CONFIG` itself and never sets the other two, so an installed publisher always uses the real `/var/log/sensecap-weather` and `/var/tmp`, which `install.sh` has already made writable by the `sensecap` account.

There is deliberately **no** environment variable to override the data file this daemon watches — unlike the three variables above, `/var/tmp/SenseCAP.data` is a fixed path shared with the poller (see "What it watches" below and `publisher.py`'s `DATA_FILE_PATH`), so the contract between the two daemons can't drift apart via a local override on just one side. A local test run without a real poller running needs an actual file at that path (e.g. run the poller against the same host, or drop a hand-written file of that shape into `/var/tmp/SenseCAP.data` yourself).

Command-line arguments:

| Argument | Effect |
|---|---|
| `--once` | Check the data file exactly one time and exit, instead of looping forever. Useful for verifying station details/connectivity without waiting out a full check interval. Not used by the systemd unit. |
| `--calc-passcode CALLSIGN` | Print the APRS-IS passcode for an amateur-radio callsign and exit immediately, without reading any config file or starting the daemon. See "Station ID and passcode" above. |

## Controlling the daemon

Once installed, `daemons/publishers/cwop/scripts/`'s four control scripts wrap the systemd service, identically to the poller's and WU publisher's own scripts:

- `cwop-publisher-start.sh` / `cwop-publisher-stop.sh` / `cwop-publisher-restart.sh` — thin `systemctl start|stop|restart sensecap-cwop-publisher` wrappers. Stopping sends `SIGTERM`, which `publisher.py` catches to shut down promptly rather than waiting out the rest of the current check interval.
- `cwop-publisher-status.sh` — prints both `systemctl status` and the daemon's own recorded metrics (last started, last error + detail, request counts, time since the last successful/failed publish attempt), the latter via `status_report.py` reading `/var/tmp/sensecap-cwop-publisher.status.json` directly.

## What it watches

This daemon only *reads* `/var/tmp/SenseCAP.data` (see [the poller's README](../../poller/README.md#output-data-file) for its shape) — it never writes or deletes that file, since it belongs to the poller. Each check compares the file's `timestamp_ms` against the timestamp of the reading it last successfully published (persisted to `/var/tmp/sensecap-cwop-publisher.published.json` so a restart doesn't immediately re-publish a reading already sent):

- **New reading** (different `timestamp_ms`): convert it (see "Unit conversion" below) and publish it to CWOP.
- **Unchanged reading**, or the file is missing/unreadable: skip this check, try again next interval.
- **Publish failure** (network error, or the APRS-IS connection/login/send sequence fails): log it and leave the last-published marker untouched, so the same reading is retried on the next check rather than being silently dropped.

## Publishing protocol

CWOP relays weather reports over **APRS-IS** — the APRS-over-TCP/IP network CWOP piggybacks on — rather than an HTTP endpoint the way Weather Underground's PWS Upload Protocol works. `aprs_client.py` speaks it directly over a plain TCP socket (`host`/`port` from config, default `cwop.aprs.net:14580` — CWOP's own recommended, round-robin ingest point):

1. Connect and read the server's one-line banner.
2. Send a login line: `user <station_id> pass <passcode> vers SenseCAP-CWOP-Publisher 1.0`.
3. Read the server's one-line login response (`# logresp <station_id> verified/unverified, server <name>`).
4. Send the weather report line itself — a single fixed-width text line built by `aprs_client.build_weather_packet()`, e.g.:
   ```
   CW1234>APRS,TCPIP*:@171200z4042.77N/07400.36W_270/007g012t072r000P048h55b10132.SenseCAP-CWOP-Publisher
   ```
   Breaking that down: `@171200z` is the reading's own UTC day/hour/minute (not "now" — same reasoning as the WU publisher's `dateutc`); `4042.77N/07400.36W` is the configured station position; `_` marks this as a weather report; `270/007` is wind direction/speed; then whichever of `g` (gust), `t` (temperature), `r` (rain, last hour), `P` (rain since local midnight), `h` (humidity), and `b` (barometric pressure) this reading actually has values for — each field is independently optional and simply omitted when missing, except the wind direction/speed pair, which uses APRS's own `.../...` placeholder if either half is missing (a parser reading the line expects that token in a fixed position). The trailing `.SenseCAP-CWOP-Publisher` identifies the software, conventional practice for APRS clients.
5. Close the connection.

Because CWOP is fire-and-forget for a client that's only *sending* (not relaying/receiving) traffic, there's no per-packet delivery confirmation the way Weather Underground's `"success"` response body gives — "the publish succeeded" here means the TCP connection, login, and packet send all completed without a transport-level error, not that CWOP's downstream analysis confirmed receipt of a well-formed report. An "unverified" login (see "Station ID and passcode" above) is still a successfully-sent report — it's logged as a WARNING, not raised as a failure.

## Unit conversion

`unit_conversion.py`'s `MEASUREMENT_TO_APRS_FIELD` maps each SenseCAP `measurement_id` this daemon knows how to publish to an internal field name and a converter function; `aprs_client.py` then formats those into the fixed-width APRS field their letter code needs:

| SenseCAP measurement | SenseCAP unit | APRS field | APRS unit |
|---|---|---|---|
| Air Temperature (`4097`) | °C | `t` | °F (whole degrees) |
| Air Humidity (`4098`) | % | `h` | % (`00` means 100%) |
| Barometric Pressure (`4101`) | Pa | `b` | tenths of hPa |
| Wind Direction (`4104`) | ° | (first half of the `dir/speed` pair) | ° |
| Wind Speed (`4105`) | m/s | (second half of the `dir/speed` pair) | mph |
| Rainfall, hourly (`4113`) | mm | `r` | hundredths of an inch |
| Peak Wind Gust (`4191`) | m/s | `g` | mph |
| Rain Accumulation (`4213`) | mm | `P` | hundredths of an inch |

A measurement missing from this table — Light Intensity (`4099`, no reliable Lux-to-W/m² ratio to convert with, same reasoning the WU publisher gives for the identical field) and UV Index (`4190`, which has no corresponding field in the APRS Weather Report format at all) — is simply left out of the report rather than published with a guessed value. There's also no APRS field for a trailing 24-hour rain total the way there is for the last hour or since-midnight, so that field is never emitted. A reading missing an individual measurement this cycle (SenseCAP didn't report it) is handled the same way — only the fields with real values get sent.

**`P` (rain since local midnight) is the one mapping worth a caveat**, matching the WU publisher's identical caveat for its `dailyrainin`: it's filled from SenseCAP's Rain Accumulation (`4213`) on a best-effort basis — SenseCAP documents that measurement as a running accumulation, not explicitly "since local midnight", but it's the closest available field.

Unlike the WU publisher, this daemon doesn't compute a derived dew point — the APRS Weather Report format has no dew-point field to put one in.

## Sharing a host with other daemons

`/opt/sensecap-weather`, `/etc/sensecap-weather`, and `/var/log/sensecap-weather` are host-wide, shared by every daemon in `daemons/` (daemons/REQUIREMENTS.md's log/config directories are "well known," not per-daemon — see [`../../README.md`](../../README.md)), and this daemon's installer defaults to the same `sensecap` service account the poller's and WU publisher's installers use. Installing all three on the same host is expected and safe: whichever installer runs re-syncs the same `daemons/` tree and reuses the shared account/directories rather than creating a second, conflicting copy. `uninstall.sh` is the corresponding careful half of that: it only ever deletes this daemon's *own* files (its code subtree, `cwop_publisher.ini`, its own log/status/state files) unconditionally; the shared account and directories are only removed entirely if no other `sensecap-*.service` systemd unit is still installed — otherwise a still-installed poller or WU publisher would be left without its config, logs, or service account out from under it.

# Checking If It Is Actually Working

After the CWOP Daemon posts its first data wat a minute of so and visit ```http://www.findu.com/cgi-bin/wx.cgi?call=YOUR_STATION_ID```

# How Does The CWOP Protocol Work

Well, finding definative answer to this is confusing at best.  The official APARS 1.0.1 spec is confusingly titled 1.0 and is located [here](https://www.aprs.org/doc/APRS101.PDF).

[This](https://github.com/wb2osz/aprsspec) GitHub repo claims that the spec on the APRS site is obsolete and vas at lease two additional versions of it: [v1.2b](https://github.com/wb2osz/aprsspec/blob/main/APRS12b.pdf) and [v1.2c](https://github.com/wb2osz/aprsspec/blob/main/APRS12c.pdf). So, get out your random number generator and pick one.  Regardless, the [GitHub repo](https://github.com/wb2osz/aprsspec) is full of great information.

When Claude wrote this code it seems to have used the [```official version```]((https://www.aprs.org/doc/APRS101.PDF) from the APRS site which I have stored locally [here](./protocol_docs/APRS101.pdf).

The formatting of the APRS packet is laid out in Chapter 12 of whatever spec you choose.  A sample of what this daemon sends is:

YOUR_STATION_ID>APRS,TCPIP*:@172342z5717.50N/13257.0E_154/005g007t078r000P000h54b09982.SenseCAP-CWOP-Publisher

Note that Lat is expressed as an 8 character field in ddmm.mm followed by N or S.  Fo the above lat would read as 57 degrees, 17 minutes 30 seconds North.  A likewise format is used for Longitude but its a 9 character sequence.

