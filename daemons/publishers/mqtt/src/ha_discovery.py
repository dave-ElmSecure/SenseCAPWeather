#!/usr/bin/env python3
"""Builds the MQTT messages that put the station into Home Assistant.

Home Assistant's MQTT integration supports *discovery*
(https://www.home-assistant.io/integrations/mqtt/#mqtt-discovery): a
retained JSON "config" message on
``<discovery_prefix>/<component>/<node_id>/<object_id>/config`` creates
an entity, with no YAML on the Home Assistant side. This module builds:

    * one discovery config per entity, all tied to a single Home Assistant
      *device* for the station (identified by its SenseCAP device EUI), and
    * one retained JSON *state* message on ``<topic_prefix>/<eui>/state``
      holding every current value, which each entity reads its own field
      from with a ``value_template``.

Values are sent in SenseCAP's own metric units (pressure scaled from Pa to
hPa, the unit Home Assistant's pressure sensors are usually shown in),
each with the matching Home Assistant ``device_class``. Home Assistant
then converts them to whatever unit system the user has chosen, so this
module never has to know whether they want °F or mph.

Measurements, in the order the entities are listed in Home Assistant:

| SenseCAP measurement            | State key          | Unit   | device_class            |
|---------------------------------|--------------------|--------|-------------------------|
| Air Temperature (4097)          | temperature        | °C     | temperature             |
| Air Humidity (4098)             | humidity           | %      | humidity                |
| Barometric Pressure (4101)      | pressure           | hPa    | atmospheric_pressure    |
| Wind Speed (4105)               | wind_speed         | m/s    | wind_speed              |
| Peak Wind Gust (4191)           | wind_gust          | m/s    | wind_speed              |
| Wind Direction (4104)           | wind_direction     | °      | wind_direction          |
| Rainfall, hourly (4113)         | rain_rate          | mm/h   | precipitation_intensity |
| Rain Accumulation (4213)        | rain_total         | mm     | precipitation           |
| UV Index (4190)                 | uv_index           | UV index | (none)                |
| Light Intensity (4099)          | illuminance        | lx     | illuminance             |
| Dew Point (4202, or computed)   | dew_point          | °C     | temperature             |
| CO2 (4100)                      | co2                | ppm    | carbon_dioxide          |
| Soil Temperature (4102)         | soil_temperature   | °C     | temperature             |
| Soil Moisture (4103)            | soil_moisture      | %      | moisture                |
| Water Temperature (4124)        | water_temperature  | °C     | temperature             |

plus four diagnostic entities from the poller's ``station_status`` and
the reading's own time: ``battery`` (%), ``battery_low`` and ``online``
(binary sensors), and ``last_reading`` (a timestamp).

Only measurements present in the reading get an entity, so a station
without a soil probe doesn't grow an always-unknown Soil Temperature.

Rain Accumulation (4213) is SenseCAP's running total since the station was
last reset. It goes to Home Assistant as-is with
``state_class: total_increasing``, which tells Home Assistant's long-term
statistics to treat any drop as a meter reset. Daily, weekly or monthly
rain then comes from Home Assistant's own statistics or a Utility Meter
helper, so this daemon needs none of the daily-rain tracking the Weather
Underground publisher does.
"""
import datetime
import json
import math

#: Name the discovery ``origin`` block gives Home Assistant, shown on the
#: device page as where the entities came from.
ORIGIN_NAME = "SenseCAP MQTT Publisher"

#: Manufacturer and model shown on the Home Assistant device page.
DEVICE_MANUFACTURER = "Seeed Studio"
DEVICE_MODEL = "SenseCAP weather station"


