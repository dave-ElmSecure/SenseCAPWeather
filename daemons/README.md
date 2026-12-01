# SenseCAP Weather Daemons

This directory contains Ubuntu 26 daemons used to poll the SenseCAP portal and to push weather information to third-party weather aggregators (e.g. [Weather Underground](https://www.wunderground.com/)).

## Daemons

- [`poller/`](poller/README.md) — polls the SenseCAP portal on a schedule and writes the latest telemetry to `/var/tmp/SenseCAP.data` for other daemons on the host to read. Implemented.
- [`publishers/weather_underground/`](publishers/weather_underground/README.md) — watches `/var/tmp/SenseCAP.data` and publishes new readings to [Weather Underground](https://www.wunderground.com/) via the PWS Upload Protocol, rather than polling SenseCAP directly. Implemented.
- [`publishers/cwop/`](publishers/cwop/README.md) — also watches `/var/tmp/SenseCAP.data`, and publishes new readings to the [Citizen Weather Observer Program](http://www.wxqa.com/) over APRS-IS instead of HTTP. Implemented.
- [`publishers/pwsweather/`](publishers/pwsweather/README.md) — publishes new readings to [PWSWeather](https://www.pwsweather.com), which accepts the same upload format as Weather Underground; a copy of the WU publisher with PWSWeather's endpoint, credentials, and response rules. Implemented, not yet tested against a live station.
- [`publishers/windy/`](publishers/windy/README.md) — publishes new readings to [Windy](https://www.windy.com) via the Windy Stations API v2, in its native metric fields, keeping to Windy's one-upload-per-5-minutes limit. Implemented, not yet tested against a live station.

- [`publishers/weathercloud/`](publishers/weathercloud/README.md) — publishes new readings to [Weathercloud](https://weathercloud.net) via its device upload API, in tenths of metric units, keeping to Weathercloud's 10-minute minimum for free accounts. Implemented, not yet tested against a live station.
- [`publishers/openweathermap/`](publishers/openweathermap/README.md) — publishes new readings to [OpenWeatherMap](https://openweathermap.org/stations) via its Weather Stations API 3.0, registering the station on first run. Implemented, not yet tested against a live station.
- [`publishers/awekas/`](publishers/awekas/README.md) — publishes new readings to [AWEKAS](https://www.awekas.at) via its semicolon-separated upload format. Implemented, not yet tested against a live station.
- [`notifier/`](notifier/README.md) — not a publisher: watches the same file and sends a push notification through [ntfy](https://ntfy.sh) when the station stops reporting, goes offline, or its battery runs low. Implemented.

Further weather-aggregator pusher daemons (if any) would live alongside these under `publishers/`.

## Publisher status summary

`scripts/publishers-status.sh` prints one table covering every installed publisher. Each row shows a verdict (`OK`, `FAILING`, `STOPPED` or `NO DATA`), the systemd service state, how long ago the publisher last sent a reading, its last successful and failed requests, and its request counts. Each publisher's last error follows the table. It also shows when the poller last wrote `/var/tmp/SenseCAP.data`.

```
bash /opt/sensecap-weather/daemons/scripts/publishers-status.sh          # installed publishers only
bash /opt/sensecap-weather/daemons/scripts/publishers-status.sh --all    # include ones that aren't installed
```

It needs no sudo. It exits 0 when every installed publisher is OK, 1 when any isn't, and 2 when none is installed. A publisher counts as installed when its unit file is in `/etc/systemd/system`. It reads the same status files as each publisher's own `*-publisher-status.sh` (honouring their `SENSECAP_*_PUBLISHER_STATUS_DIR` overrides), which still gives the full report for one publisher. A new publisher must be added to `PUBLISHERS` in `scripts/publishers_status.py` to appear.

## Shared code

[`include/`](include/README.md) has logging (`daemon_logging.py`), status reporting (`daemon_status.py`), and a logged-HTTP-request helper (`http_client.py`) shared by every daemon above — see its README for details.

## Unit tests

Each of `include/`, `poller/`, `notifier/`, and the seven `publishers/*/` directories
has its own `tests/` directory (stdlib `unittest`, no
third-party test packages), importing that component's `src/` the same way
the daemon itself does. Network calls are stubbed via
`unittest.mock.patch`/`mock.patch.object`, and file-based state (data files,
status files, log files) is exercised against `tempfile.TemporaryDirectory()`
rather than the real `/var/log`/`/var/tmp`/`/etc` paths. Run all ten suites:
```
python3 -m unittest discover -s daemons/include/tests -v
python3 -m unittest discover -s daemons/poller/tests -v
python3 -m unittest discover -s daemons/publishers/weather_underground/tests -v
python3 -m unittest discover -s daemons/publishers/cwop/tests -v
python3 -m unittest discover -s daemons/publishers/pwsweather/tests -v
python3 -m unittest discover -s daemons/publishers/windy/tests -v
python3 -m unittest discover -s daemons/publishers/weathercloud/tests -v
python3 -m unittest discover -s daemons/publishers/openweathermap/tests -v
python3 -m unittest discover -s daemons/publishers/awekas/tests -v
python3 -m unittest discover -s daemons/notifier/tests -v
```