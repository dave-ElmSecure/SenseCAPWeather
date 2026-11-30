#!/usr/bin/env python3
"""Sunrise/sunset, moonrise/moonset and moon phase for the station's position.

Feeds current_weather.py's "Sun & Moon" card. Everything is computed
locally from the station's own SenseCAP position (see _device_position.py)
— no extra web service — with the low-precision solar and lunar formulas
from the Astronomical Almanac (as reproduced in Meeus, "Astronomical
Algorithms", and the USNO's published approximations): about 0.01° for the
Sun and 0.3° for the Moon, which puts rise/set times within a minute or
two — plenty for a dashboard.

Rise and set times are found the same way for both bodies, by sampling the
body's altitude every SAMPLE_STEP_S across the local calendar day and
bisecting each horizon crossing. That handles the cases closed-form
sunrise equations get wrong or skip: a Moon that doesn't rise (or set) on
a given day, and polar day/night.

The native apps (ios/macos/watch Models/Astronomy.swift, windows
Models/Astronomy.cs) and the Indicator (indicator/main/format/astronomy.c)
port this module line for line.
"""
import datetime
import math
from zoneinfo import ZoneInfo

# Julian Day of the J2000.0 epoch (2000-01-01 12:00 TT), the zero point of
# every series below. Fixed.
J2000 = 2451545.0

# Julian Day of the Unix epoch (1970-01-01 00:00 UTC). Fixed.
UNIX_EPOCH_JD = 2440587.5

# Altitude of the Sun's centre at rise/set, in degrees: −0.833° (34′ of
# atmospheric refraction plus the Sun's 16′ semidiameter), the standard
# almanac value.
SUN_HORIZON_DEG = -0.833

# Spacing of the altitude samples used to find rise/set crossings, in
# seconds: 10 minutes (145 samples a day). Each crossing is then refined
# by bisection to about SAMPLE_STEP_S / 2**BISECT_STEPS (~19 s).
SAMPLE_STEP_S = 600

# Bisection rounds applied to each crossing found. 5 rounds of a 600 s
# bracket leaves ~19 s of uncertainty, below the 1-minute display precision.
BISECT_STEPS = 5

# The eight conventional moon-phase names, each covering a 45° slice of
# the Moon's elongation from the Sun (0° = new, 180° = full), centred on
# 0°, 45°, 90°, ... so "Full Moon" spans 157.5°–202.5°.
PHASE_NAMES = (
    "New Moon", "Waxing Crescent", "First Quarter", "Waxing Gibbous",
    "Full Moon", "Waning Gibbous", "Last Quarter", "Waning Crescent",
)


def julian_day(epoch_s):
    """Converts Unix time to a Julian Day.

    Args:
        epoch_s: seconds since 1970-01-01 00:00 UTC (int or float).

    Returns:
        The Julian Day (float), e.g. 2451545.0 for 2000-01-01 12:00 UTC.
    """
    return epoch_s / 86400.0 + UNIX_EPOCH_JD


def _norm360(degrees):
    """Wraps an angle into [0, 360).

    Args:
        degrees: any angle, degrees.

    Returns:
        The equivalent angle in [0, 360).
    """
    return degrees % 360.0


def _sin_d(degrees):
    """sin() of an angle given in degrees."""
    return math.sin(math.radians(degrees))


def _cos_d(degrees):
    """cos() of an angle given in degrees."""
    return math.cos(math.radians(degrees))


def sun_ecliptic_longitude(jd):
    """The Sun's apparent ecliptic longitude.

    Args:
        jd: Julian Day.

    Returns:
        Longitude in degrees, [0, 360). (The Sun's ecliptic latitude is
        taken as 0.)
    """
    n = jd - J2000
    mean_longitude = 280.460 + 0.9856474 * n
    mean_anomaly = 357.528 + 0.9856003 * n
    return _norm360(mean_longitude + 1.915 * _sin_d(mean_anomaly) + 0.020 * _sin_d(2 * mean_anomaly))


def moon_ecliptic(jd):
    """The Moon's geocentric ecliptic position and horizontal parallax.

    The Astronomical Almanac's low-precision lunar series (six longitude
    terms, four latitude terms, five parallax terms).

    Args:
        jd: Julian Day.

    Returns:
        (longitude, latitude, parallax), all degrees; longitude in
        [0, 360), latitude within about ±5.3°, parallax about 0.9°–1.0°.
    """
    t = (jd - J2000) / 36525.0
    longitude = (
        218.32 + 481267.881 * t
        + 6.29 * _sin_d(135.0 + 477198.87 * t)
        - 1.27 * _sin_d(259.3 - 413335.36 * t)
        + 0.66 * _sin_d(235.7 + 890534.22 * t)
        + 0.21 * _sin_d(269.9 + 954397.74 * t)
        - 0.19 * _sin_d(357.5 + 35999.05 * t)
        - 0.11 * _sin_d(186.5 + 966404.03 * t)
    )
    latitude = (
        5.13 * _sin_d(93.3 + 483202.02 * t)
        + 0.28 * _sin_d(228.2 + 960400.89 * t)
        - 0.28 * _sin_d(318.3 + 6003.15 * t)
        - 0.17 * _sin_d(217.6 - 407332.21 * t)
    )
    parallax = (
        0.9508
        + 0.0518 * _cos_d(135.0 + 477198.87 * t)
        + 0.0095 * _cos_d(259.3 - 413335.36 * t)
        + 0.0078 * _cos_d(235.7 + 890534.22 * t)
        + 0.0028 * _cos_d(269.9 + 954397.74 * t)
    )
    return _norm360(longitude), latitude, parallax