def as_float(value):
    """Coerces a SenseCAP ``measurement_value`` to a float.

    Args:
        value: Normally a number, but some channels report strings.

    Returns:
        float | None: The parsed value, or None if it's missing,
        non-numeric, or not finite (NaN/inf) — "no reading right now".
    """
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def rounded(digits, scale=1.0, minimum=None):
    """Builds a converter that parses, scales, optionally clamps, and rounds.

    Args:
        digits (int): Decimal places to keep, 0 or more. With 0 the result
            is an int, so the state shows ``89`` rather than ``89.0``.
        scale (float): Multiplier applied first (0.01 turns Pa into hPa).
        minimum (float | None): If given, results below it are raised to
            it (rain can't be negative).

    Returns:
        callable: ``f(value) -> float | int | None``.
    """
    def convert(value):
        number = as_float(value)
        if number is None:
            return None
        number *= scale
        if minimum is not None:
            number = max(minimum, number)
        result = round(number, digits)
        return int(result) if digits == 0 else result
    return convert


def bearing(value):
    """Normalizes a wind-direction bearing into 0-360°.

    Args:
        value: Degrees, anything :func:`as_float` can parse.

    Returns:
        int | None: Whole degrees modulo 360, or None.
    """
    degrees = as_float(value)
    return None if degrees is None else int(round(degrees)) % 360


#: Magnus-Tetens constants (dimensionless / °C), the same ones the Windy
#: and Weather Underground publishers use; good to about ±0.4 °C.
_MAGNUS_A = 17.27
_MAGNUS_B = 237.7


def dewpoint_celsius(temp_c, relative_humidity_pct):
    """Computes dew point from air temperature and relative humidity.

    Used only when the station doesn't report a dew point (4202) itself.

    Args:
        temp_c (float | None): Air temperature, °C.
        relative_humidity_pct (float | None): Relative humidity, 0-100 %.

    Returns:
        float | None: Dew point in °C rounded to 0.1, or None if either
        input is missing or humidity is not above 0.
    """
    if temp_c is None or relative_humidity_pct is None or relative_humidity_pct <= 0:
        return None
    if _MAGNUS_B + temp_c == 0:
        return None
    gamma = math.log(relative_humidity_pct / 100.0) + (_MAGNUS_A * temp_c) / (_MAGNUS_B + temp_c)
    if _MAGNUS_A - gamma == 0:
        return None
    return round((_MAGNUS_B * gamma) / (_MAGNUS_A - gamma), 1)


