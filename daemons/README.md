# SenseCAP Weather Daemons

This directory contains various Ubuntu 26 daemons used to poll the SenseCAP portal and to push weather information to various third patyy weather agregators (e.g. [Weather Underground](https://www.wunderground.com/)).

## Daemons

- [`poller/`](poller/README.md) — polls the SenseCAP portal on a schedule and writes the latest telemetry to `/var/tmp/SenseCAP.data` for other daemons on the host to read. Implemented.
- Weather-aggregator pusher daemon(s) (e.g. Weather Underground) — not yet started; will read `/var/tmp/SenseCAP.data` rather than polling SenseCAP directly.

## Shared code

[`include/`](include/README.md) has logging (`daemon_logging.py`), status reporting (`daemon_status.py`), and a logged-HTTP-request helper (`http_client.py`) shared by every daemon above — see its README for details.