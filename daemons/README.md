# SenseCAP Weather Daemons

This directory contains Ubuntu 26 daemons used to poll the SenseCAP portal and to push weather information to third-party weather aggregators (e.g. [Weather Underground](https://www.wunderground.com/)).

## Daemons

- [`poller/`](poller/README.md) — polls the SenseCAP portal on a schedule and writes the latest telemetry to `/var/tmp/SenseCAP.data` for other daemons on the host to read. Implemented.
- [`publishers/weather_underground/`](publishers/weather_underground/README.md) — watches `/var/tmp/SenseCAP.data` and publishes new readings to [Weather Underground](https://www.wunderground.com/) via the PWS Upload Protocol, rather than polling SenseCAP directly. Implemented.
- [`publishers/cwop/`](publishers/cwop/README.md) — also watches `/var/tmp/SenseCAP.data`, and publishes new readings to the [Citizen Weather Observer Program](http://www.wxqa.com/) over APRS-IS instead of HTTP. Implemented. Further weather-aggregator pusher daemons (if any) would live alongside it under `publishers/`.

## Shared code

[`include/`](include/README.md) has logging (`daemon_logging.py`), status reporting (`daemon_status.py`), and a logged-HTTP-request helper (`http_client.py`) shared by every daemon above — see its README for details.

## Unit tests

Each of `include/`, `poller/`, `publishers/weather_underground/`, and
`publishers/cwop/` has its own `tests/` directory (stdlib `unittest`, no
third-party test packages), importing that component's `src/` the same way
the daemon itself does. Network calls are stubbed via
`unittest.mock.patch`/`mock.patch.object`, and file-based state (data files,
status files, log files) is exercised against `tempfile.TemporaryDirectory()`
rather than the real `/var/log`/`/var/tmp`/`/etc` paths. Run all four suites:
```
python3 -m unittest discover -s daemons/include/tests -v
python3 -m unittest discover -s daemons/poller/tests -v
python3 -m unittest discover -s daemons/publishers/weather_underground/tests -v
python3 -m unittest discover -s daemons/publishers/cwop/tests -v
```