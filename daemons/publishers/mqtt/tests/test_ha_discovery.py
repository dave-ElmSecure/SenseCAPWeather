"""Tests for daemons/publishers/mqtt/src/ha_discovery.py.

Covers build_state()'s unit conversions, omissions, computed dew point and
station-status fields; the topic and node-id helpers; and
build_messages()' discovery configs (device block, unique ids, units,
device/state classes, expire_after, diagnostic category, value templates)
and their ordering ahead of the state message.
"""
import json
import unittest

import testutil  # noqa: F401

import ha_discovery

#: A reading shaped like the live station's, with values as SenseCAP sends them.
SAMPLE_DATA = [{"channel": "1", "points": [
    {"measurement_id": "4097", "measurement_value": 8.5},
    {"measurement_id": "4098", "measurement_value": 89},
    {"measurement_id": "4099", "measurement_value": 4500},
    {"measurement_id": "4101", "measurement_value": 100150},
    {"measurement_id": "4104", "measurement_value": 368},
    {"measurement_id": "4105", "measurement_value": "1.1"},
    {"measurement_id": "4113", "measurement_value": -0.2},
    {"measurement_id": "4190", "measurement_value": 0},
    {"measurement_id": "4191", "measurement_value": 1.1},
    {"measurement_id": "4213", "measurement_value": 342.9},
]}]

#: The configuration keys ha_discovery reads.
CFG = {"discovery_prefix": "homeassistant", "topic_prefix": "sensecap",
       "device_name": "SenseCAP Weather Station", "expire_after_seconds": 1800}

#: 2026-12-08T23:15:53.672Z in epoch milliseconds.
TIMESTAMP_MS = 1796771753672

EUI = "2CF7F1C072300173"


class BuildStateTests(unittest.TestCase):
    """Unit tests for ha_discovery.build_state()."""

    def setUp(self):
        """Builds the state for SAMPLE_DATA with a full station_status."""
        self.state = ha_discovery.build_state(
            TIMESTAMP_MS, SAMPLE_DATA,
            {"online": True, "battery_low": False, "battery_percent": 100})

    def test_converts_units(self):
        """Pressure goes Pa to hPa; whole-number fields become ints; strings parse."""
        self.assertEqual(self.state["pressure"], 1001.5)
        self.assertEqual(self.state["humidity"], 89)
        self.assertIsInstance(self.state["humidity"], int)
        self.assertEqual(self.state["wind_speed"], 1.1)
        self.assertEqual(self.state["illuminance"], 4500)

    def test_bearing_wraps_and_rain_is_clamped(self):
        """A 368° bearing must wrap to 8°, and negative rain must clamp to 0."""
        self.assertEqual(self.state["wind_direction"], 8)
        self.assertEqual(self.state["rain_rate"], 0.0)

    def test_rain_total_passes_through(self):
        """The since-reset rain total goes through unchanged (Home Assistant handles resets)."""
        self.assertEqual(self.state["rain_total"], 342.9)

    def test_dew_point_is_computed_when_not_reported(self):
        """With no 4202 measurement, dew point must come from temperature and humidity."""
        self.assertAlmostEqual(self.state["dew_point"], 6.8, places=1)

    def test_reported_dew_point_wins_over_computed(self):
        """A station-reported dew point (4202) must be used as-is."""
        data = [{"points": SAMPLE_DATA[0]["points"] + [{"measurement_id": "4202", "measurement_value": 5.0}]}]
        self.assertEqual(ha_discovery.build_state(TIMESTAMP_MS, data)["dew_point"], 5.0)

    def test_station_status_and_last_reading(self):
        """Station status fields and an ISO UTC last_reading must be present."""
        self.assertEqual(self.state["battery"], 100)
        self.assertIs(self.state["online"], True)
        self.assertIs(self.state["battery_low"], False)
        self.assertEqual(self.state["last_reading"], "2026-12-08T23:15:53+00:00")

    def test_missing_and_unparseable_values_are_left_out(self):
        """Absent measurements, non-numeric values and a missing station_status leave no keys behind."""
        data = [{"points": [{"measurement_id": "4097", "measurement_value": "n/a"},
                            {"measurement_id": "9999", "measurement_value": 1}]}]
        state = ha_discovery.build_state(TIMESTAMP_MS, data, None)
        self.assertEqual(set(state), {"last_reading"})

    def test_empty_or_malformed_data_does_not_raise(self):
        """None, empty channels and channels without points must all be tolerated."""
        for data in (None, [], [{}], [None], [{"points": None}]):
            with self.subTest(data=data):
                self.assertEqual(set(ha_discovery.build_state(TIMESTAMP_MS, data)), {"last_reading"})


