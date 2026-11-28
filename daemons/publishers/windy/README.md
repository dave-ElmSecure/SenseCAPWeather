# SenseCAP Windy Publisher

The purpose of the SenseCAP Windy Publisher is to consume data from the file produced by the [SenseCAP Poller](../../poller/) and publish it to [Windy](https://www.windy.com)'s personal weather station network, using the Windy Stations API v2 observation upload (`GET https://stations.windy.com/api/v2/observation/update` — see the [API reference](https://stations.windy.com/api-reference)). It follows the same pattern as the [`weather_underground`](../weather_underground/) and [`pwsweather`](../pwsweather/) publishers.

See [REQUIREMENTS.md](REQUIREMENTS.md) for the formal requirements this implementation satisfies, and the common [daemons requirements](../../REQUIREMENTS.md) for what it shares with every other daemon in this repo (logging, status reporting, install/uninstall, etc.).

## Layout

- `src/` — the daemon itself:
  - `publisher.py` — entry point and check loop (data-file watching, signal handling, the last-published marker, Windy's rate and age limits).
  - `config.py` — loads/validates `windy_publisher.ini` (see "Configuration" below).
  - `unit_conversion.py` — maps each SenseCAP measurement in a polled reading to its Windy field (see "Unit conversion" below).
  - `windy_client.py` — builds and sends the upload request, and interprets Windy's response codes.
  - `status_report.py` — reads the persisted status file and prints a human-readable report; used by `windy-publisher-status.sh`.
- `scripts/` — `windy-publisher-start.sh` / `windy-publisher-stop.sh` / `windy-publisher-restart.sh` / `windy-publisher-status.sh`, thin `systemctl` wrappers plus the status report, identical to the other publishers' scripts.
- `installer/` — `install.sh` / `uninstall.sh`, `config.ini.example` (template `windy_publisher.ini`), and `sensecap-windy-publisher.service` (systemd unit template).

Shared code (`daemon_logging.py`, `daemon_status.py`, `http_client.py`) lives in [`../../include/src`](../../include/src), same as for every other daemon. No third-party packages are required.

## Configuration

`windy_publisher.ini` (installed at `/etc/sensecap-weather/windy_publisher.ini`; override the path for local runs with `SENSECAP_WINDY_PUBLISHER_CONFIG`):

```ini
[windy]
station_id = YOUR_STATION_ID
station_password = YOUR_STATION_PASSWORD
host = https://stations.windy.com/api/v2/observation/update

[publisher]
check_interval_seconds = 60
```

Add your station under My Stations at https://stations.windy.com. Its detail page shows the Station ID and the station password Windy generates for it. (That password is not your Windy account password or an API key.) `check_interval_seconds` (minimum 10) is how often the data file is checked; Windy's own upload limit is enforced separately (see "Rate and age limits").

## Installing and running

```
sudo bash daemons/publishers/windy/installer/install.sh
```

The installer works exactly like the Weather Underground publisher's. It reuses the shared `sensecap` account and the `/opt`, `/etc` and `/var/log/sensecap-weather` directories, then prompts for the Station ID, station password and check interval. Finally it installs and starts `sensecap-windy-publisher`. Non-interactive installs take `--station-id ID --station-password PW --check-interval N`. Undo it with `sudo bash daemons/publishers/windy/installer/uninstall.sh`. That removes this daemon's own files, and the shared account and directories only once no other `sensecap-*.service` is installed.

To run it in the foreground without installing:

```
SENSECAP_WINDY_PUBLISHER_CONFIG=/path/to/windy_publisher.ini \
SENSECAP_WINDY_PUBLISHER_LOG_DIR=/tmp/sensecap-windy-publisher-log \
python3 daemons/publishers/windy/src/publisher.py --once
```

`SENSECAP_WINDY_PUBLISHER_STATUS_DIR` (default `/var/tmp`) moves the status file and the last-published marker (`sensecap-windy-publisher.status.json` / `.published.json`). Like every publisher, it watches the fixed path `/var/tmp/SenseCAP.data`, which can't be overridden.

## Unit conversion

Windy also accepts Weather Underground's Imperial fields. This daemon sends Windy's native metric fields instead, and most of those are already in SenseCAP's own units, so values go through with no conversion loss:

| SenseCAP measurement | Windy field | Unit |
|---|---|---|
| Air Temperature (`4097`) | `temp` | °C |
| Air Humidity (`4098`) | `humidity` | % |
| Barometric Pressure (`4101`) | `pressure` | Pa |
| Wind Direction (`4104`) | `winddir` | ° |
| Wind Speed (`4105`) | `wind` | m/s |
| Rainfall, hourly (`4113`) | `precip` | mm over the last hour |
| UV Index (`4190`) | `uv` | (index) |
| Peak Wind Gust (`4191`) | `gust` | m/s |
| *(computed from 4097 + 4098)* | `dewpoint` | °C (Magnus-Tetens, as in the WU publisher) |

Each upload also carries `id` (the Station ID), `ts` (the reading's own time, in POSIX seconds) and `softwaretype`.

Some measurements are left out rather than guessed:
- Light Intensity (`4099`): Lux has no fixed conversion to W/m².
- Rain Accumulation (`4213`): Windy has no field for a since-reset total. `precip` is the last hour's rain, which `4113` already gives. So unlike the WU and PWSWeather publishers, this daemon needs no daily-rain tracker.

## Responses, rate and age limits

The station password goes in an `Authorization: Bearer` header, so it never appears in a logged URL. Windy's documented responses are handled as follows:

| Status | Meaning | What the daemon does |
|---|---|---|
| 200 | Accepted | Marks the reading published. Holds further uploads for 5 minutes. |
| 409 | Duplicate payload | Counts as published, since Windy already has it. `http_client` still logs the 409 as a FAILURE line. |
| 429 | Rate limit exceeded | Holds all uploads until the `retry_after` time Windy returns (or 5 minutes if it returns none). Retries the newest reading after that. |
| 400 / 401 | Bad or missing station password, or a payload that failed validation | Logs it and retries on the next check. |

- **Rate limit:** Windy accepts at most one upload every 5 minutes. The poller writes a new reading at most every 6 minutes, so this rarely holds anything back. The hold is kept in memory only. After a restart, an upload that lands inside the window gets a 429 back, and the daemon then waits until the `retry_after` time.
- **Age limit:** Windy rejects observations more than 2 hours old. A reading older than that is logged once and marked as handled, not sent, so a stopped poller doesn't produce a rejected request every check.

**Not yet tested against a live Windy station from this repo.** The endpoint, the parameters and the response codes above come from Windy's API reference page. Run `publisher.py --once` against your own station and check the log before relying on it.
