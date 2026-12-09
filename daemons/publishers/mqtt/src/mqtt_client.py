#!/usr/bin/env python3
"""A minimal MQTT 3.1.1 publishing client, standard library only.

This repo takes no third-party packages (see the top-level CLAUDE.md), so
rather than depend on ``paho-mqtt`` this module speaks just the slice of
MQTT 3.1.1 (OASIS standard, https://docs.oasis-open.org/mqtt/mqtt/v3.1.1/)
a publish-only client needs — the same choice
``daemons/publishers/cwop/src/aprs_client.py`` makes for APRS-IS:

    1. Open a TCP connection (optionally wrapped in TLS) to the broker.
    2. Send CONNECT (clean session, optional username/password) and wait
       for CONNACK; a non-zero return code is a refused connection.
    3. Send each message as a QoS 1 PUBLISH and wait for its PUBACK, so a
       "success" here means the broker has actually taken the message —
       stronger than CWOP's fire-and-forget send.
    4. Send DISCONNECT and close.

One connection per batch of messages, not a long-lived session: the
publisher only has something to say every ~5 minutes, so connecting each
time keeps this module free of keep-alive pings, reconnect logic and a
background reader thread. Home Assistant learns that the station has gone
quiet from each sensor's ``expire_after`` (see ``ha_discovery.py``)
rather than from a broker-held "last will" message, which would need that
long-lived session.

Not implemented, because a publisher never needs them: SUBSCRIBE, QoS 2,
receiving PUBLISH packets, persistent sessions, and MQTT 5.

Like ``aprs_client``, this can't reuse ``http_client.logged_request``
(which is built around ``urllib.request.Request``), so :func:`publish_batch`
does its own SUCCESS/FAILURE logging and
``status_tracker.record_request_result`` bookkeeping, once per batch, so
the daemon's status report reads the same as every other daemon's.
"""
import socket
import ssl
import struct

#: MQTT control-packet type bytes (the high nibble of the fixed header's
#: first byte, MQTT 3.1.1 §2.2.1), already shifted into place. PUBLISH's
#: low nibble carries its DUP/QoS/RETAIN flags, added by build_publish().
_CONNECT = 0x10
_CONNACK = 0x20
_PUBLISH = 0x30
_PUBACK = 0x40
_DISCONNECT = 0xE0

#: PUBLISH flag bits (MQTT 3.1.1 §3.3.1): QoS 1 is 0b01 shifted left one
#: bit, RETAIN is the lowest bit.
_PUBLISH_QOS1 = 0x02
_PUBLISH_RETAIN = 0x01

#: CONNECT flag bits (MQTT 3.1.1 §3.1.2.3).
_FLAG_USERNAME = 0x80
_FLAG_PASSWORD = 0x40
_FLAG_CLEAN_SESSION = 0x02

#: Protocol level byte for MQTT 3.1.1 (§3.1.2.2).
_PROTOCOL_LEVEL_311 = 4

#: Keep-alive, in seconds, sent in CONNECT (§3.1.2.10). A connection here
#: lasts a second or two, far shorter than this, so no PINGREQ is ever
#: needed; it only has to be non-zero and comfortably longer than a batch.
_KEEP_ALIVE_SECONDS = 60

#: Socket timeout, in seconds, for connecting and for each read/write —
#: the same value aprs_client uses, and well under the publisher's minimum
#: check interval so a hung broker can't stack checks up behind it.
SOCKET_TIMEOUT_SECONDS = 15

#: Largest value MQTT's variable-length "remaining length" field can hold
#: (four 7-bit groups, §2.2.3): 268,435,455 bytes.
_MAX_REMAINING_LENGTH = 268_435_455

#: Human-readable meanings of CONNACK's non-zero return codes (§3.2.2.3),
#: used to make a refused-connection log line say why.
CONNACK_REASONS = {
    1: "unacceptable protocol version",
    2: "client identifier rejected",
    3: "server unavailable",
    4: "bad user name or password",
    5: "not authorized",
}


class MQTTPublishError(Exception):
    """Raised when a batch of messages could not be delivered to the broker.

    Covers DNS/connection/TLS failures, timeouts, a refused CONNACK, and a
    broker that answers with something other than the expected CONNACK or
    PUBACK. Callers catch just this one type to decide that the reading
    should be retried on the next check.
    """


