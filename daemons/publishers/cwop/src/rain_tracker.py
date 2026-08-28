#!/usr/bin/env python3
"""Derives APRS's ``P`` (rain since local midnight) and ``p`` (rain in the
last 24 hours) weather-report fields from SenseCAP's Rain Accumulation
measurement (``4213``).

SenseCAP's own documentation (see ``unit_conversion.py``'s module
docstring) describes measurement ``4213`` as a running total *since the
weather station was last reset* — it never resets itself at local
midnight or on any other fixed schedule, and can run for weeks or months
between physical resets/power cycles. Both of APRS's rain fields need
something different from that raw running total:

    * ``P`` is specifically rain accumulated *since local midnight*.
    * ``p`` is specifically rain accumulated in the *trailing 24 hours*
      (a sliding window, not tied to the calendar day the way ``P`` is).

Relaying ``4213`` straight through as either one (as this daemon used to
do for ``P``, and never did at all for ``p`` — see the "Historical note"
below) overstates the figure more and more the longer the station goes
between resets. :class:`RainAccumulationTracker` bridges the gap by
watching the raw ``4213`` counter over time and deriving both figures from
it at once:

    * Each call to :meth:`RainAccumulationTracker.update` compares the new
      raw reading against the last one seen and treats the (non-negative)
      difference as "rain that fell between the last reading and this
      one." That increment feeds two separate running totals:
        - A **local-day total**, reset to zero whenever the reading's own
          timestamp falls on a new local calendar day (local system time,
          same "local day" convention ``daemon_logging.DailyRotatingLogger``
          uses for log rotation — see
          ``daemons/include/src/daemon_logging.py``) — this is ``P``.
        - A **trailing-24-hour total**, computed by keeping a persisted
          log of every increment along with the timestamp it happened at,
          and summing whichever of those entries fall within the 24 hours
          ending at the current reading's own timestamp (older entries
          are pruned from the log at every update, so it never grows
          without bound) — this is ``p``.
    * If the raw counter is ever found to be *lower* than the last
      reading seen, without a local-day rollover to explain it, that
      means the station's own counter was reset independently (a reboot
      or a manual reset) — SenseCAP gives no way to know exactly how much
      rain fell between the last poll and that reset, so the whole
      post-reset reading is treated as a fresh increment (added to both
      totals) rather than being lost. Same best-effort spirit as the
      ``4213``-derived caveats already documented for the WU publisher's
      own ``daily_rain_tracker.DailyRainTracker``
      (``daemons/publishers/weather_underground/src/daily_rain_tracker.py``)
      — the two modules solve the closely related "turn a since-reset
      counter into a time-scoped total" problem independently, following
      this codebase's usual practice of reimplementing rather than
      sharing code between independent daemon targets (see this module's
      own docstring companion, ``unit_conversion.py``, for why).
    * Both totals are always clamped to be non-negative before they are
      returned.
    * Calling :meth:`~RainAccumulationTracker.update` twice for the *same*
      reading timestamp is a no-op the second time: it returns the totals
      already on file without folding anything in again. ``publisher.py``
      needs both totals in order to *build* the packet it is about to
      send, so it has to call this before the APRS-IS send rather than
      after a confirmed one — and it deliberately leaves its
      last-published marker untouched when that send fails, so a failed
      publish replays the identical reading through here on the next
      check. Recognizing the repeat keeps a run of failed publishes from
      appending an unbounded run of zero-valued entries to the increment
      log.

Historical note: this daemon used to map ``4213`` straight to ``P`` with
no day-scoping at all, and never emitted ``p`` in the first place (there
was no SenseCAP measurement that corresponded to a trailing 24-hour
window on its own). Deriving both from the same tracked increment log
fixes the former and enables the latter.

State (today's running total and which local day it belongs to, the last
raw counter value seen, the timestamp of the last reading folded in, and
the pruned log of recent increments) is
persisted to a small JSON file on every update and reloaded when a new
:class:`RainAccumulationTracker` is constructed, so a daemon restart (a
reboot, a crash, or simply ``systemctl restart``/a fresh ``install.sh``
run re-syncing the code) picks up exactly where it left off — both for
today's total and for the trailing-24-hour window — instead of losing
partial credit for rain that already fell and restarting either figure at
zero. This mirrors ``publisher.py``'s own last-published-timestamp marker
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

#: Width of the sliding window APRS's ``p`` field covers, in milliseconds.
#: Used both to decide which persisted increments still count toward the
#: current trailing-24-hour total and to prune older ones out of the
#: persisted log at every update.
_TWENTY_FOUR_HOURS_MS = 24 * 60 * 60 * 1000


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
        with ``.astimezone()`` (no arguments) — identical approach (and
        identical reasoning) to the WU publisher's own
        ``daily_rain_tracker._local_date_for``.
    """
    utc_dt = datetime.datetime.fromtimestamp(timestamp_ms / 1000, tz=datetime.timezone.utc)
    return utc_dt.astimezone().date()


