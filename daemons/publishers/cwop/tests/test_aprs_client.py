"""Tests for daemons/publishers/cwop/src/aprs_client.py.

Covers the APRS position/value formatting helpers
(_format_latitude/_format_longitude/_format_unsigned/_format_temperature/
_format_humidity), _build_wx_segment()'s field-order/placeholder/omission
rules, build_weather_packet()'s overall packet shape,
_build_login_line()'s format, and publish()'s full connect/login/send
flow — success, unverified-but-successful login, connection failure, and
timeout — using small fake socket/stream doubles instead of a real
network connection.
"""
import socket
import unittest
from unittest import mock

import testutil  # noqa: F401

import aprs_client


class FormatLatitudeTests(unittest.TestCase):
    """Unit tests for aprs_client._format_latitude()."""

    def test_northern_hemisphere(self):
        """A positive latitude must format with a trailing "N" hemisphere letter."""
        self.assertEqual(aprs_client._format_latitude(49.0583), "4903.50N")

    def test_southern_hemisphere(self):
        """A negative latitude must format with a trailing "S" hemisphere letter."""
        self.assertEqual(aprs_client._format_latitude(-33.5), "3330.00S")

    def test_result_is_exactly_8_characters(self):
        """The formatted latitude must always be exactly 8 characters, per APRS's fixed-width position format."""
        self.assertEqual(len(aprs_client._format_latitude(5.25)), 8)

    def test_minutes_rounding_up_carries_into_degrees(self):
        """A latitude just under a whole degree must carry into the degrees field, never format its minutes as an invalid "60.00"."""
        self.assertEqual(aprs_client._format_latitude(33.999999), "3400.00N")
        self.assertEqual(aprs_client._format_latitude(-49.9999999), "5000.00S")


class FormatLongitudeTests(unittest.TestCase):
    """Unit tests for aprs_client._format_longitude()."""

    def test_western_hemisphere(self):
        """A negative longitude must format with a trailing "W" hemisphere letter."""
        self.assertEqual(aprs_client._format_longitude(-72.0292), "07201.75W")

    def test_eastern_hemisphere(self):
        """A positive longitude must format with a trailing "E" hemisphere letter."""
        self.assertEqual(aprs_client._format_longitude(139.5), "13930.00E")

    def test_result_is_exactly_9_characters(self):
        """The formatted longitude must always be exactly 9 characters, per APRS's fixed-width position format."""
        self.assertEqual(len(aprs_client._format_longitude(5.25)), 9)

    def test_minutes_rounding_up_carries_into_degrees(self):
        """A longitude just under a whole degree must carry into the degrees field, never format its minutes as an invalid "60.00"."""
        self.assertEqual(aprs_client._format_longitude(-122.9999999), "12300.00W")
        self.assertEqual(aprs_client._format_longitude(179.9999999), "18000.00E")


class FormatUnsignedTests(unittest.TestCase):
    """Unit tests for aprs_client._format_unsigned()."""

    def test_zero_pads(self):
        """A value narrower than the requested width must be left-padded with zeros."""
        self.assertEqual(aprs_client._format_unsigned(5, 3), "005")

    def test_clamps_negative_to_zero(self):
        """A negative value must clamp to zero rather than producing a "-" sign."""
        self.assertEqual(aprs_client._format_unsigned(-5, 3), "000")

    def test_clamps_to_max_for_width(self):
        """A value too large for the requested width must clamp to that width's maximum representable value."""
        self.assertEqual(aprs_client._format_unsigned(99999, 3), "999")


class FormatTemperatureTests(unittest.TestCase):
    """Unit tests for aprs_client._format_temperature()."""

    def test_positive_value(self):
        """A positive temperature must zero-pad to 3 digits with no sign."""
        self.assertEqual(aprs_client._format_temperature(77), "077")

    def test_negative_value(self):
        """A negative temperature must render with a leading "-" and 2 zero-padded digits."""
        self.assertEqual(aprs_client._format_temperature(-5), "-05")

    def test_clamped_to_max(self):
        """A temperature above the field's representable range must clamp to "999"."""
        self.assertEqual(aprs_client._format_temperature(5000), "999")

    def test_clamped_to_min(self):
        """A temperature below the field's representable range must clamp to "-99"."""
        self.assertEqual(aprs_client._format_temperature(-500), "-99")