def encode_remaining_length(length):
    """Encodes a fixed header's "remaining length" (MQTT 3.1.1 §2.2.3).

    Args:
        length (int): Byte count of the rest of the packet, 0 to
            :data:`_MAX_REMAINING_LENGTH`.

    Returns:
        bytes: 1-4 bytes, 7 bits of length per byte, least significant
        group first, with the top bit set on every byte but the last.

    Raises:
        ValueError: If `length` is negative or too large for MQTT.
    """
    if length < 0 or length > _MAX_REMAINING_LENGTH:
        raise ValueError(f"MQTT remaining length out of range: {length}")
    encoded = bytearray()
    while True:
        digit = length % 128
        length //= 128
        if length > 0:
            digit |= 0x80
        encoded.append(digit)
        if length == 0:
            return bytes(encoded)


def encode_string(text):
    """Encodes a UTF-8 string the way MQTT does (§1.5.3).

    Args:
        text (str): Any string whose UTF-8 form is at most 65,535 bytes.

    Returns:
        bytes: A 2-byte big-endian length followed by the UTF-8 bytes.

    Raises:
        ValueError: If the encoded string is longer than 65,535 bytes.
    """
    data = text.encode("utf-8")
    if len(data) > 0xFFFF:
        raise ValueError("MQTT string longer than 65535 bytes")
    return struct.pack("!H", len(data)) + data


def build_connect(client_id, username=None, password=None):
    """Builds a CONNECT packet for a clean, non-persistent session.

    Args:
        client_id (str): The client identifier the broker sees (1-23
            characters is the only range every broker must accept, but
            Mosquitto and Home Assistant's broker accept longer ones).
        username (str | None): Broker user name, or None/"" for none.
        password (str | None): Broker password, or None/"" for none. MQTT
            3.1.1 only allows a password alongside a user name, so a
            password with no user name is dropped.

    Returns:
        bytes: The complete packet, fixed header included.
    """
    flags = _FLAG_CLEAN_SESSION
    payload = encode_string(client_id)
    if username:
        flags |= _FLAG_USERNAME
        payload += encode_string(username)
        if password:
            flags |= _FLAG_PASSWORD
            payload += encode_string(password)
    variable_header = (
        encode_string("MQTT")
        + bytes([_PROTOCOL_LEVEL_311, flags])
        + struct.pack("!H", _KEEP_ALIVE_SECONDS)
    )
    body = variable_header + payload
    return bytes([_CONNECT]) + encode_remaining_length(len(body)) + body


def build_publish(topic, payload, packet_id, retain=True):
    """Builds a QoS 1 PUBLISH packet.

    Args:
        topic (str): Topic name; must not contain the ``+``/``#``
            wildcards (§4.7.1) — callers build topics from fixed parts.
        payload (bytes): Message body, sent as-is.
        packet_id (int): 1-65535, unique among this connection's
            unacknowledged messages; echoed back in the PUBACK.
        retain (bool): Whether the broker keeps this as the topic's last
            known value for future subscribers — True for both discovery
            configs and state, so Home Assistant gets them after a restart.

    Returns:
        bytes: The complete packet, fixed header included.
    """
    first_byte = _PUBLISH | _PUBLISH_QOS1 | (_PUBLISH_RETAIN if retain else 0)
    body = encode_string(topic) + struct.pack("!H", packet_id) + payload
    return bytes([first_byte]) + encode_remaining_length(len(body)) + body


def build_disconnect():
    """Builds a DISCONNECT packet (§3.14).

    Returns:
        bytes: The two-byte packet ``E0 00``.
    """
    return bytes([_DISCONNECT, 0])


def _read_exactly(sock, count):
    """Reads exactly `count` bytes from `sock`.

    Args:
        sock (socket.socket): A connected socket with a timeout set.
        count (int): Bytes wanted, 0 or more.

    Returns:
        bytes: Exactly `count` bytes.

    Raises:
        MQTTPublishError: If the broker closes the connection first.
        OSError: On a socket error or timeout (left to the caller).
    """
    chunks = bytearray()
    while len(chunks) < count:
        chunk = sock.recv(count - len(chunks))
        if not chunk:
            raise MQTTPublishError("broker closed the connection unexpectedly")
        chunks.extend(chunk)
    return bytes(chunks)


def read_packet(sock):
    """Reads one whole MQTT packet from `sock`.

    Args:
        sock (socket.socket): A connected socket with a timeout set.

    Returns:
        tuple[int, bytes]: ``(first_byte, body)`` — the fixed header's
        first byte (packet type and flags) and everything after the
        remaining-length field.

    Raises:
        MQTTPublishError: If the connection closes mid-packet or the
            remaining-length field is malformed (more than 4 bytes).
        OSError: On a socket error or timeout.
    """
    first_byte = _read_exactly(sock, 1)[0]
    multiplier = 1
    length = 0
    for _ in range(4):
        digit = _read_exactly(sock, 1)[0]
        length += (digit & 0x7F) * multiplier
        if not digit & 0x80:
            break
        multiplier *= 128
    else:
        raise MQTTPublishError("malformed remaining length from broker")
    return first_byte, _read_exactly(sock, length)


