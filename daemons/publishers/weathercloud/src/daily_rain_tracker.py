#!/usr/bin/env python3
"""Derives Weathercloud's daily rain field from SenseCAP's Rain
Accumulation measurement (``4213``).

SenseCAP's own documentation (see ``unit_conversion.py``'s module
docstring) describes measurement ``4213`` as a running total *since the
weather station was last reset* — it never resets itself at local
midnight, and can run for weeks or months between physical resets/power
cycles. The PWS Upload Protocol's ``dailyrainin`` field, by contrast, is
specifically defined as rain accumulated *since local midnight* — the two
are not the same number, and relaying ``4213`` straight through (as this
daemon used to) overstates ``dailyrainin`` more and more the longer the
station goes between resets.

:class:`DailyRainTracker` bridges the gap by watching the raw ``4213``
counter over time and summing up only the *increments* that fall within
the current local calendar day:

    * Each call to :meth:`DailyRainTracker.update` compares the new raw
      reading against the last one seen and adds the (non-negative)
      difference to a running total for "today".
    * When the reading's own timestamp falls on a new local calendar day
      (local system time, same "local day" convention
      ``daemon_logging.DailyRotatingLogger`` uses for log rotation — see
      ``daemons/include/src/daemon_logging.py``), that running total is
      reset to zero before the new reading's increment is added, so
      yesterday's rain never leaks into today's figure.
    * If the raw counter is ever found to be *lower* than the last
      reading seen, without a local-day rollover to explain it, that
      means the station's own counter was reset independently (a reboot
      or a manual reset) — SenseCAP gives no way to know exactly how much
      rain fell between the last poll and that reset, so the whole
      post-reset reading is added as new rain today rather than being
      lost (best-effort, same spirit as the ``4213``->``dailyrainin``
      caveat already documented in ``unit_conversion.py``).
    * The running total is always clamped to be non-negative before it is
      returned, so a ``dailyrainin`` derived from it can never go
      negative no matter what combination of resets/rollovers produced
      it.

State (the running total, the raw counter value it was last computed
against, and which local day it belongs to) is persisted to a small JSON
file on every update and reloaded when a new :class:`DailyRainTracker` is
constructed, so a daemon restart (a reboot, a crash, or simply
``systemctl restart``/a fresh ``install.sh`` run re-syncing the code)
picks up exactly where it left off instead of losing partial credit for
today's rain and starting back at zero. This mirrors
``publisher.py``'s own last-published-timestamp marker
(``_state_path()``/``_read_last_published_timestamp_ms()``/
``_write_last_published_timestamp_ms()``) — same atomic
tempfile-then-``os.replace`` write, same "corrupt or missing file just
means start fresh, not an error" recovery — just for a different piece of
state that publisher.py doesn't otherwise need to know about.
"""
import datetime
import json
import os
import tempfile


def _local_date_for(timestamp_ms):
    """Returns the local calendar date a reading timestamp falls on.

    Args:
        timestamp_ms (int): Epoch milliseconds — a SenseCAP reading's own
            observation time, as written to ``/var/tmp/SenseCAP.data`` by
            the poller.

    Returns:
        datetime.date: The date `timestamp_ms` falls on in the host's
        local timezone. Computed by first building an unambiguous
        UTC-aware datetime from the epoch value and then converting it
        with ``.astimezone()`` (no arguments), rather than the
        platform-dependent naive ``datetime.fromtimestamp(seconds)`` —
        both happen to produce the same wall-clock result, but this way
        is explicit about which conversion is happening, matching this
        codebase's existing preference (e.g. ``poller.py`` always builds
        UTC-aware datetimes explicitly rather than relying on naive
        local-time conversions).
    """
    utc_dt = datetime.datetime.fromtimestamp(timestamp_ms / 1000, tz=datetime.timezone.utc)
    return utc_dt.astimezone().date()


