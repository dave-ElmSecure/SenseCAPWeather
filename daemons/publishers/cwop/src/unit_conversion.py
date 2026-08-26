#!/usr/bin/env python3
"""SenseCAP-to-APRS unit conversion for the CWOP Publisher.

The Citizen Weather Observer Program relays weather reports over
APRS-IS using the APRS Weather Report format (APRS Protocol Reference
1.0.1, chapter 12). Unlike Weather Underground's PWS Upload Protocol
(a query string of named fields, see
``daemons/publishers/weather_underground/src/unit_conversion.py``), that
format packs every value into a single fixed-width text line with a
letter code and a fixed digit count per field (``t`` for temperature,
``h`` for humidity, ``b`` for barometric pressure, ...). This module is
the single place that maps SenseCAP's ``measurement_id`` vocabulary (see
``apache/cgi-bin/_measurements.py``'s ``MEASUREMENT_LABELS``) onto that
vocabulary, satisfying cwop/REQUIREMENTS.md point 4 ("Prior to publishing
the data shall be converted from the units used by the SenseCAP portal to
those needed by the CWOP protocol").

This module only performs the *unit conversion and rounding* — turning a
raw SenseCAP measurement value into the integer APRS expects, in APRS's
own unit (Fahrenheit, mph, hundredths of an inch, tenths of a hPa, ...).
Packing those integers into the fixed-width text fields of an actual APRS
packet line (zero-padding, sign handling, the ``.../...`` placeholder for
an entirely missing wind pair) is ``aprs_client.py``'s job — kept separate
so this module's output (:func:`convert_readings_to_aprs_fields`) stays a
plain, easy-to-test ``dict[str, int]``, mirroring the WU publisher's own
``unit_conversion.py``/``wunderground_client.py`` split.

The conversion math itself (Celsius -> Fahrenheit, m/s -> mph, Pascals ->
hPa, mm -> inches) mirrors ``apache/cgi-bin/_weather_readings.py``'s
converters and the Weather Underground publisher's own
``unit_conversion.py`` — reimplemented rather than imported, same
reasoning both of those give: independent runtime targets that happen to
need the same arithmetic.

Not every SenseCAP measurement has an APRS weather-report field to map to:
    * Light Intensity (``4099``, Lux) has no reliable conversion to APRS's
      luminosity field (``L``/``l``, W/m^2) — same "not a fixed ratio, so
      leave it unmapped rather than guess" reasoning the WU publisher's
      ``unit_conversion.py`` gives for the identical case.
    * UV Index (``4190``) has no corresponding field in the APRS Weather
      Report format at all (unlike PWS's ``UV``), so it's never mapped
      here regardless of value.
    * Rain Accumulation (``4213``, mm) is SenseCAP's running rain total
      *since the station was last reset* — not scoped to any particular
      window — whereas APRS's ``P`` field is specifically rain since local
      midnight and its ``p`` field is specifically rain in the trailing 24
      hours. Because of that mismatch, ``4213`` is deliberately absent
      from :data:`MEASUREMENT_TO_APRS_FIELD` below (the same way it's
      absent from the WU publisher's own conversion table): it can't be
      turned into either field by a stateless per-value converter the way
      every other row in that table can. Instead,
      :func:`convert_readings_to_aprs_fields` hands the raw value off to a
      caller-supplied :class:`rain_tracker.RainAccumulationTracker`, which
      watches it over time and derives both figures at once — see that
      module's docstring for the full accounting (day rollovers, the
      trailing-24-hour window, mid-day station resets, and why neither
      result can be negative).

A measurement missing from :data:`MEASUREMENT_TO_APRS_FIELD`, or one
SenseCAP didn't report this cycle, is simply left out of the result
rather than published with a guessed value — this codebase's usual
degrade-by-omission approach (see e.g. the Air Quality tile's handling of
a station with no registered position).
"""


def as_float(value):
    """Coerces `value` to a float, tolerating SenseCAP's mixed JSON types.

    Args:
        value: A SenseCAP ``measurement_value`` — normally a number, but
            JSON round-tripping and some SenseCAP channels report these as
            strings, so this accepts either.

    Returns:
        float | None: The parsed value, or ``None`` if `value` is missing
        or not numeric — treated as "no reading for this measurement right
        now" by every caller in this module, not as an error.
    """
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def celsius_to_fahrenheit_int(value):
    """Converts a SenseCAP Celsius temperature reading to whole °F.

    Used for ``4097`` (Air Temperature) -> APRS's ``t`` field, which has
    no room for a fractional digit (exactly 3 characters, e.g. ``t077`` or
    ``t-05``).
    """
    celsius = as_float(value)
    return None if celsius is None else round(celsius * 9 / 5 + 32)


