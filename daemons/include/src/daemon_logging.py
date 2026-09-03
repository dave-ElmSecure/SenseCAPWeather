#!/usr/bin/env python3
"""Shared logging helper for all SenseCAP Weather daemons.

This module implements the logging requirements laid out in
``daemons/REQUIREMENTS.md``:

1.  Logs are written to a well-known directory (``/var/log`` by default,
    or a subdirectory of it).
2.  The log file name indicates which daemon wrote it.
3.  Logs roll over to a new file once per local calendar day.
4.  The file for a day that has finished is renamed to include that day's
    date, e.g. ``sensecap-poller-20261231.log``.
5.  No more than a configurable number of days of logs (10, by default)
    are retained on disk; older rotated files are deleted automatically.
6.  Every log line is timestamped.
7.  Callers are expected to log every outbound URL request and the status
    it returned (see :mod:`http_client` for a helper that does this for
    them automatically).
8.  Lines describing a successful outcome are prefixed ``SUCCESS``.
9.  Lines describing a failed outcome are prefixed ``FAILURE``.
10. Lines describing an unexpected/system error are prefixed ``ERROR``.
11. All other lines are prefixed ``WARNING`` or ``INFO``, whichever fits.

Only one class is exported: :class:`DailyRotatingLogger`. Each daemon
process should create exactly one instance of it (typically in its main
entry point) and pass it down to any shared helpers (such as
:mod:`http_client` and :mod:`daemon_status`) that need to log.

The implementation deliberately avoids the standard library's
``logging.handlers.TimedRotatingFileHandler``: that handler rotates on
*wall-clock elapsed time since the process started*, not on a local
calendar-day boundary measured independently of process uptime, which
does not match requirement 3 above precisely enough (a daemon restarted
at 11:59pm and again at 12:01am must not treat that as two separate
rotation periods, and a long-lived process must still roll over exactly
at local midnight). Rolling our own also keeps this module dependency-free
and easy to verbosely document, per ``daemons/include/REQUIREMENTS.md``.
"""
import datetime
import glob
import os
import re
import threading


def active_log_path(daemon_name, log_dir):
    """Returns the path of the active (non-rotated) log file for a daemon.

    Exposed as a module-level function, separate from
    :class:`DailyRotatingLogger`, so that callers who need to *name* a
    daemon's log file without opening it — notably each daemon's
    ``status_report.py``, which reports the path as part of the status
    report — get it from the same place the logger itself does. Building
    the same ``<log_dir>/<daemon_name>.log`` join by hand at those call
    sites would let a reported path silently drift from the file actually
    being written.

    Args:
        daemon_name (str): The daemon's name, as passed to
            :class:`DailyRotatingLogger`.
        log_dir (str): Directory the daemon logs into.

    Returns:
        str: Full path to the active log file. The file is not required
        to exist — a daemon that has never run yet still has a
        well-defined log path, which is exactly the case a status report
        needs to be able to print.
    """
    return os.path.join(log_dir, f"{daemon_name}.log")