def _expect_connack(sock):
    """Waits for the broker's CONNACK and checks it accepted the connection.

    Args:
        sock (socket.socket): The socket CONNECT was just sent on.

    Raises:
        MQTTPublishError: If the reply isn't a CONNACK, or its return code
            is non-zero (the message names the reason, e.g. "bad user name
            or password").
    """
    first_byte, body = read_packet(sock)
    if first_byte & 0xF0 != _CONNACK or len(body) != 2:
        raise MQTTPublishError(f"expected CONNACK, got packet type 0x{first_byte:02X}")
    return_code = body[1]
    if return_code != 0:
        reason = CONNACK_REASONS.get(return_code, "unknown reason")
        raise MQTTPublishError(f"broker refused the connection: {reason} (code {return_code})")


def _expect_puback(sock, packet_id):
    """Waits for the PUBACK acknowledging `packet_id`.

    Args:
        sock (socket.socket): The socket the PUBLISH was sent on.
        packet_id (int): The packet identifier that PUBLISH carried.

    Raises:
        MQTTPublishError: If the reply isn't a PUBACK for `packet_id`.
    """
    first_byte, body = read_packet(sock)
    if first_byte & 0xF0 != _PUBACK or len(body) != 2:
        raise MQTTPublishError(f"expected PUBACK, got packet type 0x{first_byte:02X}")
    acked_id = struct.unpack("!H", body)[0]
    if acked_id != packet_id:
        raise MQTTPublishError(f"PUBACK for packet {acked_id}, expected {packet_id}")


def _open_connection(cfg):
    """Opens the TCP (and, if configured, TLS) connection to the broker.

    Args:
        cfg (dict): As returned by ``config.load_config()`` — needs
            ``host``, ``port`` and ``tls``.

    Returns:
        socket.socket: A connected socket with
        :data:`SOCKET_TIMEOUT_SECONDS` set. With ``tls`` on, the
        broker's certificate is verified against the system trust store
        and the host name, Python's default.

    Raises:
        OSError: On DNS, connection or TLS handshake failure.
    """
    sock = socket.create_connection((cfg["host"], cfg["port"]), timeout=SOCKET_TIMEOUT_SECONDS)
    if cfg["tls"]:
        try:
            sock = ssl.create_default_context().wrap_socket(sock, server_hostname=cfg["host"])
        except BaseException:
            sock.close()
            raise
    sock.settimeout(SOCKET_TIMEOUT_SECONDS)
    return sock


def publish_batch(cfg, logger, status_tracker, messages):
    """Connects, publishes every message at QoS 1, and disconnects.

    Args:
        cfg (dict): As returned by ``config.load_config()``.
        logger (daemon_logging.DailyRotatingLogger): Gets one SUCCESS or
            FAILURE line for the batch. The password is never logged.
        status_tracker (daemon_status.StatusTracker): Gets one
            ``record_request_result`` for the batch, success or failure.
        messages (list[tuple[str, bytes, bool]]): ``(topic, payload,
            retain)`` triples, sent in order. At most 65,535 per batch
            (one packet identifier each).

    Returns:
        int: The number of messages the broker acknowledged (always
        ``len(messages)`` on return, since any failure raises).

    Raises:
        MQTTPublishError: If the batch is empty, or anything goes wrong
            connecting, logging in, or publishing. Messages acknowledged
            before the failure stay with the broker; the caller simply
            resends the whole batch next time, which is harmless because
            every message is retained and idempotent.
    """
    description = f"MQTT publish to {cfg['host']}:{cfg['port']}"
    if not messages:
        raise MQTTPublishError(f"{description}: nothing to publish")
    if len(messages) > 0xFFFF:
        raise MQTTPublishError(f"{description}: too many messages in one batch ({len(messages)})")

    try:
        sock = _open_connection(cfg)
        try:
            sock.sendall(build_connect(cfg["client_id"], cfg["username"], cfg["password"]))
            _expect_connack(sock)
            for packet_id, (topic, payload, retain) in enumerate(messages, start=1):
                sock.sendall(build_publish(topic, payload, packet_id, retain))
                _expect_puback(sock, packet_id)
            sock.sendall(build_disconnect())
        finally:
            sock.close()
    except (OSError, MQTTPublishError) as exc:
        reason = f"{description}: {exc}"
        logger.failure(reason)
        status_tracker.record_request_result(False, error_detail=reason)
        raise MQTTPublishError(reason) from exc

    logger.success(f"{description}: {len(messages)} message(s) acknowledged")
    status_tracker.record_request_result(True)
    return len(messages)