def mps_to_mph_int(value):
    """Converts a SenseCAP m/s wind reading to whole mph.

    Used for both ``4105`` (Wind Speed) -> APRS's wind-speed field and
    ``4191`` (Peak Wind Gust) -> APRS's ``g`` (gust) field.
    """
    mps = as_float(value)
    return None if mps is None else round(mps * 2.236936)


def pascals_to_tenths_hpa(value):
    """Converts SenseCAP's Pascal barometric pressure reading to tenths of hPa.

    APRS's ``b`` field is barometric pressure in tenths of a hectopascal
    (equivalently, tenths of a millibar) — e.g. 1013.2 hPa is transmitted
    as ``b10132``. 1 hPa = 100 Pa, so tenths of a hPa = Pa / 10.
    """
    pascals = as_float(value)
    return None if pascals is None else round(pascals / 10)


def mm_to_hundredths_inch(value):
    """Converts a SenseCAP millimeter rainfall reading to hundredths of an inch.

    APRS's rain fields (``r``/``p``/``P``) are all hundredths of an inch —
    used here for ``4113`` (Rainfall, hourly) -> ``r`` via
    :data:`MEASUREMENT_TO_APRS_FIELD`, and also applied directly (not
    through that table) to the local-midnight and trailing-24-hour totals
    mm that :class:`rain_tracker.RainAccumulationTracker` derives from
    ``4213`` (Rain Accumulation) -> ``P``/``p`` — see the module docstring
    for why ``4213`` needs that extra step rather than a straight
    per-value conversion.
    """
    mm = as_float(value)
    return None if mm is None else round(mm * 0.0393701 * 100)


def bearing_int(value):
    """Normalizes a SenseCAP wind-direction bearing to a whole APRS degree.

    Both sides already use the same unit (degrees, 0-360) — this only
    normalizes the range and rounds to an integer, it doesn't convert
    anything, matching APRS's wind-direction field having no fractional
    digits either.
    """
    degrees = as_float(value)
    return None if degrees is None else round(degrees % 360)


def humidity_int(value):
    """Rounds a SenseCAP humidity percentage to a whole percent.

    Passed through as-is otherwise — SenseCAP and APRS both use percent —
    APRS's own ``00`` = 100% quirk is a *formatting* detail
    (``aprs_client._format_humidity``), not a unit conversion, so it's not
    handled here.
    """
    humidity = as_float(value)
    return None if humidity is None else round(humidity)


#: Maps each SenseCAP ``measurement_id`` (see
#: ``apache/cgi-bin/_measurements.py``'s ``MEASUREMENT_LABELS``) this
#: daemon knows how to publish to an internal field name and the converter
#: function (all defined above) that turns a raw SenseCAP
#: ``measurement_value`` into the integer, in APRS's own unit, that field
#: needs. Measurement IDs with no entry here are silently ignored by
#: :func:`convert_readings_to_aprs_fields` — see the module docstring for
#: why (``4099`` Light Intensity and ``4190`` UV Index, most notably).
#: ``4213`` (Rain Accumulation) is also deliberately absent even though it
#: feeds two published fields (``P``/``p``) — see the module docstring for
#: why it needs a caller-supplied :class:`rain_tracker.RainAccumulationTracker`
#: instead of a stateless converter here.
#: The field names below are internal to this daemon (not APRS letter
#: codes themselves) — ``aprs_client.py``'s ``_build_wx_segment`` is what
#: maps each one to its actual APRS field letter and fixed-width format.
MEASUREMENT_TO_APRS_FIELD = {
    "4097": ("temp_f", celsius_to_fahrenheit_int),  # Air Temperature: °C -> °F
    "4098": ("humidity_pct", humidity_int),  # Air Humidity: % -> % (rounded)
    "4101": ("pressure_tenths_hpa", pascals_to_tenths_hpa),  # Barometric Pressure: Pa -> tenths hPa
    "4104": ("wind_dir_deg", bearing_int),  # Wind Direction: ° -> ° (normalized)
    "4105": ("wind_speed_mph", mps_to_mph_int),  # Wind Speed: m/s -> mph
    "4113": ("rain_1h_hundredths_in", mm_to_hundredths_inch),  # Rainfall (hourly): mm -> 0.01in
    "4191": ("wind_gust_mph", mps_to_mph_int),  # Peak Wind Gust: m/s -> mph
}

