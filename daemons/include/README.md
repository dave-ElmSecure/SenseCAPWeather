# SenseCAP Daemons Common Code

This directory contains code shared by more than one — generally all — of the daemons under `daemons/`, implementing the common requirements set out in [`../REQUIREMENTS.md`](../REQUIREMENTS.md) once instead of once per daemon.

## `src/`

- `daemon_logging.py` — daily-rotating, retention-capped log files, with the SUCCESS/FAILURE/ERROR/WARNING/INFO line-prefix vocabulary `../REQUIREMENTS.md` requires Also exposes `active_log_path()`, so a caller that needs to *name* a daemon's log file without opening it (each `status_report.py` does, to report the path) gets it from the same place the logger itself does.
- `daemon_status.py` — persists a small JSON status document (last started, last error, HTTP request counts) after every state change, so a separate, short-lived `*-status` control script can report it without talking to the running daemon process. Its `format_report()` also takes an optional `paths` mapping, which each daemon uses to add the full paths to its executable, log file and `.ini` config file to the report.
- `http_client.py` — sends one HTTP request, logs the outcome via `daemon_logging`, and updates the shared counters from `daemon_status` — all in one call, so individual daemons don't reimplement (or subtly diverge on) that plumbing. It masks credentials before anything is logged: `redact_url()` masks the query parameters `password`/`passwd`/`pass`/`key`/`appid`, and a caller whose secret sits somewhere `redact_url()` can't find (AWEKAS's password hash inside its `val` string, the ntfy notifier's topic in the URL path) passes its own masked `logged_url`. Built around `urllib.request`, so it isn't used by daemons that talk over a non-HTTP protocol (e.g. the CWOP publisher's raw APRS-IS TCP connection — see [`../publishers/cwop/README.md`](../publishers/cwop/README.md) — and the MQTT publisher's own MQTT client — see [`../publishers/mqtt/README.md`](../publishers/mqtt/README.md)).

As additional daemons are added, further common patterns should be refactored into this directory the same way.
