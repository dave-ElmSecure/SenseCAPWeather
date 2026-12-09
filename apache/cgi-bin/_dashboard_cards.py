#!/usr/bin/env python3
"""HTML for current_weather.py's extra cards: Sun & Moon, Derived, Records, Wind Rose and Radar.

Each `render_*` function returns one self-contained HTML fragment (a
`<section class="card">`) built from data the page already has, or that its
own module computes locally. All of them degrade to a short "unavailable"
note rather than raising, so a missing position or a failed fetch never
breaks the rest of the dashboard.
"""
import datetime
import html
import json
import math
import time
from zoneinfo import ZoneInfo

import _astronomy as astronomy
import _i18n as i18n
import _derived as derived
import _wind_rose as wind_rose
from _weather_readings import SPEED_CONVERTERS, format_reading

# RainViewer's public radar API (https://www.rainviewer.com/api.html): the
# frame index the page's script fetches, and the deepest zoom its free
# tiles serve. Beyond that zoom, Leaflet upscales the zoom-7 tiles.
RAINVIEWER_MAPS_URL = "https://api.rainviewer.com/public/weather-maps.json"
RAINVIEWER_MAX_ZOOM = 7

# Leaflet, loaded from unpkg only on pages that show the radar card. Pinned
# with Subresource Integrity hashes from Leaflet's own download page.
LEAFLET_CSS = (
    '<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" '
    'integrity="sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=" crossorigin="">'
)
LEAFLET_JS = (
    '<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js" '
    'integrity="sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=" crossorigin=""></script>'
)


def _zone(tz_name):
    """ZoneInfo for a name, UTC if it's unknown."""
    try:
        return ZoneInfo(tz_name)
    except Exception:
        return datetime.timezone.utc


def format_clock(epoch_s, tz_name):
    """A local clock time, e.g. "7:34 AM".

    Args:
        epoch_s: Unix seconds, or None.
        tz_name: IANA timezone name.

    Returns:
        The time, or "—" for None.
    """
    if epoch_s is None:
        return "—"
    local = datetime.datetime.fromtimestamp(round(epoch_s / 60) * 60, _zone(tz_name))
    if i18n.language() != "en":
        # Every other supported language writes clock times on the 24-hour clock.
        return f"{local.hour}:{local.minute:02d}"
    return f"{local.hour % 12 or 12}:{local.minute:02d} {'AM' if local.hour < 12 else 'PM'}"


def format_day(date_text):
    """A stored "YYYY-MM-DD" date as "Jul 14, 2026".

    Args:
        date_text: ISO date string.

    Returns:
        The readable date, or the input unchanged if it doesn't parse.
    """
    try:
        d = datetime.date.fromisoformat(date_text)
    except (TypeError, ValueError):
        return date_text
    return i18n.full_date(d)