#: The one measurement_id consumed directly by
#: convert_readings_to_aprs_fields() (below) rather than looked up through
#: MEASUREMENT_TO_APRS_FIELD — it needs to be run through a
#: RainAccumulationTracker to derive two time-scoped totals, not converted
#: 1:1 by a stateless function the way every other measurement is.
_RAIN_ACCUMULATION_MEASUREMENT_ID = "4213"  # Rain Accumulation, mm, since last station reset


def convert_readings_to_aprs_fields(data, timestamp_ms=None, rain_tracker=None):
    """Converts a poller data-file's ``data`` array into APRS field values.

    Args:
        data (list): The verbatim ``data`` array from
            ``/var/tmp/SenseCAP.data`` (see ``daemons/poller/README.md``'s
            "Output data file"), i.e. SenseCAP's own
            ``view_latest_telemetry_data`` shape: one entry ("channel")
            per measurement, each with a ``points`` list of
            ``{"measurement_id", "measurement_value", "time"}`` dicts.
        timestamp_ms (int | None): The reading's own observation time
            (epoch milliseconds), needed to derive the two rain-total
            fields below. May be omitted (``None``) by callers that don't
            have it or don't care about those fields — they're simply
            left out of the result in that case, same as any other input
            this function can't compute a value from.
        rain_tracker (rain_tracker.RainAccumulationTracker | None):
            Stateful tracker that turns SenseCAP's Rain Accumulation
            measurement (``4213``, a running total since the station was
            last reset) into APRS's ``P`` (rain since local midnight) and
            ``p`` (rain in the trailing 24 hours) totals — see that
            module's docstring for the full accounting. Pass the same
            instance across calls for the life of the daemon process so
            it can track day rollovers, the trailing window, and counter
            resets over time; passing ``None`` (the default) simply omits
            both fields from the result, same as any other field this
            function can't compute.

    Returns:
        dict[str, int]: Internal field name (see
        :data:`MEASUREMENT_TO_APRS_FIELD`) -> converted integer value,
        containing one entry per measurement in `data` that both (a) has
        an entry in :data:`MEASUREMENT_TO_APRS_FIELD` and (b) converts to
        a usable number, plus ``rain_since_midnight_hundredths_in``
        (``P``) and ``rain_last_24h_hundredths_in`` (``p``) — see
        :class:`rain_tracker.RainAccumulationTracker` — whenever both
        `rain_tracker` and `timestamp_ms` are given and Rain Accumulation
        (``4213``) is present this cycle. Neither rain total is ever
        negative — see :meth:`rain_tracker.RainAccumulationTracker.update`.
        Measurements SenseCAP didn't report this cycle, measurements this
        daemon has no APRS mapping for, and values that fail to parse as
        numbers are all simply absent from the result — callers publish
        whatever fields are present rather than treating a partial reading
        as an error (mirrors the WU publisher's
        ``convert_readings_to_pws_fields`` exactly). If a channel reports
        more than one point (unexpected for "latest telemetry", but not
        disallowed by the shape), the last one wins.
    """
    fields = {}
    rain_accumulation_mm = None

    for channel in data or []:
        for point in channel.get("points") or []:
            measurement_id = str(point.get("measurement_id"))
            raw_value = point.get("measurement_value")

            if measurement_id == _RAIN_ACCUMULATION_MEASUREMENT_ID:
                rain_accumulation_mm = raw_value

            mapping = MEASUREMENT_TO_APRS_FIELD.get(measurement_id)
            if mapping is None:
                continue
            field_name, convert_fn = mapping
            converted = convert_fn(raw_value)
            if converted is not None:
                fields[field_name] = converted

    if rain_tracker is not None and timestamp_ms is not None:
        rain_accumulation_mm = as_float(rain_accumulation_mm)
        if rain_accumulation_mm is not None:
            since_midnight_mm, last_24h_mm = rain_tracker.update(rain_accumulation_mm, timestamp_ms)

            since_midnight_hundredths = mm_to_hundredths_inch(since_midnight_mm)
            if since_midnight_hundredths is not None:
                # Defensive clamp — RainAccumulationTracker.update() already
                # guarantees a non-negative result, but this keeps the
                # never-negative contract explicit at the one place each
                # total is published from, too.
                fields["rain_since_midnight_hundredths_in"] = max(0, since_midnight_hundredths)

            last_24h_hundredths = mm_to_hundredths_inch(last_24h_mm)
            if last_24h_hundredths is not None:
                fields["rain_last_24h_hundredths_in"] = max(0, last_24h_hundredths)

    return fields