class FormatHumidityTests(unittest.TestCase):
    """Unit tests for aprs_client._format_humidity()."""

    def test_typical_value(self):
        """A typical humidity percentage must format as its plain 2-digit value."""
        self.assertEqual(aprs_client._format_humidity(55), "55")

    def test_100_percent_is_00(self):
        """100% humidity must format as "00", per APRS's convention for representing exactly 100%."""
        self.assertEqual(aprs_client._format_humidity(100), "00")

    def test_clamped_to_minimum_of_1(self):
        """0% humidity must clamp to "01", since APRS's "00" is reserved to mean 100%."""
        self.assertEqual(aprs_client._format_humidity(0), "01")


class BuildWxSegmentTests(unittest.TestCase):
    """Unit tests for aprs_client._build_wx_segment()."""

    def test_wind_pair_present(self):
        """With both wind direction and speed present, the segment must start with "<dir>/<speed>"."""
        segment = aprs_client._build_wx_segment({"wind_dir_deg": 202, "wind_speed_mph": 5})
        self.assertTrue(segment.startswith("202/005"))

    def test_missing_wind_pair_uses_placeholder(self):
        """With no wind data at all, the segment must start with the "..." placeholder pair."""
        segment = aprs_client._build_wx_segment({})
        self.assertTrue(segment.startswith(".../..."))

    def test_partial_wind_pair_still_uses_placeholder(self):
        """With only one of direction/speed present, the segment must still use the placeholder pair (both or neither)."""
        segment = aprs_client._build_wx_segment({"wind_dir_deg": 202})
        self.assertTrue(segment.startswith(".../..."))

    def test_optional_fields_appended_in_fixed_order(self):
        """Every optional field present must be appended in APRS's fixed field order."""
        fields = {
            "wind_dir_deg": 202, "wind_speed_mph": 5, "wind_gust_mph": 10,
            "temp_f": 77, "rain_1h_hundredths_in": 0, "rain_last_24h_hundredths_in": 0,
            "rain_since_midnight_hundredths_in": 0,
            "humidity_pct": 50, "pressure_tenths_hpa": 10132,
        }
        segment = aprs_client._build_wx_segment(fields)
        self.assertEqual(segment, "202/005g010t077r000p000P000h50b10132")

    def test_rain_last_24h_field_uses_lowercase_p(self):
        """rain_last_24h_hundredths_in must be formatted as APRS's lowercase p field, distinct from P."""
        segment = aprs_client._build_wx_segment({"rain_last_24h_hundredths_in": 12})
        self.assertIn("p012", segment)
        self.assertNotIn("P012", segment)

    def test_absent_optional_fields_are_omitted(self):
        """A field not present in the input dict must be omitted entirely from the segment, not filled with a placeholder."""
        segment = aprs_client._build_wx_segment({"wind_dir_deg": 0, "wind_speed_mph": 0, "temp_f": 32})
        self.assertNotIn("g", segment)
        self.assertIn("t032", segment)


class BuildWeatherPacketTests(unittest.TestCase):
    """Unit tests for aprs_client.build_weather_packet()."""

    def test_includes_station_id_position_and_wx_segment(self):
        """The built packet must start with the APRS station header, include the formatted position and weather segment, and end with the software-name comment."""
        config = {"station_id": "CW1234", "latitude": 49.0583, "longitude": -72.0292}
        packet = aprs_client.build_weather_packet(config, 1704067200000, {"temp_f": 32})
        self.assertTrue(packet.startswith("CW1234>APRS,TCPIP*:@"))
        self.assertIn("4903.50N/07201.75W", packet)
        self.assertIn("t032", packet)
        self.assertTrue(packet.endswith(aprs_client.SOFTWARE_NAME))


class BuildLoginLineTests(unittest.TestCase):
    """Unit tests for aprs_client._build_login_line()."""

    def test_format(self):
        """The login line must follow APRS-IS's "user CALL pass CODE vers NAME VERSION" format exactly."""
        config = {"station_id": "CW1234", "passcode": "-1"}
        line = aprs_client._build_login_line(config)
        self.assertEqual(
            line, f"user CW1234 pass -1 vers {aprs_client.SOFTWARE_NAME} {aprs_client.SOFTWARE_VERSION}"
        )