def _obliquity(jd):
    """Obliquity of the ecliptic, degrees (about 23.44°)."""
    return 23.439 - 0.0000004 * (jd - J2000)


def ecliptic_to_equatorial(longitude, latitude, jd):
    """Converts ecliptic coordinates to right ascension/declination.

    Args:
        longitude: ecliptic longitude, degrees.
        latitude: ecliptic latitude, degrees.
        jd: Julian Day (for the obliquity).

    Returns:
        (right_ascension, declination), degrees; RA in [0, 360), Dec in
        [−90, 90].
    """
    eps = _obliquity(jd)
    ra = math.degrees(math.atan2(
        _sin_d(longitude) * _cos_d(eps) - math.tan(math.radians(latitude)) * _sin_d(eps),
        _cos_d(longitude),
    ))
    dec = math.degrees(math.asin(
        _sin_d(latitude) * _cos_d(eps) + _cos_d(latitude) * _sin_d(eps) * _sin_d(longitude)
    ))
    return _norm360(ra), dec


def _gmst(jd):
    """Greenwich mean sidereal time, degrees [0, 360)."""
    return _norm360(280.46061837 + 360.98564736629 * (jd - J2000))


def altitude(right_ascension, declination, jd, lat, lon):
    """A body's geocentric altitude above the horizon.

    Args:
        right_ascension: degrees.
        declination: degrees.
        jd: Julian Day.
        lat: observer latitude, degrees north.
        lon: observer longitude, degrees east.

    Returns:
        Altitude in degrees, [−90, 90].
    """
    hour_angle = _gmst(jd) + lon - right_ascension
    sin_alt = _sin_d(lat) * _sin_d(declination) + _cos_d(lat) * _cos_d(declination) * _cos_d(hour_angle)
    return math.degrees(math.asin(max(-1.0, min(1.0, sin_alt))))


def sun_altitude_above_horizon(epoch_s, lat, lon):
    """How far the Sun's centre is above its rise/set altitude.

    Args:
        epoch_s: Unix time, seconds.
        lat: latitude, degrees north.
        lon: longitude, degrees east.

    Returns:
        Altitude minus SUN_HORIZON_DEG, degrees: positive while the Sun is up.
    """
    jd = julian_day(epoch_s)
    ra, dec = ecliptic_to_equatorial(sun_ecliptic_longitude(jd), 0.0, jd)
    return altitude(ra, dec, jd, lat, lon) - SUN_HORIZON_DEG


def moon_altitude_above_horizon(epoch_s, lat, lon):
    """How far the Moon's centre is above its rise/set altitude.

    The Moon's rise/set altitude is 0.7275 × parallax − 0.5667°: the
    parallax lowers the topocentric Moon, refraction (34′) raises it, and
    its upper limb is what's seen to rise. About +0.13°.

    Args:
        epoch_s: Unix time, seconds.
        lat: latitude, degrees north.
        lon: longitude, degrees east.

    Returns:
        Geocentric altitude minus that rise/set altitude, degrees:
        positive while the Moon is up.
    """
    jd = julian_day(epoch_s)
    longitude, latitude, parallax = moon_ecliptic(jd)
    ra, dec = ecliptic_to_equatorial(longitude, latitude, jd)
    return altitude(ra, dec, jd, lat, lon) - (0.7275 * parallax - 0.5667)


def _bisect(fn, t0, t1, rising):
    """Narrows a horizon crossing bracketed by [t0, t1].

    Args:
        fn: altitude-above-horizon function of Unix time.
        t0: bracket start (fn on the "before" side).
        t1: bracket end (fn on the "after" side).
        rising: True for a rise (fn goes − to +), False for a set.

    Returns:
        The crossing time, Unix seconds, to within (t1 − t0) / 2**BISECT_STEPS.
    """
    for _ in range(BISECT_STEPS):
        mid = (t0 + t1) / 2
        above = fn(mid) > 0
        if above == rising:
            t1 = mid
        else:
            t0 = mid
    return (t0 + t1) / 2


