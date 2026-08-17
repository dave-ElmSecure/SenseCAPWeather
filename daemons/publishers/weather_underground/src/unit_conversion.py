#!/usr/bin/env python3
"""SenseCAP-to-PWS unit conversion for the Weather Underground Publisher.

Weather Underground's `PWS Upload Protocol
<https://support.weather.com/s/article/PWS-Upload-Protocol?language=en_US>`_
expects a fixed vocabulary of query-string fields (``tempf``, ``humidity``,
``baromin``, ...), each in specific (mostly Imperial) units. SenseCAP
reports its own fixed vocabulary of ``measurement_id``s (see
``apache/cgi-bin/_measurements.py``'s ``MEASUREMENT_LABELS``), each in
metric/SI units. This module is the single place that bridges the two,
satisfying weather_underground/REQUIREMENTS.md point 4 ("Prior to
publishing the data shall be converted from the units used by the SenseCAP
portal to those needed by the PWS protocol").

The conversion math itself (Celsius -> Fahrenheit, m/s -> mph/knots,
Pascals -> inHg/mmHg) mirrors ``apache/cgi-bin/_weather_readings.py``'s
converters — reimplemented rather than imported, same reasoning as
``daemons/poller/src/sensecap_client.py``'s docstring gives for
reimplementing rather than sharing code with the Apache CGI scripts: this
daemon and the Apache implementation are independent runtime targets that
happen to need the same arithmetic.

Not every SenseCAP measurement has a faithful PWS equivalent:
    * Light Intensity (``4099``, Lux) has no reliable conversion to PWS's
      ``solarradiation`` field (W/m^2) — the two aren't proportional in a
      fixed way (it depends on the light spectrum), so it's intentionally
      left unmapped rather than publishing a made-up figure. Consistent
      with this codebase's existing "degrade by omitting, not by
      guessing" philosophy (see e.g. ``current_weather.py``'s Air Quality
      tile, silently omitted rather than shown with fabricated data, when
      the station has no registered position).
    * Rain Accumulation (``4213``, mm) is mapped to PWS's ``dailyrainin``
      on a best-effort basis: SenseCAP documents this as a running
      accumulation, not explicitly a "since local midnight" figure the way
      ``dailyrainin`` is defined, but it's the closest available field and
      is what most third-party PWS uploaders for non-Davis/Ambient
      stations do in practice.
"""


def as_float(value):
    """Coerces `value` to a float, tolerating SenseCAP's mixed JSON types.

    Args:
        value: A SenseCAP ``measurement_value`` — normally a number, but
            JSON round-tripping and some SenseCAP channels report these as
            strings, so this accepts either.

    Returns:
        float | None: The parsed value, or ``None`` if `value` is missing
        or not numeric — treated as "no reading for this measurement
        right now" by every caller in this module, not as an error.
    """
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def celsius_to_fahrenheit(value):
    """Converts a SenseCAP Celsius reading (temperature or dew point) to °F.

    Used for both ``4097`` (Air Temperature) -> ``tempf`` and ``4202``
    (Dew Point Temperature) -> ``dewptf``, since PWS uses the same °F unit
    for both.
    """
    celsius = as_float(value)
    return None if celsius is None else round(celsius * 9 / 5 + 32, 1)


def mps_to_mph(value):
    """Converts a SenseCAP m/s wind reading to mph.

    Used for both ``4105`` (Wind Speed) -> ``windspeedmph`` and ``4191``
    (Peak Wind Gust) -> ``windgustmph``.
    """
    mps = as_float(value)
    return None if mps is None else round(mps * 2.236936, 1)


def pascals_to_inhg(value):
    """Converts SenseCAP's Pascal barometric pressure reading to inHg."""
    pascals = as_float(value)
    return None if pascals is None else round(pascals * 0.0002953, 2)


def mm_to_inches(value):
    """Converts a SenseCAP millimeter rainfall reading to inches.

    Used for both ``4113`` (Rainfall, hourly) -> ``rainin`` and ``4213``
    (Rain Accumulation) -> ``dailyrainin`` — see the module docstring for
    the caveat on the latter mapping.
    """
    mm = as_float(value)
    return None if mm is None else round(mm * 0.0393701, 2)