class TopicTests(unittest.TestCase):
    """Unit tests for the node id and topic helpers."""

    def test_node_id_is_lowercase_alphanumeric(self):
        """The node id must be sensecap_ plus the EUI in lower case, with anything else stripped."""
        self.assertEqual(ha_discovery.node_id("2CF7-F1C0"), "sensecap_2cf7f1c0")

    def test_state_and_discovery_topics(self):
        """State and discovery topics must follow the documented layout."""
        self.assertEqual(ha_discovery.state_topic(CFG, EUI), "sensecap/2cf7f1c072300173/state")
        self.assertEqual(ha_discovery.discovery_topic(CFG, EUI, "sensor", "temperature"),
                         "homeassistant/sensor/sensecap_2cf7f1c072300173/temperature/config")


class BuildMessagesTests(unittest.TestCase):
    """Unit tests for ha_discovery.build_messages()."""

    def setUp(self):
        """Builds the messages for SAMPLE_DATA and indexes the configs by topic."""
        self.state = ha_discovery.build_state(
            TIMESTAMP_MS, SAMPLE_DATA,
            {"online": True, "battery_low": False, "battery_percent": 100})
        self.messages = ha_discovery.build_messages(CFG, EUI, self.state)
        self.configs = {topic: json.loads(payload) for topic, payload, _ in self.messages[:-1]}

    def _config(self, component, key):
        """Returns the decoded discovery config for one entity."""
        return self.configs[ha_discovery.discovery_topic(CFG, EUI, component, key)]

    def test_state_message_is_last_and_matches_state(self):
        """The final message must be the retained state JSON on the state topic."""
        topic, payload, retain = self.messages[-1]
        self.assertEqual(topic, "sensecap/2cf7f1c072300173/state")
        self.assertEqual(json.loads(payload), self.state)
        self.assertTrue(retain)

    def test_one_retained_config_per_state_field(self):
        """Every state field gets exactly one retained config, and no others are sent."""
        self.assertEqual(len(self.configs), len(self.state))
        self.assertTrue(all(retain for _, _, retain in self.messages))
        self.assertNotIn(ha_discovery.discovery_topic(CFG, EUI, "sensor", "co2"), self.configs)

    def test_measurement_config_contents(self):
        """A measurement config carries the device block, unit, classes, template and expiry."""
        config = self._config("sensor", "temperature")
        self.assertEqual(config["unique_id"], "sensecap_2cf7f1c072300173_temperature")
        self.assertEqual(config["unit_of_measurement"], "°C")
        self.assertEqual(config["device_class"], "temperature")
        self.assertEqual(config["state_class"], "measurement")
        self.assertEqual(config["expire_after"], 1800)
        self.assertEqual(config["state_topic"], "sensecap/2cf7f1c072300173/state")
        self.assertIn("value_json.temperature", config["value_template"])
        self.assertEqual(config["device"]["identifiers"], ["sensecap_2cf7f1c072300173"])
        self.assertEqual(config["device"]["name"], "SenseCAP Weather Station")
        self.assertNotIn("entity_category", config)

    def test_rain_total_is_total_increasing(self):
        """The since-reset rain total must use total_increasing so resets are handled."""
        self.assertEqual(self._config("sensor", "rain_total")["state_class"], "total_increasing")

    def test_diagnostics(self):
        """Station-health entities are diagnostic; online is a connectivity binary sensor; last_reading never expires."""
        online = self._config("binary_sensor", "online")
        self.assertEqual(online["device_class"], "connectivity")
        self.assertEqual(online["entity_category"], "diagnostic")
        self.assertIn("'ON'", online["value_template"])
        last_reading = self._config("sensor", "last_reading")
        self.assertEqual(last_reading["device_class"], "timestamp")
        self.assertNotIn("expire_after", last_reading)

    def test_expire_after_zero_turns_expiry_off(self):
        """With expire_after_seconds 0, no config may carry expire_after."""
        cfg = dict(CFG, expire_after_seconds=0)
        messages = ha_discovery.build_messages(cfg, EUI, self.state)
        for _, payload, _ in messages[:-1]:
            self.assertNotIn("expire_after", json.loads(payload))

    def test_unit_symbols_survive_as_utf8(self):
        """Payloads are UTF-8 JSON with the degree sign intact, not \\u escapes."""
        topic = ha_discovery.discovery_topic(CFG, EUI, "sensor", "temperature")
        payload = next(p for t, p, _ in self.messages if t == topic)
        self.assertIn("°C".encode("utf-8"), payload)


if __name__ == "__main__":
    unittest.main()