def format_duration(seconds):
    """A day length, e.g. "9h 46m".

    Args:
        seconds: duration, or None.

    Returns:
        "Xh Ym", or "—" for None.
    """
    if seconds is None:
        return "—"
    minutes = round(seconds / 60)
    return i18n.tf("{0}h {1}m", minutes // 60, f"{minutes % 60:02d}")


def _row(label, value, title=None):
    """One label/value line of a card.

    Args:
        label: left-hand English text (translated and escaped here).
        value: right-hand HTML (already escaped by the caller).
        title: optional English hover text (translated here).

    Returns:
        A `<div class="card-row">` string.
    """
    tip = f' title="{html.escape(i18n.t(title))}"' if title else ""
    return f'<div class="card-row"{tip}><span>{html.escape(i18n.t(label))}</span><span>{value}</span></div>'


def _card(title, body, extra_class=""):
    """Wraps a card body in its section and heading.

    Args:
        title: card heading, in English (translated here).
        body: inner HTML.
        extra_class: additional class names.

    Returns:
        A `<section class="card ...">` string.
    """
    return f'<section class="card {extra_class}"><h3>{html.escape(i18n.t(title))}</h3>{body}</section>'


def _unavailable(title, reason):
    """A card that just explains why it has nothing to show (both in English; translated here)."""
    return _card(title, f'<p class="card-note">{html.escape(i18n.t(reason))}</p>')


def moon_svg(elongation, size=44):
    """A drawing of the Moon's lit portion.

    The terminator is half an ellipse whose x-radius is |cos(elongation)| of
    the Moon's radius: on the far side of the centre line while the Moon is
    gibbous, on the near side while it's a crescent. Lit on the right while
    waxing (as seen from the northern hemisphere).

    Args:
        elongation: degrees east of the Sun, [0, 360) (0 new, 180 full).
        size: width/height, px.

    Returns:
        An inline `<svg>` string.
    """
    r = size / 2 - 1
    c = size / 2
    rx = abs(math.cos(math.radians(elongation))) * r
    waxing = elongation < 180
    gibbous = 90 < elongation < 270
    # Outer limb on the lit side, then back along the terminator.
    limb_sweep = 1 if waxing else 0
    term_sweep = (1 if gibbous else 0) if waxing else (0 if gibbous else 1)
    lit = (f"M{c:.1f},{c - r:.1f} A{r:.1f},{r:.1f} 0 0 {limb_sweep} {c:.1f},{c + r:.1f} "
           f"A{rx:.1f},{r:.1f} 0 0 {term_sweep} {c:.1f},{c - r:.1f} Z")
    return (f'<svg class="moon-icon" viewBox="0 0 {size} {size}" width="{size}" height="{size}" aria-hidden="true">'
            f'<circle cx="{c}" cy="{c}" r="{r:.1f}" class="moon-dark"/><path d="{lit}" class="moon-lit"/></svg>')


def render_sun_moon_card(lat, lon, tz_name, now_s=None):
    """The Sun & Moon card: sunrise/sunset, day length, moonrise/moonset, phase.

    Args:
        lat: station latitude, or None if SenseCAP has no position on file.
        lon: station longitude, or None.
        tz_name: IANA timezone the times are shown in.
        now_s: Unix seconds; defaults to now.

    Returns:
        The card's HTML.
    """
    title = "Sun & Moon"
    if lat is None or lon is None:
        return _unavailable(title, "Station position unavailable.")
    now_s = time.time() if now_s is None else now_s
    try:
        s = astronomy.sun_moon_summary(lat, lon, tz_name, now_s)
    except Exception:  # pragma: no cover - defensive
        return _unavailable(title, "Couldn't compute sun and moon times.")
    sun, moon, phase = s["sun"], s["moon"], s["phase"]

    def event(body, key, stuck_up, stuck_down):
        """A rise/set time, or why there isn't one today."""
        if body[key] is not None:
            return html.escape(format_clock(body[key], tz_name))
        if body["up_all_day"]:
            return html.escape(i18n.t(stuck_up))
        if body["down_all_day"]:
            return html.escape(i18n.t(stuck_down))
        return html.escape(i18n.t("None today"))

    rows = [
        _row("Sunrise", event(sun, "rise", "Up all day", "Down all day")),
        _row("Sunset", event(sun, "set", "Up all day", "Down all day")),
        _row("Day length", html.escape(format_duration(s["day_length_s"]))),
        _row("Moonrise", event(moon, "rise", "Up all day", "Down all day")),
        _row("Moonset", event(moon, "set", "Up all day", "Down all day")),
    ]
    next_full = datetime.datetime.fromtimestamp(s["next_full_s"], _zone(tz_name)).date().isoformat()
    next_new = datetime.datetime.fromtimestamp(s["next_new_s"], _zone(tz_name)).date().isoformat()
    phase_html = (
        f'<div class="moon-phase">{moon_svg(phase["elongation"])}'
        f'<div><div class="moon-name">{html.escape(i18n.t(phase["name"]))}</div>'
        f'<div class="card-note">'
        + html.escape(i18n.tf("{0}% lit · full {1} · new {2}", round(phase["illumination"] * 100),
                              format_day(next_full), format_day(next_new)))
        + '</div></div></div>'
    )
    return _card(title, "".join(rows) + phase_html)


def _temperature(value_c, units):
    """A °C value in the visitor's temperature unit."""
    return html.escape(format_reading("4097", value_c, "°C", units))


def _degree_days_text(heating_c_days, cooling_c_days, units):
    """Heating/cooling degree days in the visitor's temperature unit, e.g. "12.6 / 0.0 °F·d".

    Args:
        heating_c_days: heating degree days, °C·days.
        cooling_c_days: cooling degree days, °C·days.
        units: the visitor's display units.

    Returns:
        "<heating> / <cooling> <unit>", one decimal each.
    """
    scale, unit = (1.8, "°F·d") if units.get("temperature") == "fahrenheit" else (1.0, "°C·d")
    return f"{heating_c_days * scale:.1f} / {cooling_c_days * scale:.1f} {unit}"


def render_derived_card(values, extremes, lat, units, records=None, now_s=None, tz_name="UTC"):
    """The Derived card: heat index, wind chill, degree days and ET₀.

    Args:
        values: dict of measurement_id -> current float value (raw units).
        extremes: dict of measurement_id -> [min, max] over 24 hours (raw
            units), from `fetch_daily_summary`; may be {}.
        lat: station latitude (for ET₀), or None.
        units: the visitor's display units.
        records: `_records.get_records` output (for month-to-date degree
            days), or None.
        now_s: Unix seconds; defaults to now.
        tz_name: IANA timezone (for the day of year).

    Returns:
        The card's HTML.
    """
    now_s = time.time() if now_s is None else now_s
    air, humidity, wind = values.get("4097"), values.get("4098"), values.get("4105")
    heat = derived.heat_index_c(air, humidity)
    chill = derived.wind_chill_c(air, wind)
    rows = [
        _row("Heat index", _temperature(heat, units) if heat is not None else "—",
             "NWS heat index; defined at 80 °F (26.7 °C) and above"),
        _row("Wind chill", _temperature(chill, units) if chill is not None else "—",
             "NWS wind chill; defined at 50 °F (10 °C) and below with wind of 3 mph or more"),
    ]
    low_high = extremes.get("4097") if extremes else None
    if low_high:
        hdd, cdd = derived.degree_days(low_high[0], low_high[1])
        rows.append(_row("Heat / cool deg. days", _degree_days_text(hdd, cdd, units),
                         "Heating / cooling degree days from the last 24 hours' mean temperature, 65 °F (18.3 °C) base"))
        if lat is not None:
            day_of_year = datetime.datetime.fromtimestamp(now_s, _zone(tz_name)).timetuple().tm_yday
            et0 = derived.hargreaves_et0(low_high[0], low_high[1], lat, day_of_year)
            rows.append(_row("ET₀ (Hargreaves)", html.escape(i18n.tf("{0} mm/day", f"{et0:.1f}")),
                             "Reference evapotranspiration from the last 24 hours' temperature range"))
    if records and records.get("day_count"):
        rows.append(_row("Deg. days this month", _degree_days_text(records["month_hdd"], records["month_cdd"], units),
                         "Heating / cooling degree days so far this month"))
    return _card("Derived", "".join(rows))


def render_records_card(records, units):
    """The Records card: highest/lowest temperature, top gust, wettest day.

    Args:
        records: `_records.get_records` output, or None if it failed.
        units: the visitor's display units.

    Returns:
        The card's HTML.
    """
    title = "Records"
    if not records or not records.get("day_count"):
        return _unavailable(title, "Building history from SenseCAP — check back after a few page views.")

    def line(key, formatter):
        """One record's value and date, or a dash."""
        entry = records.get(key)
        if not entry:
            return "—"
        value, date = entry
        return f'{formatter(value)} <span class="card-date">{html.escape(format_day(date))}</span>'

    rows = [
        _row("Highest", line("high", lambda v: _temperature(v, units))),
        _row("Lowest", line("low", lambda v: _temperature(v, units))),
        _row("Top gust", line("gust", lambda v: html.escape(format_reading("4191", v, "m/s", units)))),
        _row("Wettest day", line("wettest", lambda v: f"{v:.1f} mm")),
    ]
    over = "Over {0} day since {1}." if records["day_count"] == 1 else "Over {0} days since {1}."
    note = f'<p class="card-note">{html.escape(i18n.tf(over, records["day_count"], format_day(records["since"])))}</p>'
    return _card(title, "".join(rows) + note)


def speed_band_labels(units):
    """Wind-rose legend labels in the visitor's speed unit.

    Args:
        units: the visitor's display units.

    Returns:
        One label per `wind_rose.SPEED_BANDS_MPS` band, e.g. "1–4 kn", "≥ 16 kn".
    """
    convert, suffix = SPEED_CONVERTERS.get(units.get("speed"), SPEED_CONVERTERS["metersPerSecond"])
    edges = [convert(v) for v in wind_rose.SPEED_BANDS_MPS]

    def fmt(v):
        """Whole numbers, except for tiny values."""
        return f"{v:.0f}" if v >= 10 or float(v).is_integer() else f"{v:.1f}"

    labels = [f"{fmt(a)}–{fmt(b)} {suffix}" for a, b in zip(edges, edges[1:])]
    labels.append(f"≥ {fmt(edges[-1])} {suffix}")
    return labels


def render_wind_rose_body(rose, units, range_key="24h"):
    """The Wind Rose card's contents for one range (no heading or picker).

    Also what wind_rose.py returns when the visitor picks another range.

    Args:
        rose: `_wind_rose.bin_pairs` output, or None.
        units: the visitor's display units.
        range_key: a `_wind_rose.RANGES` key, for the "no readings" note.

    Returns:
        HTML: the SVG and its summary line, or a note.
    """
    if not rose or not rose.get("total"):
        span = i18n.t({"24h": "24 hours", "7d": "7 days", "30d": "30 days"}.get(range_key, range_key))
        return f'<p class="card-note">{html.escape(i18n.tf("No wind readings in the last {0}.", span))}</p>'
    prevailing = wind_rose.prevailing_sector(rose)
    calm_pct = round(100 * rose["calm"] / rose["total"])
    prevailing_text = (i18n.tf("Mostly from {0}", i18n.t(wind_rose.SECTOR_NAMES[prevailing]))
                       if prevailing is not None else i18n.t("Calm"))
    summary = i18n.tf("{0} · calm {1}%", prevailing_text, calm_pct)
    return wind_rose.render_svg(rose, speed_band_labels(units)) + f'<p class="card-note">{html.escape(summary)}</p>'


def render_wind_rose_card(rose, units, device_eui=""):
    """The Wind Rose card: the last 24 hours, with a 24h / 7 days / 30 days picker.

    The 24-hour rose is rendered here from the page's own fetch. Picking
    another range fetches wind_rose.py's body for it and swaps it in; the
    choice is remembered in localStorage and re-applied on the next visit.

    Args:
        rose: the 24-hour `_wind_rose.bin_pairs` output, or None.
        units: the visitor's display units.
        device_eui: the station, passed through to wind_rose.py.

    Returns:
        The card's HTML, including its small script.
    """
    buttons = "".join(
        f'<button type="button" class="range-btn{" active" if key == "24h" else ""}" data-rose-range="{key}">'
        f'{html.escape(i18n.t(label))}</button>'
        for key, label in wind_rose.RANGE_LABELS.items()
    )
    config = json.dumps({"deviceEui": device_eui, "failed": i18n.t("Couldn’t load that range right now.")})
    script = f"""<script>
(function () {{
  // Swaps in wind_rose.py's rose for the picked range; remembers the pick.
  var CFG = {config}, KEY = 'windRoseRange';
  var card = document.currentScript.previousElementSibling;
  var body = card.querySelector('.rose-body'), initial = body.innerHTML, request = 0;
  var buttons = card.querySelectorAll('[data-rose-range]');
  function pick(range) {{
    buttons.forEach(function (b) {{ b.classList.toggle('active', b.dataset.roseRange === range); }});
    try {{ localStorage.setItem(KEY, range); }} catch (e) {{}}
    var mine = ++request;
    if (range === '24h') {{ body.innerHTML = initial; return; }}
    body.style.opacity = 0.5;
    fetch('wind_rose.py?device_eui=' + encodeURIComponent(CFG.deviceEui) + '&range=' + encodeURIComponent(range))
      .then(function (r) {{ if (!r.ok) {{ throw new Error(r.status); }} return r.text(); }})
      .then(function (html) {{ if (mine === request) {{ body.innerHTML = html; }} }})
      .catch(function () {{ if (mine === request) {{ var p = document.createElement('p'); p.className = 'card-note'; p.textContent = CFG.failed; body.replaceChildren(p); }} }})
      .then(function () {{ if (mine === request) {{ body.style.opacity = ''; }} }});
  }}
  buttons.forEach(function (b) {{ b.addEventListener('click', function () {{ pick(b.dataset.roseRange); }}); }});
  var saved = null;
  try {{ saved = localStorage.getItem(KEY); }} catch (e) {{}}
  if (saved && saved !== '24h' && card.querySelector('[data-rose-range="' + saved + '"]')) {{ pick(saved); }}
}})();
</script>"""
    return (f'<section class="card card-rose"><h3>{html.escape(i18n.t("Wind Rose"))}</h3>'
            f'<div class="rose-ranges">{buttons}</div>'
            f'<div class="rose-body">{render_wind_rose_body(rose, units)}</div></section>{script}')


def render_radar_section(lat, lon):
    """The Radar card: an animated RainViewer precipitation map around the station.

    Args:
        lat: station latitude, or None.
        lon: station longitude, or None.

    Returns:
        The section's HTML, including Leaflet and the script that loads
        RainViewer's frame list and steps through its past frames, or "" when
        there's no position to centre on.
    """
    if lat is None or lon is None:
        return ""
    config = json.dumps({
        "lat": lat, "lon": lon, "mapsUrl": RAINVIEWER_MAPS_URL, "maxZoom": RAINVIEWER_MAX_ZOOM,
        # The script's own text, translated server-side.
        "pause": i18n.t("Pause"), "play": i18n.t("Play"), "unavailable": i18n.t("Radar unavailable right now."),
        "credit": i18n.t("Weather data by RainViewer"),
    })
    return f"""<section class="card radar-card">
<div class="radar-head"><h3>{html.escape(i18n.t("Radar"))}</h3>
<div class="radar-controls"><button type="button" class="zoom-btn" id="radarPlay">{html.escape(i18n.t("Pause"))}</button>
<span class="card-note" id="radarTime"></span></div></div>
<div id="radarMap" class="radar-map"></div>
<p class="card-note" id="radarStatus" hidden></p>
</section>
{LEAFLET_CSS}
{LEAFLET_JS}
<script>
(function () {{
  // Station position and RainViewer settings, injected server-side.
  var CFG = {config};
  if (!window.L) {{ return; }}
  var map = L.map('radarMap', {{ zoomControl: true, attributionControl: true, maxZoom: 10, scrollWheelZoom: false }})
    .setView([CFG.lat, CFG.lon], 6);
  L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{
    maxZoom: 10, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
  }}).addTo(map);
  L.circleMarker([CFG.lat, CFG.lon], {{ radius: 5, weight: 2, color: '#fff', fillColor: '#2a78d6', fillOpacity: 1 }}).addTo(map);
  // One Leaflet layer per frame, all created as soon as the frame list
  // arrives so every frame starts loading at once (hidden at opacity 0).
  // A layer counts as ready after its 'load' event (every visible tile in)
  // and stops counting on 'loading' (a pan/zoom fetching new tiles); the
  // player only steps onto ready frames, so it never shows a half-loaded
  // or blank one. The list is reloaded every RELOAD_MS: RainViewer drops
  // frames older than about 2 hours, and this page doesn't reload itself.
  var RELOAD_MS = 10 * 60 * 1000, STEP_MS = 700, OPACITY = 0.7;
  var host = '', frames = [], layers = {{}}, current = null, timer = null, playing = true;
  var playBtn = document.getElementById('radarPlay');
  var timeEl = document.getElementById('radarTime');
  var statusEl = document.getElementById('radarStatus');
  function makeLayer(frame) {{
    // Colour scheme 2, smoothed, with snow shown — RainViewer's documented defaults.
    var layer = L.tileLayer(host + frame.path + '/256/{{z}}/{{x}}/{{y}}/2/1_1.png', {{
      opacity: 0, maxNativeZoom: CFG.maxZoom, maxZoom: 10, zIndex: 10,
      attribution: CFG.credit.replace('RainViewer', '<a href="https://www.rainviewer.com/" target="_blank" rel="noopener">RainViewer</a>')
    }});
    layer.ready = false;
    layer.on('loading', function () {{ layer.ready = false; }});
    layer.on('load', function () {{
      layer.ready = true;
      // Paused, or nothing on screen yet: jump to the newest ready frame.
      if (current === null || !playing) {{ showNewestReady(); }}
    }});
    layer.addTo(map);
    return layer;
  }}
  function show(path) {{
    if (current && layers[current] && current !== path) {{ layers[current].setOpacity(0); }}
    current = path;
    layers[path].setOpacity(OPACITY);
    for (var i = 0; i < frames.length; i++) {{
      if (frames[i].path === path) {{
        timeEl.textContent = new Date(frames[i].time * 1000).toLocaleTimeString([], {{ hour: 'numeric', minute: '2-digit' }});
      }}
    }}
  }}
  function showNewestReady() {{
    for (var i = frames.length - 1; i >= 0; i--) {{
      if (layers[frames[i].path].ready) {{ show(frames[i].path); return; }}
    }}
  }}
  function step() {{
    var start = frames.length - 1;
    for (var k = 0; k < frames.length; k++) {{ if (frames[k].path === current) {{ start = k; }} }}
    for (var offset = 1; offset <= frames.length; offset++) {{
      var frame = frames[(start + offset) % frames.length];
      if (layers[frame.path].ready) {{ show(frame.path); return; }}
    }}
  }}
  function applyFrames(data) {{
    var next = (data.radar && data.radar.past) || [];
    if (!next.length) {{ throw new Error('no frames'); }}
    var keep = {{}};
    next.forEach(function (f) {{ keep[f.path] = true; }});
    Object.keys(layers).forEach(function (path) {{
      if (!keep[path] || data.host !== host) {{
        map.removeLayer(layers[path]);
        delete layers[path];
        if (current === path) {{ current = null; }}
      }}
    }});
    host = data.host;
    frames = next;
    frames.forEach(function (f) {{ if (!layers[f.path]) {{ layers[f.path] = makeLayer(f); }} }});
    if (current === null || !playing) {{ showNewestReady(); }}
  }}
  function load() {{
    return fetch(CFG.mapsUrl).then(function (r) {{ return r.json(); }}).then(applyFrames);
  }}
  function setPlaying(on) {{
    playing = on;
    playBtn.textContent = on ? CFG.pause : CFG.play;
    clearInterval(timer);
    timer = on ? setInterval(step, STEP_MS) : null;
    if (!on) {{ showNewestReady(); }}
  }}
  playBtn.addEventListener('click', function () {{ setPlaying(!playing); }});
  load().then(function () {{
    setPlaying(true);
    // A failed reload keeps the frames already on screen.
    setInterval(function () {{ load().catch(function () {{}}); }}, RELOAD_MS);
  }}).catch(function () {{
    statusEl.textContent = CFG.unavailable;
    statusEl.hidden = false;
    playBtn.hidden = true;
  }});
}})();
</script>"""