def bearing_passthrough(value):
    """Normalizes a SenseCAP wind-direction bearing for PWS's ``winddir``.

    Both sides already use the same unit (degrees, 0-360) — this only
    normalizes the range and rounds, it doesn't convert anything.
    """
    degrees = as_float(value)
    return None if degrees is None else round(degrees % 360, 1)


def numeric_passthrough(value):
    """Passes a SenseCAP reading through unchanged, just parsed as a float.

    Used for measurements where SenseCAP and PWS already agree on units:
    ``4098`` (Air Humidity, %) -> ``humidity`` and ``4190`` (UV Index) ->
    ``UV``.
    """
    return as_float(value)


#: Maps each SenseCAP ``measurement_id`` (see
#: ``apache/cgi-bin/_measurements.py``'s ``MEASUREMENT_LABELS``) this
#: daemon knows how to publish to its corresponding PWS Upload Protocol
#: field name and the converter function (all defined above) that turns a
#: raw SenseCAP ``measurement_value`` into the value PWS expects.
#: Measurement IDs with no entry here are silently ignored by
#: :func:`convert_readings_to_pws_fields` — see the module docstring for
#: why (``4099`` Light Intensity, most notably).
MEASUREMENT_TO_PWS_FIELD = {
    "4097": ("tempf", celsius_to_fahrenheit),  # Air Temperature: °C -> °F
    "4098": ("humidity", numeric_passthrough),  # Air Humidity: % -> % (as-is)
    "4101": ("baromin", pascals_to_inhg),  # Barometric Pressure: Pa -> inHg
    "4104": ("winddir", bearing_passthrough),  # Wind Direction: ° -> ° (normalized)
    "4105": ("windspeedmph", mps_to_mph),  # Wind Speed: m/s -> mph
    "4113": ("rainin", mm_to_inches),  # Rainfall (hourly): mm -> in
    "4190": ("UV", numeric_passthrough),  # UV Index: as-is
    "4191": ("windgustmph", mps_to_mph),  # Peak Wind Gust: m/s -> mph
    "4202": ("dewptf", celsius_to_fahrenheit),  # Dew Point Temperature: °C -> °F
    "4213": ("dailyrainin", mm_to_inches),  # Rain Accumulation: mm -> in
}


def convert_readings_to_pws_fields(data):
    """Converts a poller data-file's ``data`` array into PWS query fields.

    Args:
        data (list): The verbatim ``data`` array from
            ``/var/tmp/SenseCAP.data`` (see ``daemons/poller/README.md``'s
            "Output data file"), i.e. SenseCAP's own
            ``view_latest_telemetry_data`` shape: one entry ("channel")
            per measurement, each with a ``points`` list of
            ``{"measurement_id", "measurement_value", "time"}`` dicts.

    Returns:
        dict[str, float]: PWS Upload Protocol field name -> converted
        value, containing one entry per measurement in `data` that both
        (a) has an entry in :data:`MEASUREMENT_TO_PWS_FIELD` and (b)
        converts to a usable number. Measurements SenseCAP didn't report
        this cycle, measurements this daemon has no PWS mapping for, and
        values that fail to parse as numbers are all simply absent from
        the result — callers publish whatever fields are present rather
        than treating a partial reading as an error (mirrors
        ``render_air_quality_tile()``'s/``render_day_card()``'s
        degrade-by-omission approach elsewhere in this codebase). If a
        channel reports more than one point (unexpected for "latest
        telemetry", but not disallowed by the shape), the last one wins.
    """
    fields = {}
    for channel in data or []:
        for point in channel.get("points") or []:
            measurement_id = str(point.get("measurement_id"))
            mapping = MEASUREMENT_TO_PWS_FIELD.get(measurement_id)
            if mapping is None:
                continue
            field_name, convert_fn = mapping
            converted = convert_fn(point.get("measurement_value"))
            if converted is not None:
                fields[field_name] = converted
    return fields
