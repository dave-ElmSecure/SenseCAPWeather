#!/usr/bin/env python3
"""Small inline SVG icon set for the graphical weather dashboard.

Self-contained (no icon font / CDN — the CGI host may not have internet
access), stroke-based, 24x24 viewBox, colored via currentColor so the
surrounding CSS controls color per light/dark mode.
"""

# Maps an icon key (as used by _measurements.ICON_KEYS and the NWS
# shortForecast-to-icon mapping in _forecast.py) to the inner SVG markup
# (path/line/circle elements only — no <svg> wrapper) for that icon. Each
# body is designed against a 24x24 viewBox with 1.8 stroke-width, and relies
# on the wrapping <svg> (built by render_icon() below) for its stroke/fill
# attributes. "circle" is the generic fallback icon used for any key not
# present here.
_ICON_BODIES = {
    "thermometer": (
        '<path d="M14 4a2 2 0 0 0-4 0v10.5a4 4 0 1 0 4 0V4Z"/>'
        '<line x1="12" y1="7" x2="12" y2="14"/>'
    ),
    "droplet": '<path d="M12 2s6 7.6 6 12a6 6 0 0 1-12 0c0-4.4 6-12 6-12Z"/>',
    "gauge": (
        '<path d="M4 13a8 8 0 1 1 16 0"/>'
        '<path d="M12 13l4-3.2"/>'
        '<circle cx="12" cy="13" r="1" fill="currentColor" stroke="none"/>'
    ),
    "compass": (
        '<circle cx="12" cy="12" r="9"/>'
        '<path d="M12 5v6.5"/>'
        '<path d="M12 5l-2.1 3.6h4.2L12 5Z" fill="currentColor" stroke="none"/>'
    ),
    "wind": (
        '<path d="M3 8h10.5a2.5 2.5 0 1 0-2.5-2.5"/>'
        '<path d="M3 12.5h14a2.5 2.5 0 1 1-2.5 2.5"/>'
        '<path d="M3 17h8a2 2 0 1 1-2 2"/>'
    ),
    "rain": (
        '<path d="M7 16a4 4 0 0 1 .7-7.9 5.5 5.5 0 0 1 10.6 1.9A3.5 3.5 0 0 1 17.5 17H7Z"/>'
        '<line x1="9" y1="19" x2="9" y2="21"/>'
        '<line x1="13" y1="19" x2="13" y2="21"/>'
        '<line x1="17" y1="19" x2="17" y2="21"/>'
    ),
    "sun": (
        '<circle cx="12" cy="12" r="4"/>'
        '<line x1="12" y1="2" x2="12" y2="5"/>'
        '<line x1="12" y1="19" x2="12" y2="22"/>'
        '<line x1="2" y1="12" x2="5" y2="12"/>'
        '<line x1="19" y1="12" x2="22" y2="12"/>'
        '<line x1="4.9" y1="4.9" x2="7" y2="7"/>'
        '<line x1="17" y1="17" x2="19.1" y2="19.1"/>'
        '<line x1="4.9" y1="19.1" x2="7" y2="17"/>'
        '<line x1="17" y1="7" x2="19.1" y2="4.9"/>'
    ),
    "circle": (
        '<circle cx="12" cy="12" r="9"/>'
        '<line x1="12" y1="8" x2="12" y2="13"/>'
        '<circle cx="12" cy="16" r="0.6" fill="currentColor" stroke="none"/>'
    ),
    # --- Forecast condition icons (NWS shortForecast text -> icon key) ---
    "cloud": '<path d="M6 18a4 4 0 0 1 .7-7.9 5 5 0 0 1 9.6 1.9A3.3 3.3 0 0 1 16.5 18H6Z"/>',
    "moon": '<path d="M15 3a7 7 0 1 0 6 10.9A7 7 0 0 1 15 3Z"/>',
    "cloud-sun": (
        '<circle cx="9" cy="7" r="2.4"/>'
        '<path d="M9 2.6v1.4M4.9 7h1.4M5.9 4l.9.9M12.1 4l-.9.9"/>'
        '<path d="M6 18a4 4 0 0 1 .7-7.6 5 5 0 0 1 9.4 2A3.3 3.3 0 0 1 16.5 18H6Z"/>'
    ),
    "cloud-moon": (
        '<path d="M14.5 3.4a4.3 4.3 0 1 0 3.5 6.7 4.3 4.3 0 0 1-3.5-6.7Z"/>'
        '<path d="M6 18a4 4 0 0 1 .7-7.6 5 5 0 0 1 9.4 2A3.3 3.3 0 0 1 16.5 18H6Z"/>'
    ),
    "snow": (
        '<path d="M6 13a4 4 0 0 1 .7-7.9 5 5 0 0 1 9.6 1.9A3.3 3.3 0 0 1 16.5 13H6Z"/>'
        '<line x1="8" y1="17" x2="8" y2="17.01"/>'
        '<line x1="12" y1="19" x2="12" y2="19.01"/>'
        '<line x1="16" y1="17" x2="16" y2="17.01"/>'
        '<line x1="10" y1="21" x2="10" y2="21.01"/>'
    ),
    "storm": (
        '<path d="M6 13a4 4 0 0 1 .7-7.9 5 5 0 0 1 9.6 1.9A3.3 3.3 0 0 1 16.5 13H6Z"/>'
        '<path d="M11.5 13 9 17h3l-2.5 4"/>'
    ),
    "fog": (
        '<line x1="4" y1="7" x2="20" y2="7"/>'
        '<line x1="4" y1="11" x2="20" y2="11"/>'
        '<line x1="4" y1="15" x2="16" y2="15"/>'
        '<line x1="4" y1="19" x2="12" y2="19"/>'
    ),
    # Floating particulates, for the Air Quality tile.
    "particles": (
        '<circle cx="7" cy="8" r="1.6" fill="currentColor" stroke="none"/>'
        '<circle cx="14" cy="6" r="1.1" fill="currentColor" stroke="none"/>'
        '<circle cx="17" cy="12" r="1.8" fill="currentColor" stroke="none"/>'
        '<circle cx="9" cy="14" r="1.3" fill="currentColor" stroke="none"/>'
        '<circle cx="15" cy="18" r="1.5" fill="currentColor" stroke="none"/>'
        '<circle cx="6" cy="18" r="1" fill="currentColor" stroke="none"/>'
    ),
}


def render_icon(key, rotation=None, size=28):
    """Render one icon as a self-contained inline <svg> element.

    Args:
        key: which icon to render; must be a key in `_ICON_BODIES` (e.g.
            "thermometer", "wind", "rain"). Any key not present falls back
            to the generic "circle" icon rather than raising.
        rotation: degrees (any numeric value; typically 0-360) to spin the
            icon in place around its center via a CSS `transform: rotate()`
            — used for the wind-direction compass needle. None (the
            default) leaves the icon unrotated.
        size: rendered width/height in CSS pixels, applied equally to both
            dimensions since every icon body is drawn on a square 24x24
            viewBox. Defaults to 28.

    Returns:
        A complete `<svg>...</svg>` string, filled with `fill="none"` and
        outlined with `stroke="currentColor"` so the surrounding CSS
        controls its color (enabling light/dark mode to just work).
    """
    body = _ICON_BODIES.get(key, _ICON_BODIES["circle"])
    style = f' style="transform: rotate({rotation}deg)"' if rotation is not None else ""
    return (
        f'<svg viewBox="0 0 24 24" width="{size}" height="{size}" fill="none" '
        f'stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
        f'stroke-linejoin="round" aria-hidden="true"{style}>{body}</svg>'
    )