class DailyRainTracker:
    """Turns SenseCAP's cumulative Rain Accumulation counter into a
    local-midnight-scoped daily rain total, persisted across restarts.

    One instance should be created per daemon process (in ``publisher.py``'s
    ``main()``) and reused for every :func:`unit_conversion.convert_readings_to_pws_fields`
    call for the life of the process, the same way one
    ``daemon_status.StatusTracker`` instance is reused across every check.

    Instance attributes:
        state_path (str): Where this tracker's state is persisted — see
            :func:`__init__`.
    """

    def __init__(self, state_path):
        """Creates a tracker, recovering any prior state from disk.

        Args:
            state_path (str): Path to this tracker's own small JSON state
                file (not shared with any other daemon or state file —
                see ``publisher.py``'s ``_state_path()`` for the sibling
                "last published timestamp" file this lives alongside).
                The containing directory must already exist (it does for
                every real deployment: ``/var/tmp``, already relied on by
                ``publisher.py``'s own state file).
        """
        self.state_path = state_path
        self._state = self._load()

    def _load(self):
        """Reads persisted tracker state from `self.state_path`.

        Returns:
            dict | None: ``{"local_date": str, "daily_total_mm": float,
            "last_raw_mm": float}`` recovered from a valid state file, or
            ``None`` if the file doesn't exist yet or can't be parsed as
            that shape — both cases are treated as "no prior state known"
            rather than an error (a first run, or a corrupted/foreign
            file, both just mean the next call to :meth:`update` starts a
            fresh running total), same recovery philosophy as
            ``publisher.py``'s ``_read_last_published_timestamp_ms()``.
        """
        try:
            with open(self.state_path, encoding="utf-8") as handle:
                state = json.load(handle)
            return {
                "local_date": str(state["local_date"]),
                "daily_total_mm": float(state["daily_total_mm"]),
                "last_raw_mm": float(state["last_raw_mm"]),
            }
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _save(self):
        """Atomically persists `self._state` to `self.state_path`.

        Written to a temp file in the same directory and moved into place
        with ``os.replace``, same atomic-write approach as
        ``publisher.py``'s ``_write_last_published_timestamp_ms`` — so a
        concurrent reader (in practice, just this daemon's own next
        startup) never sees a partial write.
        """
        directory = os.path.dirname(self.state_path)
        fd, tmp_path = tempfile.mkstemp(
            dir=directory, prefix=".weathercloud-publisher-dailyrain-", suffix=".tmp"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(self._state, handle, indent=2)
                handle.write("\n")
            os.replace(tmp_path, self.state_path)
        except BaseException:
            try:
                os.remove(tmp_path)
            except OSError:
                pass
            raise
        try:
            os.chmod(self.state_path, 0o644)
        except OSError:
            pass

    def update(self, raw_accumulation_mm, reading_timestamp_ms):
        """Folds one new Rain Accumulation reading into today's total.

        Args:
            raw_accumulation_mm (float): The raw SenseCAP Rain
                Accumulation (``4213``) value from this reading, in
                millimeters — the station's running total since it was
                last reset, not scoped to any particular day.
            reading_timestamp_ms (int): The reading's own observation
                time (epoch milliseconds), used both to decide whether a
                local-day rollover has happened since the last update and
                to persist alongside the running total.

        Returns:
            float: Rain accumulated since local midnight, in millimeters,
            always >= 0.0 regardless of how the underlying raw counter
            has behaved (day rollover, mid-day station reset, or a
            completely fresh tracker with no prior state).
        """
        reading_local_date = _local_date_for(reading_timestamp_ms).isoformat()

        if self._state is None:
            # No prior state (first run ever, or a corrupted/missing state
            # file) — there is no way to know how much rain fell earlier
            # today before this tracker started watching, so today's total
            # starts at zero from this reading forward.
            self._state = {
                "local_date": reading_local_date,
                "daily_total_mm": 0.0,
                "last_raw_mm": raw_accumulation_mm,
            }
            self._save()
            return 0.0

        if self._state["local_date"] != reading_local_date:
            # Local midnight has passed since the last update: yesterday's
            # total is done. last_raw_mm is deliberately left as-is (not
            # reset) so the increment below still measures real rain
            # between the two readings, even though they straddle the day
            # boundary.
            self._state["local_date"] = reading_local_date
            self._state["daily_total_mm"] = 0.0

        last_raw_mm = self._state["last_raw_mm"]
        if raw_accumulation_mm >= last_raw_mm:
            delta_mm = raw_accumulation_mm - last_raw_mm
        else:
            # The counter went backwards without a local-day rollover to
            # explain it -> the station's own accumulation counter was
            # reset independently (reboot/manual reset) sometime between
            # the last reading and this one. There's no way to recover how
            # much (if any) rain fell in the gap right around that reset,
            # so the whole post-reset reading is counted as new rain today
            # rather than silently discarded.
            delta_mm = raw_accumulation_mm

        # Clamp defensively: the arithmetic above should never produce a
        # negative running total on its own (delta_mm is always >= 0), but
        # this guarantees the invariant explicitly rather than relying on
        # that always holding as this function evolves.
        self._state["daily_total_mm"] = max(0.0, self._state["daily_total_mm"] + delta_mm)
        self._state["last_raw_mm"] = raw_accumulation_mm
        self._save()
        return self._state["daily_total_mm"]