class _FakeStream:
    """In-memory stand-in for the buffered stream returned by socket.makefile().

    Serves a fixed, pre-scripted sequence of `readline()` responses (the
    server's banner, then its login response) and records everything
    written to it via `write()`, so aprs_client.publish() can be exercised
    without a real TCP connection.
    """

    def __init__(self, banner, login_response):
        """Create the fake stream with the two lines it will serve in order.

        Args:
            banner: bytes to return from the first `readline()` call
                (the APRS-IS server's informational banner).
            login_response: bytes to return from the second `readline()`
                call (the server's "# logresp ..." response to the login
                line).
        """
        self._reads = [banner, login_response]
        # Records every chunk passed to write(), for assertions on what
        # publish() actually sent.
        self.written = []

    def readline(self):
        """Return the next scripted response, in the order given to __init__."""
        return self._reads.pop(0)

    def write(self, data):
        """Record `data` in `self.written` instead of sending it anywhere."""
        self.written.append(data)

    def flush(self):
        """No-op — nothing is buffered that needs flushing in this fake."""
        pass

    def __enter__(self):
        """Support use as a context manager, mirroring a real socket file object."""
        return self

    def __exit__(self, *exc_info):
        """No cleanup needed; never suppresses an exception."""
        return False


class _FakeSocket:
    """In-memory stand-in for the socket returned by socket.create_connection().

    Hands back a pre-built `_FakeStream` from `makefile()` instead of
    opening a real file descriptor, so tests can control exactly what the
    "server" sends back.
    """

    def __init__(self, stream):
        """Create the fake socket wrapping a given `_FakeStream`.

        Args:
            stream: the `_FakeStream` instance `makefile()` should return.
        """
        self._stream = stream

    def settimeout(self, timeout):
        """No-op — timeouts are irrelevant to this in-memory fake."""
        pass

    def makefile(self, mode):
        """Return the wrapped `_FakeStream`, ignoring the requested `mode`."""
        return self._stream

    def __enter__(self):
        """Support use as a context manager, mirroring a real socket."""
        return self

    def __exit__(self, *exc_info):
        """No cleanup needed; never suppresses an exception."""
        return False


class PublishTests(unittest.TestCase):
    """Unit tests for aprs_client.publish()."""

    def setUp(self):
        """Set up a fake CWOP config plus mock logger/status_tracker for use by each test."""
        self.config = {"station_id": "CW1234", "passcode": "-1", "latitude": 1.0, "longitude": 2.0,
                        "host": "cwop.aprs.net", "port": 14580}
        self.logger = mock.MagicMock()
        self.status_tracker = mock.MagicMock()

    def test_empty_fields_raises_without_connecting(self):
        """An empty fields dict must raise CWOPPublishError without ever opening a socket connection."""
        with mock.patch("socket.create_connection") as create_connection:
            with self.assertRaises(aprs_client.CWOPPublishError):
                aprs_client.publish(self.config, self.logger, self.status_tracker, 1704067200000, {})
        create_connection.assert_not_called()

    def test_successful_publish_returns_login_response_and_records_success(self):
        """A verified login must return the server's login response text, record success on the status tracker, and log no warning."""
        stream = _FakeStream(b"# banner\r\n", b"# logresp CW1234 verified, server FOURTH\r\n")
        fake_socket = _FakeSocket(stream)
        with mock.patch("socket.create_connection", return_value=fake_socket):
            result = aprs_client.publish(self.config, self.logger, self.status_tracker, 1704067200000, {"temp_f": 32})
        self.assertIn("verified", result)
        self.status_tracker.record_request_result.assert_called_once_with(True)
        self.logger.warning.assert_not_called()

    def test_unverified_login_logs_warning_but_still_succeeds(self):
        """An unverified login must still be treated as a successful publish, but must log a WARNING line."""
        stream = _FakeStream(b"# banner\r\n", b"# logresp CW1234 unverified, server FOURTH\r\n")
        fake_socket = _FakeSocket(stream)
        with mock.patch("socket.create_connection", return_value=fake_socket):
            result = aprs_client.publish(self.config, self.logger, self.status_tracker, 1704067200000, {"temp_f": 32})
        self.assertIn("unverified", result)
        self.logger.warning.assert_called_once()

    def test_connection_failure_raises_and_records_failure(self):
        """A failed TCP connection must raise CWOPPublishError and record the failure (with an error detail) on the status tracker."""
        with mock.patch("socket.create_connection", side_effect=OSError("connection refused")):
            with self.assertRaises(aprs_client.CWOPPublishError):
                aprs_client.publish(self.config, self.logger, self.status_tracker, 1704067200000, {"temp_f": 32})
        self.status_tracker.record_request_result.assert_called_once_with(False, error_detail=mock.ANY)

    def test_timeout_raises(self):
        """A socket timeout while connecting must raise CWOPPublishError."""
        with mock.patch("socket.create_connection", side_effect=socket.timeout()):
            with self.assertRaises(aprs_client.CWOPPublishError):
                aprs_client.publish(self.config, self.logger, self.status_tracker, 1704067200000, {"temp_f": 32})


if __name__ == "__main__":
    unittest.main()
