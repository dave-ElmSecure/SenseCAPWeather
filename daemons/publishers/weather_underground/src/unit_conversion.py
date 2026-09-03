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
    * Rain Accumulation (``4213``, mm) is SenseCAP's running rain total
      *since the station was last reset* — not scoped to any particular
      day — whereas PWS's ``dailyrainin`` is specifically defined as rain
      since local midnight. Because of that mismatch, ``4213`` is
      deliberately absent from :data:`MEASUREMENT_TO_PWS_FIELD` below
      (the same way ``dewptf`` is absent — see below): it can't be turned
      into ``dailyrainin`` by a stateless per-value converter the way
      every other row in that table can. Instead,
      :func:`convert_readings_to_pws_fields` hands the raw value off to a
      caller-supplied :class:`daily_rain_tracker.DailyRainTracker`, which
      watches it over time and derives the local-midnight-scoped total —
      see that module's docstring for the full accounting (day rollovers,
      mid-day station resets, and why the result can never be negative).

PWS's ``dewptf`` field is *not* filled in from SenseCAP's own Dew Point
Temperature measurement (``4202``) — instead, :func:`dewpoint_fahrenheit`
computes it directly from Air Temperature (``4097``) and Air Humidity
(``4098``) using the Magnus-Tetens approximation, the same general-purpose
formula most weather software (and SenseCAP's own portal, presumably)
already uses to derive dew point from temperature/humidity in the first
place. Computing it here rather than relaying ``4202`` keeps this figure
independent of whatever SenseCAP's own pipeline happens to do internally,
and means it degrades the same way every other computed/converted field in
this module does — quietly omitted if the inputs it needs aren't both
available this cycle, rather than raising or guessing.
"""
import math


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
    """Converts a SenseCAP Celsius temperature reading to °F.

    Used for ``4097`` (Air Temperature) -> ``tempf``, and internally by
    :func:`dewpoint_fahrenheit` to convert its own Celsius result.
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

    Used for ``4113`` (Rainfall, hourly) -> ``rainin`` via
    :data:`MEASUREMENT_TO_PWS_FIELD`, and also applied directly (not
    through that table) to the local-midnight-scoped daily total mm that
    :class:`daily_rain_tracker.DailyRainTracker` derives from ``4213``
    (Rain Accumulation) -> ``dailyrainin`` — see the module docstring for
    why ``4213`` needs that extra step rather than a straight per-value
    conversion.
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


#: Magnus-Tetens approximation constants (dimensionless / °C respectively),
#: valid for the range typical weather stations actually see
#: (0°C-60°C, RH > ~1%) to within about ±0.4°C. See dewpoint_celsius().
_MAGNUS_A = 17.27
_MAGNUS_B = 237.7


def dewpoint_celsius(temp_c, relative_humidity_pct):
    """Computes dew point (°C) from air temperature and relative humidity.

    Uses the Magnus-Tetens approximation of the underlying
    Clausius-Clapeyron relation between temperature and saturation vapor
    pressure — the standard formula most weather software uses to derive
    dew point when a sensor doesn't measure it directly:

        gamma = ln(RH / 100) + (a * T) / (b + T)
        Td    = (b * gamma) / (a - gamma)

    Args:
        temp_c: Air temperature in °C (SenseCAP measurement ``4097``) —
            any value ``as_float`` can parse.
        relative_humidity_pct: Relative humidity in percent, 0-100
            (SenseCAP measurement ``4098``) — any value ``as_float`` can
            parse.

    Returns:
        float | None: Dew point in °C, or ``None`` if either input is
        missing/unparseable, or humidity is zero or negative (undefined —
        ``ln(0)`` — and physically meaningless besides). Treated as "can't
        compute a dew point this cycle," not an error, same as every other
        conversion in this module.
    """
    temp = as_float(temp_c)
    humidity = as_float(relative_humidity_pct)
    if temp is None or humidity is None or humidity <= 0:
        return None
    # (b + T) is the Magnus denominator; it is only ever zero at exactly
    # T = -237.7 degC, which no real weather station reports but a faulty
    # or mis-scaled sensor could. Treated as "can't compute a dew point
    # this cycle" — the same degrade-by-omission every other guard in this
    # module uses — rather than letting a ZeroDivisionError escape and take
    # down the whole publish cycle for every *other* field too.
    if _MAGNUS_B + temp == 0:
        return None

    gamma = math.log(humidity / 100.0) + (_MAGNUS_A * temp) / (_MAGNUS_B + temp)
    denominator = _MAGNUS_A - gamma
    if denominator == 0:
        return None
    return (_MAGNUS_B * gamma) / denominator


def dewpoint_fahrenheit(temp_c, relative_humidity_pct):
    """Computes dew point (°F) for PWS's ``dewptf`` field.

    Args:
        temp_c: Air temperature in °C — see :func:`dewpoint_celsius`.
        relative_humidity_pct: Relative humidity in percent — see
            :func:`dewpoint_celsius`.

    Returns:
        float | None: Dew point in °F (via :func:`celsius_to_fahrenheit`),
        or ``None`` if :func:`dewpoint_celsius` couldn't compute one.
    """
    celsius = dewpoint_celsius(temp_c, relative_humidity_pct)
    return None if celsius is None else celsius_to_fahrenheit(celsius)


#: Maps each SenseCAP ``measurement_id`` (see
#: ``apache/cgi-bin/_measurements.py``'s ``MEASUREMENT_LABELS``) this
#: daemon knows how to publish to its corresponding PWS Upload Protocol
#: field name and the converter function (all defined above) that turns a
#: raw SenseCAP ``measurement_value`` into the value PWS expects.
#: Measurement IDs with no entry here are silently ignored by
#: :func:`convert_readings_to_pws_fields` — see the module docstring for
#: why (``4099`` Light Intensity, most notably). ``dewptf`` and
#: ``dailyrainin`` are both deliberately absent from this table even
#: though PWS accepts them: ``dewptf`` is computed from ``4097``/``4098``
#: by :func:`dewpoint_fahrenheit`, and ``dailyrainin`` is derived from
#: ``4213`` by a caller-supplied :class:`daily_rain_tracker.DailyRainTracker`
#: — neither maps 1:1 from a single incoming measurement via a stateless
#: converter the way every other entry in this table does; see the module
#: docstring.
MEASUREMENT_TO_PWS_FIELD = {
    "4097": ("tempf", celsius_to_fahrenheit),  # Air Temperature: °C -> °F
    "4098": ("humidity", numeric_passthrough),  # Air Humidity: % -> % (as-is)
    "4101": ("baromin", pascals_to_inhg),  # Barometric Pressure: Pa -> inHg
    "4104": ("winddir", bearing_passthrough),  # Wind Direction: ° -> ° (normalized)
    "4105": ("windspeedmph", mps_to_mph),  # Wind Speed: m/s -> mph
    "4113": ("rainin", mm_to_inches),  # Rainfall (hourly): mm -> in
    "4190": ("UV", numeric_passthrough),  # UV Index: as-is
    "4191": ("windgustmph", mps_to_mph),  # Peak Wind Gust: m/s -> mph
}

#: measurement_ids consumed directly by convert_readings_to_pws_fields()
#: (below) rather than looked up through MEASUREMENT_TO_PWS_FIELD — each
#: needs something more than a stateless 1:1 conversion (dewpoint needs
#: both raw values at once; rain accumulation needs to be run through a
#: DailyRainTracker), so neither corresponds to a single row in that table
#: the way every other measurement does.
_TEMPERATURE_MEASUREMENT_ID = "4097"  # Air Temperature, °C
_HUMIDITY_MEASUREMENT_ID = "4098"  # Air Humidity, %
_RAIN_ACCUMULATION_MEASUREMENT_ID = "4213"  # Rain Accumulation, mm, since last station reset


def convert_readings_to_pws_fields(data, timestamp_ms=None, daily_rain_tracker=None):
    """Converts a poller data-file's ``data`` array into PWS query fields.

    Args:
        data (list): The verbatim ``data`` array from
            ``/var/tmp/SenseCAP.data`` (see ``daemons/poller/README.md``'s
            "Output data file"), i.e. SenseCAP's own
            ``view_latest_telemetry_data`` shape: one entry ("channel")
            per measurement, each with a ``points`` list of
            ``{"measurement_id", "measurement_value", "time"}`` dicts.
        timestamp_ms (int | None): The reading's own observation time
            (epoch milliseconds), needed to derive ``dailyrainin`` (see
            below). May be omitted (``None``) by callers that don't have
            it or don't care about ``dailyrainin`` — the field is simply
            left out of the result in that case, same as any other input
            this function can't compute a value from.
        daily_rain_tracker (daily_rain_tracker.DailyRainTracker | None):
            Stateful tracker that turns SenseCAP's Rain Accumulation
            measurement (``4213``, a running total since the station was
            last reset) into a local-midnight-scoped ``dailyrainin``
            figure — see that module's docstring for the full accounting.
            Pass the same instance across calls for the life of the
            daemon process so it can track day rollovers and counter
            resets over time; passing ``None`` (the default) simply omits
            ``dailyrainin`` from the result, same as any other field this
            function can't compute.

    Returns:
        dict[str, float]: PWS Upload Protocol field name -> converted
        value, containing one entry per measurement in `data` that both
        (a) has an entry in :data:`MEASUREMENT_TO_PWS_FIELD` and (b)
        converts to a usable number; a computed ``dewptf`` (see
        :func:`dewpoint_fahrenheit`) whenever both Air Temperature
        (``4097``) and Air Humidity (``4098``) are present this cycle; and
        a computed ``dailyrainin`` (see :class:`daily_rain_tracker.DailyRainTracker`)
        whenever both `daily_rain_tracker` and `timestamp_ms` are given
        and Rain Accumulation (``4213``) is present this cycle. The
        returned ``dailyrainin``, when present, is never negative — see
        :meth:`daily_rain_tracker.DailyRainTracker.update`. Measurements
        SenseCAP didn't report this cycle, measurements this daemon has no
        PWS mapping for, and values that fail to parse as numbers are all
        simply absent from the result — callers publish whatever fields
        are present rather than treating a partial reading as an error
        (mirrors ``render_air_quality_tile()``'s/``render_day_card()``'s
        degrade-by-omission approach elsewhere in this codebase). If a
        channel reports more than one point (unexpected for "latest
        telemetry", but not disallowed by the shape), the last one wins.
    """
    fields = {}
    temp_c = None
    humidity_pct = None
    rain_accumulation_mm = None

    for channel in data or []:
        for point in channel.get("points") or []:
            measurement_id = str(point.get("measurement_id"))
            raw_value = point.get("measurement_value")

            if measurement_id == _TEMPERATURE_MEASUREMENT_ID:
                temp_c = raw_value
            elif measurement_id == _HUMIDITY_MEASUREMENT_ID:
                humidity_pct = raw_value
            elif measurement_id == _RAIN_ACCUMULATION_MEASUREMENT_ID:
                rain_accumulation_mm = raw_value

            mapping = MEASUREMENT_TO_PWS_FIELD.get(measurement_id)
            if mapping is None:
                continue
            field_name, convert_fn = mapping
            converted = convert_fn(raw_value)
            if converted is not None:
                fields[field_name] = converted

    dewptf = dewpoint_fahrenheit(temp_c, humidity_pct)
    if dewptf is not None:
        fields["dewptf"] = dewptf

    if daily_rain_tracker is not None and timestamp_ms is not None:
        rain_accumulation_mm = as_float(rain_accumulation_mm)
        if rain_accumulation_mm is not None:
            daily_total_mm = daily_rain_tracker.update(rain_accumulation_mm, timestamp_ms)
            dailyrainin = mm_to_inches(daily_total_mm)
            if dailyrainin is not None:
                # Defensive clamp — DailyRainTracker.update() already
                # guarantees a non-negative result, but this keeps the
                # "dailyrainin must never be negative" contract explicit
                # at the one place it's published from, too.
                fields["dailyrainin"] = max(0.0, dailyrainin)

    return fields