#: One entry per measurement entity, in display order. Each is a dict:
#:   key: the field name in the state JSON, and the entity's object id.
#:   measurement_id: the SenseCAP measurement it comes from.
#:   convert: turns the raw SenseCAP value into the state value.
#:   name: entity name shown in Home Assistant (after the device name).
#:   unit: unit_of_measurement, or None for a unitless value.
#:   device_class / state_class / icon: Home Assistant sensor attributes,
#:     each left out of the discovery config when None.
MEASUREMENT_SENSORS = (
    {"key": "temperature", "measurement_id": "4097", "convert": rounded(1), "name": "Temperature",
     "unit": "°C", "device_class": "temperature", "state_class": "measurement", "icon": None},
    {"key": "humidity", "measurement_id": "4098", "convert": rounded(0), "name": "Humidity",
     "unit": "%", "device_class": "humidity", "state_class": "measurement", "icon": None},
    {"key": "pressure", "measurement_id": "4101", "convert": rounded(1, scale=0.01), "name": "Pressure",
     "unit": "hPa", "device_class": "atmospheric_pressure", "state_class": "measurement", "icon": None},
    {"key": "wind_speed", "measurement_id": "4105", "convert": rounded(1), "name": "Wind speed",
     "unit": "m/s", "device_class": "wind_speed", "state_class": "measurement", "icon": None},
    {"key": "wind_gust", "measurement_id": "4191", "convert": rounded(1), "name": "Wind gust",
     "unit": "m/s", "device_class": "wind_speed", "state_class": "measurement", "icon": "mdi:weather-windy"},
    {"key": "wind_direction", "measurement_id": "4104", "convert": bearing, "name": "Wind direction",
     "unit": "°", "device_class": "wind_direction", "state_class": "measurement_angle", "icon": None},
    {"key": "rain_rate", "measurement_id": "4113", "convert": rounded(1, minimum=0.0), "name": "Rain rate",
     "unit": "mm/h", "device_class": "precipitation_intensity", "state_class": "measurement", "icon": None},
    {"key": "rain_total", "measurement_id": "4213", "convert": rounded(1, minimum=0.0), "name": "Rain total",
     "unit": "mm", "device_class": "precipitation", "state_class": "total_increasing", "icon": None},
    {"key": "uv_index", "measurement_id": "4190", "convert": rounded(1), "name": "UV index",
     "unit": "UV index", "device_class": None, "state_class": "measurement", "icon": "mdi:weather-sunny-alert"},
    {"key": "illuminance", "measurement_id": "4099", "convert": rounded(0), "name": "Illuminance",
     "unit": "lx", "device_class": "illuminance", "state_class": "measurement", "icon": None},
    {"key": "dew_point", "measurement_id": "4202", "convert": rounded(1), "name": "Dew point",
     "unit": "°C", "device_class": "temperature", "state_class": "measurement", "icon": "mdi:thermometer-water"},
    {"key": "co2", "measurement_id": "4100", "convert": rounded(0), "name": "CO2",
     "unit": "ppm", "device_class": "carbon_dioxide", "state_class": "measurement", "icon": None},
    {"key": "soil_temperature", "measurement_id": "4102", "convert": rounded(1), "name": "Soil temperature",
     "unit": "°C", "device_class": "temperature", "state_class": "measurement", "icon": None},
    {"key": "soil_moisture", "measurement_id": "4103", "convert": rounded(0), "name": "Soil moisture",
     "unit": "%", "device_class": "moisture", "state_class": "measurement", "icon": None},
    {"key": "water_temperature", "measurement_id": "4124", "convert": rounded(1), "name": "Water temperature",
     "unit": "°C", "device_class": "temperature", "state_class": "measurement", "icon": None},
)

#: The diagnostic entities, each read from the state JSON like the
#: measurements but sourced from the data file's envelope rather than its
#: ``data`` array (see :func:`build_state`). ``component`` is the Home
#: Assistant platform; ``expires`` says whether the entity goes
#: unavailable once readings stop. ``last_reading`` deliberately doesn't,
#: so it keeps showing when the station was last heard from.
DIAGNOSTIC_ENTITIES = (
    {"key": "battery", "component": "sensor", "name": "Battery", "unit": "%",
     "device_class": "battery", "state_class": "measurement", "expires": True},
    {"key": "battery_low", "component": "binary_sensor", "name": "Battery low", "unit": None,
     "device_class": "battery", "state_class": None, "expires": True},
    {"key": "online", "component": "binary_sensor", "name": "Online", "unit": None,
     "device_class": "connectivity", "state_class": None, "expires": True},
    {"key": "last_reading", "component": "sensor", "name": "Last reading", "unit": None,
     "device_class": "timestamp", "state_class": None, "expires": False},
)

#: SenseCAP measurement IDs the computed dew point is built from.
_TEMPERATURE_ID = "4097"
_HUMIDITY_ID = "4098"


def _latest_raw_values(data):
    """Flattens the data file's ``data`` array into measurement_id -> raw value.

    Args:
        data (list): SenseCAP's ``view_latest_telemetry_data`` ``data``
            array, verbatim from the poller's file: channels, each with a
            ``points`` list of ``{"measurement_id", "measurement_value"}``.

    Returns:
        dict[str, object]: The raw value for each measurement_id seen. If a
        measurement appears on more than one channel, the last one wins,
        the same rule every other publisher uses.
    """
    raw = {}
    for channel in data or []:
        for point in (channel or {}).get("points") or []:
            raw[str(point.get("measurement_id"))] = point.get("measurement_value")
    return raw


