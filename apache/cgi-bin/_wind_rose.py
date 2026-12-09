#!/usr/bin/env python3
"""Wind rose: how often the wind blew from each direction, and how hard.

Feeds current_weather.py's "Wind Rose" card. Bins paired Wind Direction
(4104) and Wind Speed (4105) readings into SECTOR_COUNT compass sectors and
SPEED_BANDS_MPS speed bands, and renders that as an SVG of stacked wedges.
The card's default 24 hours come from the all-measurements fetch
`_weather_readings.fetch_daily_summary` already makes; its 7-day and
30-day views are fetched on demand by wind_rose.py through
`fetch_wind_rose`.

The native apps (Models/WindRose.swift, Models/WindRose.cs) and the
Indicator (indicator/main/ui/wind_rose.c) port the binning.
"""
import html
import json
import math
import time

import _i18n as i18n

# Compass sectors: 16, 22.5° each, sector 0 centred on north.
SECTOR_COUNT = 16

# Compass-point names of the 16 sectors, clockwise from north.
SECTOR_NAMES = ("N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
                "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW")

# Below this wind speed, m/s, the reading counts as calm (its direction is
# meaningless) and goes in the centre instead of a sector.
CALM_MPS = 0.5

# Lower edges of the speed bands, m/s: 0.5–2, 2–4, 4–6, 6–8, ≥ 8.
SPEED_BANDS_MPS = (0.5, 2.0, 4.0, 6.0, 8.0)

# Fill colour of each speed band, light (gentle) to dark (strong): one blue
# ramp, so the rose reads as "more ink = more wind" in both themes.
BAND_COLORS = ("#b9d4f5", "#86b5ec", "#4f93e0", "#2a6fc2", "#16488a")

# Largest time gap, ms, between a direction and a speed reading for them to
# count as the same report.
PAIR_TOLERANCE_MS = 60 * 1000

DIRECTION_ID = "4104"
SPEED_ID = "4105"


# The ranges the card offers: key -> (span in ms, list_telemetry_data
# `limit` per measurement). A station reports about every 5 minutes, so
# 30 days is ~8,640 readings at an exact 5 minutes (this station sends ~8,700) — more than HISTORY_RANGES' 6,000 cap for
# charts, which would silently cut the rose to ~21 days; 12,000 leaves
# room for stations that report a little more often.
RANGES = {
    "24h": (24 * 3600 * 1000, 600),
    "7d": (7 * 24 * 3600 * 1000, 3000),
    "30d": (30 * 24 * 3600 * 1000, 12000),
}

# Picker and heading labels for RANGES, in display order.
RANGE_LABELS = {"24h": "24h", "7d": "7 days", "30d": "30 days"}


def fetch_wind_rose(config, device_eui, range_key, now_ms=None):
    """Bins one range of wind readings, fetched from SenseCAP.

    Two list_telemetry_data requests (direction, then speed) — uncached,
    like the other history endpoints.

    Args:
        config: dict of settings loaded from config.ini.
        device_eui: the station.
        range_key: a RANGES key ("24h", "7d", "30d").
        now_ms: end of the window, epoch ms (defaults to now).

    Returns:
        `bin_pairs` output.

    Raises:
        common.ApiError: 400 for an unknown range, 502 if SenseCAP fails.
    """
    import _common as common
    import _records

    if range_key not in RANGES:
        raise common.ApiError(400, f"range must be one of {', '.join(RANGES)}")
    span_ms, limit = RANGES[range_key]
    end_ms = int(now_ms if now_ms is not None else time.time() * 1000)
    series = {}
    for measurement_id in (DIRECTION_ID, SPEED_ID):
        status, body = common.fetch_sensecap("list_telemetry_data", {
            "device_eui": device_eui,
            "measurement_id": measurement_id,
            "time_start": str(end_ms - span_ms),
            "time_end": str(end_ms),
            "limit": str(limit),
        }, config)
        if status != 200:
            raise common.ApiError(502, f"SenseCAP returned HTTP {status}")
        payload = json.loads(body)
        if str(payload.get("code")) != "0":
            raise common.ApiError(502, payload.get("msg") or "SenseCAP returned an error")
        series.update(_records.series_by_measurement(payload))
    return wind_rose_from_series(series)


def pair_readings(series):
    """Matches each wind-speed reading with its direction reading.

    Args:
        series: dict of measurement_id -> [(epoch_ms, value)] ascending
            (see `_records.series_by_measurement`).

    Returns:
        list of (direction_degrees, speed_mps) pairs.
    """
    directions = series.get(DIRECTION_ID, [])
    pairs = []
    i = 0
    for t, speed in series.get(SPEED_ID, []):
        while i + 1 < len(directions) and abs(directions[i + 1][0] - t) <= abs(directions[i][0] - t):
            i += 1
        if directions and abs(directions[i][0] - t) <= PAIR_TOLERANCE_MS:
            pairs.append((directions[i][1], speed))
    return pairs