class RainAccumulationTracker:
    """Turns SenseCAP's cumulative Rain Accumulation counter into APRS's
    ``P`` (since local midnight) and ``p`` (trailing 24 hours) totals,
    persisted across restarts.

    One instance should be created per daemon process (in ``publisher.py``'s
    ``main()``) and reused for every
    :func:`unit_conversion.convert_readings_to_aprs_fields` call for the
    life of the process, the same way one ``daemon_status.StatusTracker``
    instance is reused across every check.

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
            "last_raw_mm": float, "recent_deltas_mm": list[tuple[int,
            float]], "last_timestamp_ms": int | None}`` recovered from a
            valid state file, or ``None`` if
            the file doesn't exist yet or can't be parsed as that shape —
            both cases are treated as "no prior state known" rather than
            an error (a first run, or a corrupted/foreign file, both just
            mean the next call to :meth:`update` starts both running
            totals fresh), same recovery philosophy as ``publisher.py``'s
            ``_read_last_published_timestamp_ms()``.
        """
        try:
            with open(self.state_path, encoding="utf-8") as handle:
                state = json.load(handle)
            recent_deltas = [
                (int(entry[0]), float(entry[1])) for entry in state["recent_deltas_mm"]
            ]
            return {
                "local_date": str(state["local_date"]),
                "daily_total_mm": float(state["daily_total_mm"]),
                "last_raw_mm": float(state["last_raw_mm"]),
                "recent_deltas_mm": recent_deltas,
                # Absent from state files written before update() became
                # idempotent; None just means "no reading processed yet
                # that we can recognize a repeat of", which costs at most
                # one redundant zero-delta entry after an upgrade.
                "last_timestamp_ms": (
                    int(state["last_timestamp_ms"])
                    if state.get("last_timestamp_ms") is not None
                    else None
                ),
            }
        except (OSError, ValueError, KeyError, TypeError, IndexError):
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
            dir=directory, prefix=".cwop-publisher-rain-", suffix=".tmp"
        )
        payload = {
            "local_date": self._state["local_date"],
            "daily_total_mm": self._state["daily_total_mm"],
            "last_raw_mm": self._state["last_raw_mm"],
            # JSON has no tuple type — round-trips as a list of 2-element
            # lists, reconstructed back into tuples by _load().
            "recent_deltas_mm": [list(entry) for entry in self._state["recent_deltas_mm"]],
            "last_timestamp_ms": self._state["last_timestamp_ms"],
        }
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, indent=2)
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
        """Folds one new Rain Accumulation reading into both running totals.

        Args:
            raw_accumulation_mm (float): The raw SenseCAP Rain
                Accumulation (``4213``) value from this reading, in
                millimeters — the station's running total since it was
                last reset, not scoped to any particular window.
            reading_timestamp_ms (int): The reading's own observation
                time (epoch milliseconds). Used to decide whether a
                local-day rollover has happened since the last update, as
                the reference point the trailing-24-hour window is
                measured back from, to recognize a reading that has
                already been folded in (see the module docstring on
                repeated calls), and persisted alongside both totals.

        Returns:
            tuple[float, float]: ``(since_midnight_mm, last_24h_mm)`` —
            rain accumulated since local midnight, and rain accumulated
            in the trailing 24 hours ending at `reading_timestamp_ms`,
            both in millimeters and both always >= 0.0 regardless of how
            the underlying raw counter has behaved (day rollover, mid-day
            station reset, or a completely fresh tracker with no prior
            state).
        """
        reading_local_date = _local_date_for(reading_timestamp_ms).isoformat()

        if self._state is None:
            # No prior state (first run ever, or a corrupted/missing state
            # file) — there is no way to know how much rain fell before
            # this tracker started watching, so both totals start at zero
            # from this reading forward.
            self._state = {
                "local_date": reading_local_date,
                "daily_total_mm": 0.0,
                "last_raw_mm": raw_accumulation_mm,
                "recent_deltas_mm": [],
                "last_timestamp_ms": reading_timestamp_ms,
            }
            self._save()
            return 0.0, 0.0

        if self._state["last_timestamp_ms"] == reading_timestamp_ms:
            # This exact reading has already been folded in. publisher.py
            # calls this before attempting the APRS-IS send, and leaves
            # its last-published marker untouched when that send fails —
            # so a failed publish means the very same reading comes back
            # through here on the next check. Recompute both totals from
            # the state already on file and return them unchanged, rather
            # than appending another (zero-delta) entry to the increment
            # log on every retry.
            cutoff_ms = reading_timestamp_ms - _TWENTY_FOUR_HOURS_MS
            replayed_24h_mm = max(
                0.0,
                sum(mm for ts, mm in self._state["recent_deltas_mm"] if ts > cutoff_ms),
            )
            return self._state["daily_total_mm"], replayed_24h_mm

        if self._state["local_date"] != reading_local_date:
            # Local midnight has passed since the last update: yesterday's
            # since-midnight total is done. last_raw_mm is deliberately
            # left as-is (not reset) so the increment below still measures
            # real rain between the two readings, even though they
            # straddle the day boundary. The trailing-24-hour total is
            # unaffected by this — it isn't scoped to calendar days at all.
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
            # so the whole post-reset reading is counted as new rain
            # rather than silently discarded.
            delta_mm = raw_accumulation_mm

        # Clamp defensively: the arithmetic above should never produce a
        # negative running total on its own (delta_mm is always >= 0), but
        # this guarantees the invariant explicitly rather than relying on
        # that always holding as this function evolves.
        self._state["daily_total_mm"] = max(0.0, self._state["daily_total_mm"] + delta_mm)
        self._state["last_raw_mm"] = raw_accumulation_mm
        self._state["last_timestamp_ms"] = reading_timestamp_ms

        # Record this increment for the trailing-24-hour total, then prune
        # anything that has aged out of the window as measured back from
        # *this* reading's own timestamp (not wall-clock "now") — keeps
        # the window correct even after a long gap (e.g. the daemon was
        # down for a while) without needing a background timer.
        recent_deltas = self._state["recent_deltas_mm"]
        recent_deltas.append((reading_timestamp_ms, delta_mm))
        cutoff_ms = reading_timestamp_ms - _TWENTY_FOUR_HOURS_MS
        self._state["recent_deltas_mm"] = [
            (ts, mm) for ts, mm in recent_deltas if ts > cutoff_ms
        ]

        last_24h_mm = max(0.0, sum(mm for _, mm in self._state["recent_deltas_mm"]))

        self._save()
        return self._state["daily_total_mm"], last_24h_mm
