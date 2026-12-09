#!/usr/bin/env python3
"""Station records (record high/low, top gust, wettest day), from SenseCAP history.

SenseCAP keeps only about three months of raw readings, and has no
"daily summary" API, so this module builds its own: one small per-day
summary (high, low, top gust, rain) for each complete local day, persisted
to `apache/data/records-<device_eui>.json`. Each page view fills in at most
BACKFILL_DAYS_PER_VIEW missing days (newest first, one all-measurements
`list_telemetry_data` request each), so a fresh install reaches the full
three months over a few dozen views instead of stalling one. Once written,
a day is never re-fetched, so the records keep growing past SenseCAP's own
window for as long as the page keeps being viewed.

Today's still-running day is never stored; the caller passes its summary in
(from the 24-hour fetch `_weather_readings.fetch_daily_summary` already
makes), so today can set a record as it happens.

The native apps (Models/RecordsStore.swift, Models/RecordsStore.cs) and the
Indicator (indicator/main/data/records.c) port this module.
"""
import datetime
import json
import os
import time
from zoneinfo import ZoneInfo

import _common as common
import _i18n as i18n
from _weather_readings import as_float, parse_iso_to_epoch_ms

# Directory the per-device records files live in: <repo>/apache/data/
# (gitignored), or $SENSECAP_APACHE_DATA_DIR if set (the test suite points
# it at a temporary directory). Not apache/cache/ — that directory's sweep
# deletes files by age, and these are meant to be kept indefinitely.
DATA_DIR = os.environ.get("SENSECAP_APACHE_DATA_DIR") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data"
)

# How far back SenseCAP keeps raw readings, in days. Days older than this
# that are still missing are never requested (they'd come back empty).
SENSECAP_HISTORY_DAYS = 90

# Missing days fetched per page view: 2 requests at most, so building the
# history never makes one page view noticeably slower.
BACKFILL_DAYS_PER_VIEW = 2

# `limit` for each one-day, all-measurements request: room for ~12
# measurements at one reading every 5 minutes (12 × 288 = 3,456).
DAY_FETCH_LIMIT = 4000

# The measurements a day summary uses.
AIR_TEMPERATURE_ID = "4097"
GUST_ID = "4191"
RAIN_ACCUMULATION_ID = "4213"

# Summary keys, and the measurement each one comes from.
SUMMARY_KEYS = ("tmax", "tmin", "gust", "rain")


def series_by_measurement(payload):
    """Each measurement's readings from an all-measurements list_telemetry_data response.

    Args:
        payload: parsed JSON of a `list_telemetry_data` request made without
            `measurement_id` (see `_weather_readings.extremes_from_list_payload`
            for the shape). Anything else yields {}.

    Returns:
        dict of measurement_id (str) -> list of (epoch_ms, float) ascending
        by time; unparseable entries are skipped, two channels for one
        measurement are merged.
    """
    data = payload.get("data") if isinstance(payload, dict) else None
    raw_list = data.get("list") if isinstance(data, dict) else None
    if not isinstance(raw_list, list) or len(raw_list) < 2:
        return {}
    metadata, series_lists = raw_list[0], raw_list[1]
    if not isinstance(metadata, list) or not isinstance(series_lists, list):
        return {}
    result = {}
    for meta, series in zip(metadata, series_lists):
        if not isinstance(meta, list) or len(meta) < 2 or not isinstance(series, list):
            continue
        for entry in series:
            if not isinstance(entry, list) or len(entry) < 2:
                continue
            value, epoch_ms = as_float(entry[0]), parse_iso_to_epoch_ms(entry[1])
            if value is not None and epoch_ms is not None:
                result.setdefault(str(meta[1]), []).append((epoch_ms, value))
    for points in result.values():
        points.sort()
    return result


