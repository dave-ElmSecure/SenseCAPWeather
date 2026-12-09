"""Tests for daemons/publishers/mqtt/src/mqtt_client.py.

Covers the packet encoders against byte sequences worked out from the MQTT
3.1.1 spec, and publish_batch() end to end against a small fake broker
running on a real local socket: a successful batch (CONNECT contents,
PUBLISH topics/payloads/flags, DISCONNECT), a refused login, a broker
that never answers, a wrong PUBACK, an unreachable broker, and an empty
batch — checking the log and status bookkeeping each time.
"""
import socket
import struct
import threading
import unittest
from unittest import mock

import testutil  # noqa: F401

import mqtt_client


class EncodingTests(unittest.TestCase):
    """Unit tests for the packet-building helpers."""

    def test_remaining_length_boundaries(self):
        """Each 7-bit group boundary must encode as the spec's examples (§2.2.3)."""
        cases = {0: b"\x00", 127: b"\x7f", 128: b"\x80\x01", 16383: b"\xff\x7f",
                 16384: b"\x80\x80\x01", 268_435_455: b"\xff\xff\xff\x7f"}
        for length, expected in cases.items():
            with self.subTest(length=length):
                self.assertEqual(mqtt_client.encode_remaining_length(length), expected)

    def test_remaining_length_out_of_range_raises(self):
        """Negative or over-large lengths must be rejected."""
        for length in (-1, 268_435_456):
            with self.subTest(length=length), self.assertRaises(ValueError):
                mqtt_client.encode_remaining_length(length)

    def test_encode_string_is_length_prefixed_utf8(self):
        """Strings must be a big-endian 2-byte length followed by UTF-8 bytes."""
        self.assertEqual(mqtt_client.encode_string("°C"), b"\x00\x03\xc2\xb0C")

    def test_connect_without_login(self):
        """With no user name, CONNECT must set only the clean-session flag."""
        packet = mqtt_client.build_connect("abc")
        expected_body = b"\x00\x04MQTT\x04\x02\x00\x3c" + b"\x00\x03abc"
        self.assertEqual(packet, b"\x10" + bytes([len(expected_body)]) + expected_body)

    def test_connect_with_login(self):
        """With a user name and password, both flags must be set and both strings appended."""
        packet = mqtt_client.build_connect("c", "user", "pw")
        self.assertEqual(packet[9], 0x80 | 0x40 | 0x02)
        self.assertTrue(packet.endswith(b"\x00\x01c\x00\x04user\x00\x02pw"))

    def test_connect_drops_password_without_username(self):
        """MQTT 3.1.1 forbids a password with no user name, so it must be left out."""
        packet = mqtt_client.build_connect("c", "", "pw")
        self.assertEqual(packet[9], 0x02)
        self.assertNotIn(b"pw", packet)

    def test_publish_qos1_retained(self):
        """A retained QoS 1 PUBLISH must have first byte 0x33, then topic, packet id, payload."""
        packet = mqtt_client.build_publish("a/b", b"hi", 7, retain=True)
        self.assertEqual(packet, b"\x33\x09\x00\x03a/b\x00\x07hi")

    def test_publish_not_retained(self):
        """Without retain the RETAIN bit must be clear."""
        self.assertEqual(mqtt_client.build_publish("t", b"", 1, retain=False)[0], 0x32)

    def test_disconnect(self):
        """DISCONNECT is the fixed two bytes E0 00."""
        self.assertEqual(mqtt_client.build_disconnect(), b"\xe0\x00")


class FakeBroker:
    """A one-connection MQTT broker stand-in on 127.0.0.1, run in a thread.

    Records every packet the client sends as ``(first_byte, body)``. Its
    replies are controlled by `connack_code` (CONNACK return code, or None
    to send nothing at all) and `puback_offset` (added to each PUBACK's
    packet id, to simulate a confused broker).
    """

    def __init__(self, connack_code=0, puback_offset=0):
        """Opens the listening socket; call start() to begin serving."""
        self.connack_code = connack_code
        self.puback_offset = puback_offset
        self.packets = []
        self._server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server.bind(("127.0.0.1", 0))
        self._server.listen(1)
        self._server.settimeout(5)
        self.port = self._server.getsockname()[1]
        self._thread = threading.Thread(target=self._serve, daemon=True)

    def start(self):
        """Starts serving one connection in the background."""
        self._thread.start()

    def join(self):
        """Waits for the connection to finish and closes the listener."""
        self._thread.join(5)
        self._server.close()

    def _serve(self):
        """Handles one client: CONNACK, then a PUBACK per PUBLISH, until DISCONNECT or close."""
        try:
            conn, _ = self._server.accept()
        except OSError:
            return
        with conn:
            conn.settimeout(5)
            try:
                while True:
                    first_byte, body = mqtt_client.read_packet(conn)
                    self.packets.append((first_byte, body))
                    kind = first_byte & 0xF0
                    if kind == 0x10:
                        if self.connack_code is None:
                            return
                        conn.sendall(bytes([0x20, 2, 0, self.connack_code]))
                    elif kind == 0x30:
                        topic_len = struct.unpack("!H", body[:2])[0]
                        packet_id = struct.unpack("!H", body[2 + topic_len:4 + topic_len])[0]
                        conn.sendall(b"\x40\x02" + struct.pack("!H", packet_id + self.puback_offset))
                    elif kind == 0xE0:
                        return
            except (OSError, mqtt_client.MQTTPublishError):
                return