def _iso_utc(timestamp_ms):
    """Formats epoch milliseconds as an ISO 8601 UTC timestamp.

    Args:
        timestamp_ms (int): Epoch milliseconds.

    Returns:
        str: e.g. ``2026-12-08T23:15:53+00:00`` (whole seconds, explicit
        offset — the form Home Assistant's timestamp sensors parse).
    """
    moment = datetime.datetime.fromtimestamp(timestamp_ms / 1000, tz=datetime.timezone.utc)
    return moment.replace(microsecond=0).isoformat()


def build_state(timestamp_ms, data, station_status=None):
    """Builds the state JSON object for one reading.

    Args:
        timestamp_ms (int): The reading's own time, epoch milliseconds.
        data (list): The data file's ``data`` array (see
            :func:`_latest_raw_values`).
        station_status (dict | None): The data file's optional
            ``station_status`` (``online``, ``battery_low``,
            ``battery_percent``), or None if the poller couldn't get it.

    Returns:
        dict: State key -> value for every measurement that parsed, a
        computed ``dew_point`` when the station doesn't report one, the
        station-status fields that are present, and ``last_reading``.
        Missing or unparseable values are simply left out.
    """
    raw = _latest_raw_values(data)
    state = {}
    for sensor in MEASUREMENT_SENSORS:
        if sensor["measurement_id"] in raw:
            value = sensor["convert"](raw[sensor["measurement_id"]])
            if value is not None:
                state[sensor["key"]] = value

    if "dew_point" not in state:
        dew_point = dewpoint_celsius(as_float(raw.get(_TEMPERATURE_ID)), as_float(raw.get(_HUMIDITY_ID)))
        if dew_point is not None:
            state["dew_point"] = dew_point

    status = station_status or {}
    battery = as_float(status.get("battery_percent"))
    if battery is not None:
        state["battery"] = int(round(max(0.0, min(100.0, battery))))
    for flag in ("battery_low", "online"):
        if isinstance(status.get(flag), bool):
            state[flag] = status[flag]

    state["last_reading"] = _iso_utc(timestamp_ms)
    return state


def node_id(device_eui):
    """Returns the discovery node id (and device identifier) for a station.

    Args:
        device_eui (str): The station's SenseCAP device EUI.

    Returns:
        str: ``sensecap_<eui in lower case>`` — only ``[a-z0-9_]``, as
        discovery topic segments must be.
    """
    cleaned = "".join(ch for ch in str(device_eui).lower() if ch.isalnum())
    return f"sensecap_{cleaned}"


def state_topic(cfg, device_eui):
    """Returns the topic the state JSON is published on.

    Args:
        cfg (dict): As returned by ``config.load_config()`` — needs
            ``topic_prefix``.
        device_eui (str): The station's SenseCAP device EUI.

    Returns:
        str: ``<topic_prefix>/<eui in lower case>/state``.
    """
    return f"{cfg['topic_prefix']}/{node_id(device_eui)[len('sensecap_'):]}/state"


def _value_template(key, component):
    """Builds the Jinja template an entity uses to read its field.

    Args:
        key (str): The field name in the state JSON.
        component (str): ``sensor`` or ``binary_sensor``.

    Returns:
        str: For a sensor, a template that renders the value, or ``None``
        when the field is missing — Home Assistant's MQTT entities treat a
        rendered ``None`` as "unknown" rather than an error. For a binary
        sensor, ``ON``/``OFF``, or ``None`` when missing.
    """
    if component == "binary_sensor":
        return (f"{{% if value_json.{key} is defined %}}"
                f"{{{{ 'ON' if value_json.{key} else 'OFF' }}}}"
                f"{{% else %}}None{{% endif %}}")
    return f"{{{{ value_json.{key} if value_json.{key} is defined else None }}}}"