def summarize_day(series, start_ms, end_ms):
    """One day's summary from its readings.

    Args:
        series: `series_by_measurement` output (any span; only readings in
            [start_ms, end_ms) count).
        start_ms: the day's local midnight, epoch ms.
        end_ms: the next local midnight, epoch ms.

    Returns:
        dict with any of "tmax"/"tmin" (°C), "gust" (m/s) and "rain" (mm,
        the sum of the non-negative increases between consecutive Rain
        Accumulation readings, so a station reset can't read as negative
        rain) — a key is left out when the day has no readings for it. {}
        for a day with no data at all.
    """
    def in_day(measurement_id):
        """Values of one measurement inside the day, ascending by time."""
        return [v for t, v in series.get(measurement_id, []) if start_ms <= t < end_ms]

    summary = {}
    temps = in_day(AIR_TEMPERATURE_ID)
    if temps:
        summary["tmax"], summary["tmin"] = max(temps), min(temps)
    gusts = in_day(GUST_ID)
    if gusts:
        summary["gust"] = max(gusts)
    rain = in_day(RAIN_ACCUMULATION_ID)
    if rain:
        summary["rain"] = round(sum(max(0.0, b - a) for a, b in zip(rain, rain[1:])), 2)
    return summary


def _zone(tz_name):
    """ZoneInfo for a name, UTC if it's unknown."""
    try:
        return ZoneInfo(tz_name)
    except Exception:
        return datetime.timezone.utc


def day_bounds_ms(date, tz_name):
    """Epoch-ms bounds of one local calendar day.

    Args:
        date: a datetime.date.
        tz_name: IANA timezone name.

    Returns:
        (start_ms, end_ms): that day's local midnight and the next one.
    """
    tz = _zone(tz_name)
    following = date + datetime.timedelta(days=1)
    start = datetime.datetime(date.year, date.month, date.day, tzinfo=tz)
    end = datetime.datetime(following.year, following.month, following.day, tzinfo=tz)
    return round(start.timestamp() * 1000), round(end.timestamp() * 1000)


def local_today(now_s, tz_name):
    """The local calendar date at a moment.

    Args:
        now_s: Unix time, seconds.
        tz_name: IANA timezone name.

    Returns:
        datetime.date.
    """
    return datetime.datetime.fromtimestamp(now_s, _zone(tz_name)).date()


def store_path(device_eui):
    """The records file for one device.

    Args:
        device_eui: SenseCAP device EUI (only hex digits and letters are kept,
            so it can't escape DATA_DIR).

    Returns:
        Absolute path under DATA_DIR.
    """
    safe = "".join(c for c in str(device_eui) if c.isalnum()) or "unknown"
    return os.path.join(DATA_DIR, f"records-{safe}.json")


def load_days(device_eui):
    """Reads a device's stored day summaries.

    Args:
        device_eui: SenseCAP device EUI.

    Returns:
        dict of "YYYY-MM-DD" -> summary dict (see `summarize_day`); {} if the
        file is missing or unreadable.
    """
    try:
        with open(store_path(device_eui), encoding="utf-8") as handle:
            days = json.load(handle).get("days", {})
        return days if isinstance(days, dict) else {}
    except (OSError, ValueError, AttributeError):
        return {}


def save_days(device_eui, days):
    """Writes a device's day summaries, atomically (temp file + rename).

    Args:
        device_eui: SenseCAP device EUI.
        days: dict as returned by `load_days`.

    Returns:
        None. Failures (read-only disk, etc.) are swallowed: the records are
        a nicety, and the page still renders from what's in memory.
    """
    path = store_path(device_eui)
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        temp = f"{path}.{os.getpid()}.tmp"
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump({"days": days}, handle, sort_keys=True)
        os.replace(temp, path)
    except OSError:
        pass


def missing_days(days, today, history_days=SENSECAP_HISTORY_DAYS):
    """The complete days still to fetch, newest first.

    Args:
        days: stored summaries (see `load_days`).
        today: local date (excluded — it isn't complete).
        history_days: how far back SenseCAP still has data.

    Returns:
        list of datetime.date from yesterday back `history_days` days, minus
        those already stored.
    """
    return [
        today - datetime.timedelta(days=n)
        for n in range(1, history_days + 1)
        if (today - datetime.timedelta(days=n)).isoformat() not in days
    ]