def bin_pairs(pairs):
    """Bins (direction, speed) pairs into sectors and speed bands.

    Args:
        pairs: list of (direction °, speed m/s).

    Returns:
        dict {"sectors": SECTOR_COUNT lists of len(SPEED_BANDS_MPS) counts,
        "calm": count below CALM_MPS, "total": all pairs}.
    """
    sectors = [[0] * len(SPEED_BANDS_MPS) for _ in range(SECTOR_COUNT)]
    calm = 0
    width = 360.0 / SECTOR_COUNT
    for direction, speed in pairs:
        if speed < CALM_MPS:
            calm += 1
            continue
        sector = int(((direction % 360) + width / 2) // width) % SECTOR_COUNT
        band = max(i for i, low in enumerate(SPEED_BANDS_MPS) if speed >= low)
        sectors[sector][band] += 1
    return {"sectors": sectors, "calm": calm, "total": len(pairs)}


def wind_rose_from_series(series):
    """`bin_pairs(pair_readings(series))` — the whole pipeline."""
    return bin_pairs(pair_readings(series))


def prevailing_sector(rose):
    """The sector the wind came from most often.

    Args:
        rose: `bin_pairs` output.

    Returns:
        Index into SECTOR_NAMES, or None if every reading was calm.
    """
    totals = [sum(s) for s in rose["sectors"]]
    return None if not any(totals) else totals.index(max(totals))


def _wedge(cx, cy, r0, r1, a0, a1):
    """SVG path data for one ring segment.

    Args:
        cx, cy: centre.
        r0, r1: inner and outer radius.
        a0, a1: start and end bearing, degrees clockwise from north.

    Returns:
        A closed path string.
    """
    def point(r, a):
        """Point at radius r, bearing a."""
        rad = math.radians(a)
        return cx + r * math.sin(rad), cy - r * math.cos(rad)

    x0, y0 = point(r1, a0)
    x1, y1 = point(r1, a1)
    x2, y2 = point(r0, a1)
    x3, y3 = point(r0, a0)
    return (f"M{x0:.1f},{y0:.1f} A{r1:.1f},{r1:.1f} 0 0 1 {x1:.1f},{y1:.1f} "
            f"L{x2:.1f},{y2:.1f} A{r0:.1f},{r0:.1f} 0 0 0 {x3:.1f},{y3:.1f} Z")


def render_svg(rose, band_labels, size=220):
    """The wind rose as inline SVG, plus its legend.

    Args:
        rose: `bin_pairs` output.
        band_labels: one label per speed band, already in the visitor's unit
            (e.g. "1–4 kn").
        size: SVG width/height, px.

    Returns:
        HTML string: an <svg> and a legend <div>. Petal length is each
        sector's share of the non-calm readings, scaled so the busiest
        sector reaches the edge; rings mark 25/50/75/100 % of that.
    """
    cx = cy = size / 2
    outer = size / 2 - 18
    inner = 6
    totals = [sum(s) for s in rose["sectors"]]
    peak = max(totals) or 1
    width = 360.0 / SECTOR_COUNT
    parts = [f'<svg class="wind-rose" viewBox="0 0 {size} {size}" role="img" aria-label="Wind rose">']
    for fraction in (0.25, 0.5, 0.75, 1.0):
        r = inner + (outer - inner) * fraction
        parts.append(f'<circle class="rose-ring" cx="{cx}" cy="{cy}" r="{r:.1f}"/>')
    for i, name in enumerate(("N", "E", "S", "W")):
        a = math.radians(i * 90)
        x, y = cx + (outer + 10) * math.sin(a), cy - (outer + 10) * math.cos(a)
        parts.append(f'<text class="rose-label" x="{x:.1f}" y="{y + 4:.1f}" text-anchor="middle">{html.escape(i18n.t(name))}</text>')
    for index, bands in enumerate(rose["sectors"]):
        a0, a1 = index * width - width / 2 + 1.5, index * width + width / 2 - 1.5
        r = inner
        for band, count in enumerate(bands):
            if not count:
                continue
            r_next = r + (outer - inner) * count / peak
            parts.append(f'<path d="{_wedge(cx, cy, r, r_next, a0, a1)}" fill="{BAND_COLORS[band]}">'
                         f'<title>{html.escape(i18n.t(SECTOR_NAMES[index]))}: {html.escape(band_labels[band])}, {count}</title></path>')
            r = r_next
    parts.append("</svg>")
    legend = "".join(
        f'<span class="rose-key"><i style="background:{color}"></i>{html.escape(label)}</span>'
        for color, label in zip(BAND_COLORS, band_labels)
    )
    parts.append(f'<div class="rose-legend">{legend}</div>')
    return "".join(parts)