def _discovery_config(cfg, device_eui, key, component, name, unit, device_class, state_class,
                      icon=None, expires=True, entity_category=None):
    """Builds one entity's discovery config payload.

    Args:
        cfg (dict): As returned by ``config.load_config()`` — needs
            ``device_name``, ``topic_prefix`` and ``expire_after_seconds``.
        device_eui (str): The station's SenseCAP device EUI.
        key (str): State JSON field, also the entity's object id.
        component (str): ``sensor`` or ``binary_sensor``.
        name (str): Entity name, shown after the device name.
        unit, device_class, state_class, icon (str | None): Home Assistant
            entity attributes, each omitted when None.
        expires (bool): Whether to set ``expire_after``, so the entity
            goes unavailable when readings stop arriving.
        entity_category (str | None): ``diagnostic`` for the station-health
            entities, None for measurements.

    Returns:
        dict: The JSON-ready config payload.
    """
    node = node_id(device_eui)
    payload = {
        "name": name,
        "unique_id": f"{node}_{key}",
        "state_topic": state_topic(cfg, device_eui),
        "value_template": _value_template(key, component),
        "device": {
            "identifiers": [node],
            "name": cfg["device_name"],
            "manufacturer": DEVICE_MANUFACTURER,
            "model": DEVICE_MODEL,
            "serial_number": str(device_eui),
        },
        "origin": {"name": ORIGIN_NAME},
    }
    for field, value in (("unit_of_measurement", unit), ("device_class", device_class),
                         ("state_class", state_class), ("icon", icon),
                         ("entity_category", entity_category)):
        if value is not None:
            payload[field] = value
    if expires and cfg["expire_after_seconds"] > 0:
        payload["expire_after"] = cfg["expire_after_seconds"]
    return payload


def discovery_topic(cfg, device_eui, component, key):
    """Returns the discovery config topic for one entity.

    Args:
        cfg (dict): As returned by ``config.load_config()`` — needs
            ``discovery_prefix``.
        device_eui (str): The station's SenseCAP device EUI.
        component (str): ``sensor`` or ``binary_sensor``.
        key (str): The entity's object id.

    Returns:
        str: ``<discovery_prefix>/<component>/<node_id>/<key>/config``.
    """
    return f"{cfg['discovery_prefix']}/{component}/{node_id(device_eui)}/{key}/config"


def build_messages(cfg, device_eui, state):
    """Builds every message for one reading: discovery configs, then state.

    The discovery configs are re-sent with every reading rather than once.
    They're retained and identical each time, so Home Assistant ignores
    the repeats, and re-sending means a broker that lost its retained
    messages, or a measurement that newly appears, is picked up within one
    reading without a daemon restart.

    Args:
        cfg (dict): As returned by ``config.load_config()``.
        device_eui (str): The station's SenseCAP device EUI.
        state (dict): As returned by :func:`build_state`.

    Returns:
        list[tuple[str, bytes, bool]]: ``(topic, payload, retain)``
        triples ready for ``mqtt_client.publish_batch``: one discovery
        config per entity whose field is in `state`, in display order,
        then the state message last, so every entity exists before its
        first value arrives.
    """
    messages = []

    def add_config(component, key, payload):
        messages.append((discovery_topic(cfg, device_eui, component, key),
                         json.dumps(payload, ensure_ascii=False).encode("utf-8"), True))

    for sensor in MEASUREMENT_SENSORS:
        if sensor["key"] in state:
            add_config("sensor", sensor["key"], _discovery_config(
                cfg, device_eui, sensor["key"], "sensor", sensor["name"], sensor["unit"],
                sensor["device_class"], sensor["state_class"], icon=sensor["icon"]))

    for entity in DIAGNOSTIC_ENTITIES:
        if entity["key"] in state:
            add_config(entity["component"], entity["key"], _discovery_config(
                cfg, device_eui, entity["key"], entity["component"], entity["name"], entity["unit"],
                entity["device_class"], entity["state_class"], expires=entity["expires"],
                entity_category="diagnostic"))

    messages.append((state_topic(cfg, device_eui),
                     json.dumps(state, ensure_ascii=False).encode("utf-8"), True))
    return messages