def fetch_day(config, device_eui, date, tz_name):
    """Fetches and summarizes one complete day.

    Args:
        config: settings from config.ini.
        device_eui: SenseCAP device EUI.
        date: the local date to fetch.
        tz_name: IANA timezone name.

    Returns:
        The day's summary dict (possibly {} — stored too, so a day with no
        data isn't asked for again).

    Raises:
        common.ApiError: on a failed request (the day stays missing and is
            retried on a later view).
    """
    start_ms, end_ms = day_bounds_ms(date, tz_name)
    status, body = common.fetch_sensecap(
        "list_telemetry_data",
        {"device_eui": device_eui, "time_start": start_ms, "time_end": end_ms, "limit": DAY_FETCH_LIMIT},
        config,
    )
    if status != 200:
        raise common.ApiError(status, i18n.tf("SenseCAP returned HTTP {0}", status))
    payload = json.loads(body)
    if str(payload.get("code")) != "0":
        raise common.ApiError(502, payload.get("msg") or i18n.t("SenseCAP returned an error"))
    return summarize_day(series_by_measurement(payload), start_ms, end_ms)


def backfill(config, device_eui, tz_name, days, today, limit=BACKFILL_DAYS_PER_VIEW):
    """Fetches up to `limit` missing days into `days`.

    Args:
        config: settings from config.ini.
        device_eui: SenseCAP device EUI.
        tz_name: IANA timezone name.
        days: stored summaries; updated in place.
        today: local date.
        limit: most days to fetch.

    Returns:
        True if anything was added (so the caller should save).
    """
    added = False
    for date in missing_days(days, today)[:limit]:
        try:
            days[date.isoformat()] = fetch_day(config, device_eui, date, tz_name)
            added = True
        except Exception:
            break  # SenseCAP is struggling; try again next view.
    return added


def compute_records(days):
    """The records across a set of day summaries.

    Args:
        days: dict of "YYYY-MM-DD" -> summary dict (stored days, plus today's
            if the caller added it).

    Returns:
        dict with "high", "low", "gust", "wettest" — each (value, date
        string) or None — plus "since" (earliest date with any data, or None)
        and "day_count" (days with data). "wettest" ignores rainless days.
    """
    best = {"high": None, "low": None, "gust": None, "wettest": None}
    dated = sorted((date, s) for date, s in days.items() if isinstance(s, dict) and s)
    for date, s in dated:
        for key, field, better in (
            ("high", "tmax", lambda a, b: a > b),
            ("low", "tmin", lambda a, b: a < b),
            ("gust", "gust", lambda a, b: a > b),
            ("wettest", "rain", lambda a, b: a > b),
        ):
            value = s.get(field)
            if value is None or (key == "wettest" and value <= 0):
                continue
            if best[key] is None or better(value, best[key][0]):
                best[key] = (value, date)
    best["since"] = dated[0][0] if dated else None
    best["day_count"] = len(dated)
    return best


def month_degree_days(days, today):
    """Heating/cooling degree days so far this month.

    Args:
        days: day summaries (stored plus today's).
        today: local date; days of its month up to and including it count.

    Returns:
        (heating, cooling) in °C·days, summed over the month's days that have
        both a high and a low.
    """
    from _derived import degree_days

    heating = cooling = 0.0
    prefix = today.strftime("%Y-%m-")
    for date, s in days.items():
        if date.startswith(prefix) and date <= today.isoformat() and "tmax" in s and "tmin" in s:
            h, c = degree_days(s["tmin"], s["tmax"])
            heating, cooling = heating + h, cooling + c
    return heating, cooling


def get_records(config, device_eui, tz_name, today_summary, now_s=None):
    """Loads, backfills, saves and evaluates a device's records.

    Args:
        config: settings from config.ini.
        device_eui: SenseCAP device EUI.
        tz_name: IANA timezone name.
        today_summary: today's summary so far (see `summarize_day`), or {}.
        now_s: Unix time, seconds; defaults to now.

    Returns:
        `compute_records` output plus "month_hdd"/"month_cdd" (°C·days,
        from `month_degree_days`).
    """
    now_s = time.time() if now_s is None else now_s
    today = local_today(now_s, tz_name)
    days = load_days(device_eui)
    if backfill(config, device_eui, tz_name, days, today):
        save_days(device_eui, days)
    merged = dict(days)
    if today_summary:
        merged[today.isoformat()] = today_summary
    result = compute_records(merged)
    result["month_hdd"], result["month_cdd"] = month_degree_days(merged, today)
    return result