class PublishBatchTests(unittest.TestCase):
    """End-to-end tests of publish_batch() against FakeBroker."""

    def _cfg(self, port, username="user", password="secret"):
        """Returns a config dict pointing at a local broker on `port`."""
        return {"host": "127.0.0.1", "port": port, "tls": False, "username": username,
                "password": password, "client_id": "test-client"}

    def setUp(self):
        """Fresh mock logger and status tracker for each test."""
        self.logger = mock.MagicMock()
        self.status = mock.MagicMock()

    def test_successful_batch_sends_every_message_and_records_success(self):
        """Every message must reach the broker in order, retained at QoS 1, followed by DISCONNECT."""
        broker = FakeBroker()
        broker.start()
        messages = [("a/config", b"{}", True), ("a/state", b'{"t": 1}', True)]
        count = mqtt_client.publish_batch(self._cfg(broker.port), self.logger, self.status, messages)
        broker.join()

        self.assertEqual(count, 2)
        kinds = [first & 0xF0 for first, _ in broker.packets]
        self.assertEqual(kinds, [0x10, 0x30, 0x30, 0xE0])
        connect_body = broker.packets[0][1]
        self.assertIn(b"test-client", connect_body)
        self.assertIn(b"user", connect_body)
        first_publish, second_publish = broker.packets[1], broker.packets[2]
        self.assertEqual(first_publish[0], 0x33)
        self.assertTrue(first_publish[1].startswith(b"\x00\x08a/config\x00\x01"))
        self.assertTrue(second_publish[1].endswith(b'{"t": 1}'))
        self.status.record_request_result.assert_called_once_with(True)
        self.logger.success.assert_called_once()

    def test_password_never_reaches_the_log(self):
        """Neither the SUCCESS nor any other log line may contain the broker password."""
        broker = FakeBroker()
        broker.start()
        mqtt_client.publish_batch(self._cfg(broker.port), self.logger, self.status, [("t", b"x", True)])
        broker.join()
        logged = " ".join(str(call) for call in self.logger.mock_calls)
        self.assertNotIn("secret", logged)

    def test_refused_login_raises_and_records_failure(self):
        """A CONNACK with code 4 must raise naming the reason, and count as a failed request."""
        broker = FakeBroker(connack_code=4)
        broker.start()
        with self.assertRaises(mqtt_client.MQTTPublishError) as ctx:
            mqtt_client.publish_batch(self._cfg(broker.port), self.logger, self.status, [("t", b"x", True)])
        broker.join()
        self.assertIn("bad user name or password", str(ctx.exception))
        self.status.record_request_result.assert_called_once()
        self.assertFalse(self.status.record_request_result.call_args.args[0])
        self.logger.failure.assert_called_once()

    def test_broker_closing_without_connack_raises(self):
        """A broker that hangs up instead of answering CONNECT must be a failure, not a hang."""
        broker = FakeBroker(connack_code=None)
        broker.start()
        with self.assertRaises(mqtt_client.MQTTPublishError):
            mqtt_client.publish_batch(self._cfg(broker.port), self.logger, self.status, [("t", b"x", True)])
        broker.join()

    def test_mismatched_puback_raises(self):
        """A PUBACK for the wrong packet id must fail the batch."""
        broker = FakeBroker(puback_offset=1)
        broker.start()
        with self.assertRaises(mqtt_client.MQTTPublishError) as ctx:
            mqtt_client.publish_batch(self._cfg(broker.port), self.logger, self.status, [("t", b"x", True)])
        broker.join()
        self.assertIn("PUBACK", str(ctx.exception))

    def test_unreachable_broker_raises_and_records_failure(self):
        """A refused TCP connection must raise MQTTPublishError and count as a failed request."""
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            free_port = probe.getsockname()[1]
        with self.assertRaises(mqtt_client.MQTTPublishError):
            mqtt_client.publish_batch(self._cfg(free_port), self.logger, self.status, [("t", b"x", True)])
        self.assertFalse(self.status.record_request_result.call_args.args[0])

    def test_empty_batch_raises_without_connecting(self):
        """An empty batch is a caller error, raised before any connection or bookkeeping."""
        with mock.patch.object(mqtt_client, "_open_connection") as open_connection:
            with self.assertRaises(mqtt_client.MQTTPublishError):
                mqtt_client.publish_batch(self._cfg(1), self.logger, self.status, [])
        open_connection.assert_not_called()
        self.status.record_request_result.assert_not_called()


if __name__ == "__main__":
    unittest.main()