class DailyRotatingLogger:
    """A tiny, dependency-free daily-rotating logger for one daemon.

    Instances are safe to share across threads within a single process
    (writes are serialized with an internal lock) but are **not** safe to
    share across separate processes writing to the same file — each
    SenseCAP Weather daemon is a single process, so this is not a
    limitation in practice.

    Class invariants:
        * ``self._current_date`` always holds the local calendar date
          (a :class:`datetime.date`) that the currently-open file handle's
          contents belong to.
        * ``self._handle`` is always an open, append-mode file handle for
          ``self.active_path`` whenever the logger is in use.

    Instance attributes:
        daemon_name (str): Short identifier for the owning daemon, used
            both as the base log file name and as the prefix baked into
            rotated file names (e.g. ``"sensecap-poller"``).
        log_dir (str): Directory the active and rotated log files live
            in. Created (including parents) if it does not already exist.
        retention_days (int): How many days of log content to keep on
            disk in total, counting the currently active (not-yet-rotated)
            day. Rotated files older than this are deleted at each
            rotation check. Must be a positive integer.
        active_path (str): Full path to the currently-active log file,
            i.e. ``<log_dir>/<daemon_name>.log``.
    """

    #: Regex used to recognize this daemon's own rotated log files inside
    #: log_dir, and to pull the embedded date back out of the file name.
    #: Built per-instance in __init__ since it embeds daemon_name.
    _ROTATED_NAME_RE_TEMPLATE = r"^{name}-(\d{{8}})\.log$"

    def __init__(self, daemon_name, log_dir="/var/log", retention_days=10):
        """Create (and open) a daily-rotating logger.

        Args:
            daemon_name (str): Identifies the daemon in file names and is
                also used as the on-disk file prefix for rotated logs.
                Should be filesystem-safe (letters, digits, hyphens).
            log_dir (str): Directory to write ``<daemon_name>.log`` (and
                its rotated siblings) into. Created if missing.
            retention_days (int): Number of days of logs (including the
                active, not-yet-rotated day) to keep. Files older than
                this are deleted automatically whenever a rotation check
                runs. Defaults to 10, matching the common daemon
                requirements.

        Raises:
            ValueError: If ``retention_days`` is not a positive integer.
            OSError: If ``log_dir`` cannot be created or the initial log
                file cannot be opened (e.g. due to permissions) — this is
                intentionally allowed to propagate, since a daemon that
                cannot log should fail loudly at startup rather than run
                silently unobserved.
        """
        if retention_days < 1:
            raise ValueError("retention_days must be a positive integer")

        self.daemon_name = daemon_name
        self.log_dir = log_dir
        self.retention_days = retention_days
        self.active_path = active_log_path(daemon_name, log_dir)

        self._rotated_name_re = re.compile(
            self._ROTATED_NAME_RE_TEMPLATE.format(name=re.escape(daemon_name))
        )
        self._lock = threading.Lock()

        os.makedirs(log_dir, exist_ok=True)
        # Seeded from the *existing* active file's last-modified date, not
        # blindly from today: a daemon stopped before midnight and started
        # again after it would otherwise adopt today's date for a file whose
        # contents belong to an earlier day, so yesterday's lines would end
        # up appended to today's and the eventual rotated file would carry
        # the wrong date on both — breaking requirement 4 ("the file for a
        # day that has finished is renamed to include that day's date").
        # _rotate_if_new_day_locked() below then rotates it immediately if
        # that date has already passed.
        self._current_date = self._active_file_date() or datetime.date.today()
        self._handle = open(self.active_path, "a", encoding="utf-8")
        with self._lock:
            self._rotate_if_new_day_locked()
        self._purge_old_logs()

    # -- Public logging methods --------------------------------------------
    #
    # One method per prefix required by daemons/REQUIREMENTS.md. Each is a
    # thin wrapper around _write() so the prefix vocabulary stays fixed and
    # callers can't typo a prefix string inline at the call site.

    def success(self, message):
        """Log a line describing something that completed successfully.

        Args:
            message (str): Human-readable description of what succeeded,
                e.g. ``"Polled view_latest_telemetry_data -> HTTP 200"``.
        """
        self._write("SUCCESS", message)

    def failure(self, message):
        """Log a line describing an operation that did not succeed.

        Use this for well-formed-but-unhappy outcomes (an HTTP call that
        completed but returned a non-2xx status, a scheduled poll that had
        to be skipped, etc.) — as opposed to :meth:`error`, which is for
        unexpected/system-level failures.

        Args:
            message (str): Human-readable description of what failed.
        """
        self._write("FAILURE", message)

    def error(self, message):
        """Log a line describing an unexpected system-level error.

        Args:
            message (str): Human-readable description of the error,
                typically including the exception text.
        """
        self._write("ERROR", message)

    def warning(self, message):
        """Log a line describing a non-fatal, noteworthy condition.

        Args:
            message (str): Human-readable description of the condition.
        """
        self._write("WARNING", message)

    def info(self, message):
        """Log a purely informational line (routine, expected activity).

        Args:
            message (str): Human-readable description of the event.
        """
        self._write("INFO", message)

    def close(self):
        """Flush and close the underlying file handle.

        Safe to call during process shutdown (e.g. from a SIGTERM
        handler). The logger must not be used again afterwards.
        """
        with self._lock:
            if self._handle and not self._handle.closed:
                self._handle.flush()
                self._handle.close()

    # -- Internal machinery ---------------------------------------------

    def _write(self, prefix, message):
        """Timestamp, prefix, rotate-if-needed, and append one log line.

        Args:
            prefix (str): One of ``SUCCESS``/``FAILURE``/``ERROR``/
                ``WARNING``/``INFO`` (enforced only by convention — this
                is a private method, all public callers above pass a
                fixed, correct value).
            message (str): The message body to log, on one line. Embedded
                newlines are left as-is (callers should avoid them so log
                files stay one-entry-per-line and easy to grep/tail).
        """
        with self._lock:
            self._rotate_if_new_day_locked()
            timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
            self._handle.write(f"{timestamp} {prefix}: {message}\n")
            self._handle.flush()

    def _rotate_if_new_day_locked(self):
        """Roll the active file over if local midnight has passed.

        Must be called with ``self._lock`` already held. Compares the
        current local date against the date the open file's contents
        belong to (``self._current_date``); if they differ, the existing
        file is closed, renamed to embed *its own* date (not today's), a
        fresh active file is opened, and old rotated files beyond the
        retention window are purged.

        This is checked lazily, on every write, rather than via a timer
        thread — a daemon that logs at least once around midnight rotates
        promptly; one that is briefly quiet rotates on its next log call,
        which is more than sufficient given daemons poll on the order of
        minutes, not days.
        """
        today = datetime.date.today()
        if today == self._current_date:
            return

        rotated_name = f"{self.daemon_name}-{self._current_date.strftime('%Y%m%d')}.log"
        rotated_path = os.path.join(self.log_dir, rotated_name)

        self._handle.flush()
        self._handle.close()
        try:
            if os.path.exists(rotated_path):
                # A rotated file for this date already exists — the daemon
                # was restarted one or more times during that day, so each
                # run left its own active file behind. Append rather than
                # os.rename over it, which would silently discard the
                # earlier run's lines for that same day.
                with open(rotated_path, "a", encoding="utf-8") as rotated:
                    with open(self.active_path, encoding="utf-8") as active:
                        rotated.write(active.read())
                os.remove(self.active_path)
            else:
                os.rename(self.active_path, rotated_path)
        except OSError:
            # Rotation is bookkeeping, not the point of logging: if the
            # rename/merge fails (a permissions change, a full disk), carry
            # on writing to the active file under today's date rather than
            # leaving self._handle closed and taking the daemon down on its
            # very next log line.
            pass
        finally:
            self._current_date = today
            self._handle = open(self.active_path, "a", encoding="utf-8")
        self._purge_old_logs()

    def _active_file_date(self):
        """Returns the local calendar date the existing active log belongs to.

        Read from the file's own modification time, which is the last moment
        anything was written to it — i.e. the day its final line belongs to.

        Returns:
            datetime.date | None: The date of the last write to
            ``active_path``, or ``None`` if that file doesn't exist yet (a
            daemon's very first run) or its mtime can't be read (in which
            case the caller falls back to today, the old behavior).
        """
        try:
            mtime = os.path.getmtime(self.active_path)
        except OSError:
            return None
        return datetime.date.fromtimestamp(mtime)

    def _purge_old_logs(self):
        """Delete rotated log files older than ``self.retention_days``.

        Only files matching this daemon's own rotated-name pattern
        (``<daemon_name>-YYYYMMDD.log``) are considered, so sharing
        ``log_dir`` with other daemons' logs is safe. The currently-active
        file (``active_path``) is never a candidate here since it doesn't
        match the rotated-name pattern.

        A file is kept if its embedded date is on or after
        ``today - (retention_days - 1)`` days — i.e. together with the
        active file (today), exactly ``retention_days`` distinct calendar
        days' worth of logs remain. Files whose name doesn't parse as a
        valid date are left alone rather than deleted, on the theory that
        an unexpected file is more likely an operator's own artifact than
        one of ours to clean up.
        """
        cutoff = datetime.date.today() - datetime.timedelta(days=self.retention_days - 1)
        pattern = os.path.join(self.log_dir, f"{self.daemon_name}-*.log")
        for path in glob.glob(pattern):
            match = self._rotated_name_re.match(os.path.basename(path))
            if not match:
                continue
            try:
                file_date = datetime.datetime.strptime(match.group(1), "%Y%m%d").date()
            except ValueError:
                continue
            if file_date < cutoff:
                try:
                    os.remove(path)
                except OSError:
                    # Best-effort cleanup; a permissions hiccup here
                    # shouldn't take the whole daemon down.
                    pass
