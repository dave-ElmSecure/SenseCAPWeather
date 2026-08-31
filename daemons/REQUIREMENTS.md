# SenseCAP Weather Daemons Common Requirements

This document lays out general and common requirements applicable to all daemons.

## General

Daemons shall:
1. Run as background processes under unprivileged accounts.
2. Be runnable in the foreground from the command line.
3. Start at system boot-up.
4. Target Ubuntu 26 Server.
5. Provide both install and uninstall scripts.
6. Have their code written in a `src` directory under the directory that contains the daemon's README.md and REQUIREMENTS.md.

## Logging

1.  Appropriate logs for each daemon shall be maintained in a well-known log directory (e.g. `/var/log`).
2.  The name of the log file will indicate the name of the daemon.
3.  Logs shall roll daily based on local system time.
4.  Inactive logs shall be renamed to indicate the day they are for (e.g. `daemonName-20261231.log`).
5.  No more than 10 days of logs will be retained.
6.  All log entries will be timestamped.
7.  All URL requests and their return status will be logged, with any
    credential carried in the URL's query string (e.g. the Weather
    Underground PWS Upload Protocol's `PASSWORD` parameter) masked to
    `********` first — the URL and all of its other parameters are still
    logged verbatim. See `daemons/include/src/http_client.py`'s
    `redact_url()`.
8.  Successful log entries will be prefixed with "SUCCESS".
9.  Failed entries will be prefixed with "FAILURE".
10. System error entries will be prefixed with "ERROR".
11. Other log entries will be prefixed with either "WARNING" or "INFO" depending on the nature of what is being logged.

## (Un)Installers

1. Shall prompt the user for any needed credentials or other config data.
2. A failed install will undo any changes made up to the failure.
3. (Un)installer code will be written in an `installer` directory under the directory that contains the daemon's README.md and REQUIREMENTS.md.

## Status Reporting

Each daemon shall implement a means of:

1. Starting the daemon
2. Stopping the daemon
3. Restarting the daemon
4. Reporting daemon status
   1. When last started
   2. Date time of last error and details
   3. Number of http requests handled
   4. Number of HTTP requests succeeded
   5. Number of HTTP requests failed
   6. Time since last successful HTTP request
   7. Time since last failed request
   8. Full path to the daemon executable
   9. Full path to the daemon's active log file
   10. Full path to the daemon's `.ini` config file

   Paths 8-10 shall be reported whether or not the files exist, and shall
   reflect any `*_CONFIG`/`*_LOG_DIR` environment override in effect, so
   the report names the files actually in use rather than the installed
   defaults.
5. The scripts needed to effect these functions will be coded in a `scripts` directory.

Scripts will be provided to carry out each of these functions.

## Common Code

As these requirements are applicable to all daemons, this common functionality will be implemented as shared code in the [`include`](include) directory.