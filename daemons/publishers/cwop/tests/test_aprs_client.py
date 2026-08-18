import socket
import unittest
from unittest import mock

import testutil  # noqa: F401

import aprs_client


class FormatLatitudeTests(unittest.TestCase):
    def test_northern_hemisphere(self):
        self.assertEqual(aprs_client._format_latitude(49.0583), "4903.50N")

    def test_southern_hemisphere(self):
        self.assertEqual(aprs_client._format_latitude(-33.5), "3330.00S")

    def test_result_is_exactly_8_characters(self):
        self.assertEqual(len(aprs_client._format_latitude(5.25)), 8)


class FormatLongitudeTests(unittest.TestCase):
    def test_western_hemisphere(self):
        self.assertEqual(aprs_client._format_longitude(-72.0292), "07201.75W")

    def test_eastern_hemisphere(self):
        self.assertEqual(aprs_client._format_longitude(139.5), "13930.00E")

    def test_result_is_exactly_9_characters(self):
        self.assertEqual(len(aprs_client._format_longitude(5.25)), 9)


class FormatUnsignedTests(unittest.TestCase):
    def test_zero_pads(self):
        self.assertEqual(aprs_client._format_unsigned(5, 3), "005")

    def test_clamps_negative_to_zero(self):
        self.assertEqual(aprs_client._format_unsigned(-5, 3), "000")

    def test_clamps_to_max_for_width(self):
        self.assertEqual(aprs_client._format_unsigned(99999, 3), "999")


class FormatTemperatureTests(unittest.TestCase):
    def test_positive_value(self):
        self.assertEqual(aprs_client._format_temperature(77), "077")

    def test_negative_value(self):
        self.assertEqual(aprs_client._format_temperature(-5), "-05")

    def test_clamped_to_max(self):
        self.assertEqual(aprs_client._format_temperature(5000), "999")

    def test_clamped_to_min(self):
        self.assertEqual(aprs_client._format_temperature(-500), "-99")


class FormatHumidityTests(unittest.TestCase):
    def test_typical_value(self):
        self.assertEqual(aprs_client._format_humidity(55), "55")

    def test_100_percent_is_00(self):
        self.assertEqual(aprs_client._format_humidity(100), "00")

    def test_clamped_to_minimum_of_1(self):
        self.assertEqual(aprs_client._format_humidity(0), "01")


class BuildWxSegmentTests(unittest.TestCase):
    def test_wind_pair_present(self):
        segment = aprs_client._build_wx_segment({"wind_dir_deg": 202, "wind_speed_mph": 5})
        self.assertTrue(segment.startswith("202/005"))

    def test_missing_wind_pair_uses_placeholder(self):
        segment = aprs_client._build_wx_segment({})
        self.assertTrue(segment.startswith(".../..."))

    def test_partial_wind_pair_still_uses_placeholder(self):
        segment = aprs_client._build_wx_segment({"wind_dir_deg": 202})
        self.assertTrue(segment.startswith(".../..."))

    def test_optional_fields_appended_in_fixed_order(self):
        fields = {
            "wind_dir_deg": 202, "wind_speed_mph": 5, "wind_gust_mph": 10,
            "temp_f": 77, "rain_1h_hundredths_in": 0, "rain_since_midnight_hundredths_in": 0,
            "humidity_pct": 50, "pressure_tenths_hpa": 10132,
        }
        segment = aprs_client._build_wx_segment(fields)
        self.assertEqual(segment, "202/005g010t077r000P000h50b10132")

    def test_absent_optional_fields_are_omitted(self):
        segment = aprs_client._build_wx_segment({"wind_dir_deg": 0, "wind_speed_mph": 0, "temp_f": 32})
        self.assertNotIn("g", segment)
        self.assertIn("t032", segment)


class BuildWeatherPacketTests(unittest.TestCase):
    def test_includes_station_id_position_and_wx_segment(self):
        config = {"station_id": "CW1234", "latitude": 49.0583, "longitude": -72.0292}
        packet = aprs_client.build_weather_packet(config, 1704067200000, {"temp_f": 32})
        self.assertTrue(packet.startswith("CW1234>APRS,TCPIP*:@"))
        self.assertIn("4903.50N/07201.75W", packet)
        self.assertIn("t032", packet)
        self.assertTrue(packet.endswith(aprs_client.SOFTWARE_NAME))


class BuildLoginLineTests(unittest.TestCase):
    def test_format(self):
        config = {"station_id": "CW1234", "passcode": "-1"}
        line = aprs_client._build_login_line(config)
        self.assertEqual(
            line, f"user CW1234 pass -1 vers {aprs_client.SOFTWARE_NAME} {aprs_client.SOFTWARE_VERSION}"
        )


class _FakeStream:
    def __init__(self, banner, login_response):
        self._reads = [banner, login_response]
        self.written = []

    def readline(self):
        return self._reads.pop(0)

    def write(self, data):
        self.written.append(data)

    def flush(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


class _FakeSocket:
    def __init__(self, stream):
        self._stream = stream

    def settimeout(self, timeout):
        pass

    def makefile(self, mode):
        return self._stream

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


class PublishTests(unittest.TestCase):
    def setUp(self):
        self.config = {"station_id": "CW1234", "passcode": "-1", "latitude": 1.0, "longitude": 2.0,
                        "host": "cwop.aprs.net", "port": 14580}
        self.logger = mock.MagicMock()
        self.status_tracker = mock.MagicMock()

    def test_empty_fields_raises_without_connecting(self):
        with mock.patch("socket.create_connection") as create_connection:
            with self.assertRaises(aprs_client.CWOPPublishError):
                aprs_client.publish(self.config, self.logger, self.status_tracker, 1704067200000, {})
        create_connection.assert_not_called()

    def test_successful_publish_returns_login_response_and_records_success(self):
        stream = _FakeStream(b"# banner\r\n", b"# logresp CW1234 verified, server FOURTH\r\n")
        fake_socket = _FakeSocket(stream)
        with mock.patch("socket.create_connection", return_value=fake_socket):
            result = aprs_client.publish(self.config, self.logger, self.status_tracker, 1704067200000, {"temp_f": 32})
        self.assertIn("verified", result)
        self.status_tracker.record_request_result.assert_called_once_with(True)
        self.logger.warning.assert_not_called()

    def test_unverified_login_logs_warning_but_still_succeeds(self):
        stream = _FakeStream(b"# banner\r\n", b"# logresp CW1234 unverified, server FOURTH\r\n")
        fake_socket = _FakeSocket(stream)
        with mock.patch("socket.create_connection", return_value=fake_socket):
            result = aprs_client.publish(self.config, self.logger, self.status_tracker, 1704067200000, {"temp_f": 32})
        self.assertIn("unverified", result)
        self.logger.warning.assert_called_once()

    def test_connection_failure_raises_and_records_failure(self):
        with mock.patch("socket.create_connection", side_effect=OSError("connection refused")):
            with self.assertRaises(aprs_client.CWOPPublishError):
                aprs_client.publish(self.config, self.logger, self.status_tracker, 1704067200000, {"temp_f": 32})
        self.status_tracker.record_request_result.assert_called_once_with(False, error_detail=mock.ANY)

    def test_timeout_raises(self):
        with mock.patch("socket.create_connection", side_effect=socket.timeout()):
            with self.assertRaises(aprs_client.CWOPPublishError):
                aprs_client.publish(self.config, self.logger, self.status_tracker, 1704067200000, {"temp_f": 32})


if __name__ == "__main__":
    unittest.main()