def rise_set(fn, start_s, end_s):
    """The first rise and first set of a body within a time window.

    Args:
        fn: altitude-above-horizon function of Unix time (see
            sun_altitude_above_horizon / moon_altitude_above_horizon).
        start_s: window start, Unix seconds (local midnight).
        end_s: window end, Unix seconds (the next local midnight).

    Returns:
        dict {"rise": float | None, "set": float | None, "up_all_day":
        bool, "down_all_day": bool}. A time is None when that event
        doesn't happen in the window; the two flags say which way it's
        stuck when neither does.
    """
    rise = setting = None
    t_prev = start_s
    above_prev = fn(start_s) > 0
    seen_above = above_prev
    t = start_s
    while t < end_s:
        t = min(t + SAMPLE_STEP_S, end_s)
        above = fn(t) > 0
        seen_above = seen_above or above
        if above and not above_prev and rise is None:
            rise = _bisect(fn, t_prev, t, rising=True)
        elif above_prev and not above and setting is None:
            setting = _bisect(fn, t_prev, t, rising=False)
        t_prev, above_prev = t, above
    return {
        "rise": rise,
        "set": setting,
        "up_all_day": rise is None and setting is None and seen_above,
        "down_all_day": rise is None and setting is None and not seen_above,
    }


def moon_phase(epoch_s):
    """The Moon's phase at a moment.

    Args:
        epoch_s: Unix time, seconds.

    Returns:
        dict {"elongation": degrees [0, 360) east of the Sun (0 new, 180
        full), "illumination": fraction lit 0–1, "name": one of
        PHASE_NAMES, "waxing": bool}.
    """
    jd = julian_day(epoch_s)
    elongation = _norm360(moon_ecliptic(jd)[0] - sun_ecliptic_longitude(jd))
    return {
        "elongation": elongation,
        "illumination": (1 - _cos_d(elongation)) / 2,
        "name": PHASE_NAMES[int(((elongation + 22.5) % 360) // 45)],
        "waxing": elongation < 180,
    }


def next_phase_time(epoch_s, target_elongation):
    """When the Moon next reaches an elongation (180 = full, 0 = new).

    Steps forward 6 hours at a time until the elongation passes the target,
    then bisects to the minute.

    Args:
        epoch_s: Unix time to search from, seconds.
        target_elongation: 0 (new) or 180 (full), degrees.

    Returns:
        Unix seconds of the next such moment, within 35 days.
    """
    def offset(t):
        """Elongation minus target, wrapped to (−180, 180]."""
        return (moon_phase(t)["elongation"] - target_elongation + 180) % 360 - 180

    step = 6 * 3600
    t0 = epoch_s
    o0 = offset(t0)
    for _ in range(int(35 * 86400 / step)):
        t1 = t0 + step
        o1 = offset(t1)
        if o0 < 0 <= o1:
            for _ in range(10):
                mid = (t0 + t1) / 2
                if offset(mid) < 0:
                    t0 = mid
                else:
                    t1 = mid
            return (t0 + t1) / 2
        t0, o0 = t1, o1
    return t0


def local_day_bounds(epoch_s, tz_name):
    """The local calendar day containing a moment.

    Args:
        epoch_s: Unix time, seconds.
        tz_name: IANA timezone name (falls back to UTC if unknown).

    Returns:
        (start_s, end_s): Unix seconds of that day's local midnight and the
        next one (23 or 25 hours apart on DST change days).
    """
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = datetime.timezone.utc
    local = datetime.datetime.fromtimestamp(epoch_s, tz)
    start = datetime.datetime(local.year, local.month, local.day, tzinfo=tz)
    following = start.date() + datetime.timedelta(days=1)
    end = datetime.datetime(following.year, following.month, following.day, tzinfo=tz)
    return start.timestamp(), end.timestamp()


def sun_moon_summary(lat, lon, tz_name, now_s):
    """Everything the "Sun & Moon" card shows, for the local day containing `now_s`.

    Args:
        lat: station latitude, degrees north.
        lon: station longitude, degrees east.
        tz_name: IANA timezone the day is reckoned in.
        now_s: the current Unix time, seconds.

    Returns:
        dict with "sun" and "moon" (each a `rise_set` dict), "day_length_s"
        (seconds between sunrise and sunset, 86400 for polar day, 0 for
        polar night, or None if only one of the two happens today),
        "phase" (a `moon_phase` dict at `now_s`), "next_full_s" and
        "next_new_s" (Unix seconds).
    """
    start, end = local_day_bounds(now_s, tz_name)
    sun = rise_set(lambda t: sun_altitude_above_horizon(t, lat, lon), start, end)
    moon = rise_set(lambda t: moon_altitude_above_horizon(t, lat, lon), start, end)
    if sun["rise"] is not None and sun["set"] is not None and sun["set"] > sun["rise"]:
        day_length = sun["set"] - sun["rise"]
    elif sun["up_all_day"]:
        day_length = 86400
    elif sun["down_all_day"]:
        day_length = 0
    else:
        day_length = None
    return {
        "sun": sun,
        "moon": moon,
        "day_length_s": day_length,
        "phase": moon_phase(now_s),
        "next_full_s": next_phase_time(now_s, 180),
        "next_new_s": next_phase_time(now_s, 0),
    }
