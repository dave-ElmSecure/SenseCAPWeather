# SenseCAP Daemons Common Code

This directory contains code shared by more than one — generally all — of the daemons under `daemons/`, implementing the common requirements set out in [`../REQUIREMENTS.md`](../REQUIREMENTS.md) once instead of once per daemon.

## `src/`

- `daemon_logging.py` — daily-rotating, retention-capped log files, with the SUCCESS/FAILURE/ERROR/WARNING/INFO line-prefix vocabulary `../REQUIREMENTS.md` requires.
- `daemon_status.py` — persists a small JSON status document (last started, last error, HTTP request counts) after every state change, so a separate, short-lived `*-status` control script can report it without talking to the running daemon process.
- `http_client.py` — sends one HTTP request, logs the outcome via `daemon_logging`, and updates the shared counters from `daemon_status` — all in one call, so individual daemons don't reimplement (or subtly diverge on) that plumbing. Built around `urllib.request`, so it isn't used by daemons that talk over a non-HTTP protocol (e.g. the CWOP publisher's raw APRS-IS TCP connection — see [`../publishers/cwop/README.md`](../publishers/cwop/README.md)).

As additional daemons are added, further common patterns should be refactored into this directory the same way.
