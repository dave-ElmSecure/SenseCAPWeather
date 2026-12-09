#!/usr/bin/env python3
"""ntfy publish client for the SenseCAP ntfy Notifier.

Sends one notification as ntfy's plain-HTTP publish: a ``POST`` of the
message text to ``<server>/<topic>``, with the title, priority and tags
in headers (https://docs.ntfy.sh/publish/). An access token, when
configured, goes in an ``Authorization: Bearer`` header.

On ntfy.sh an open topic's name works like a password (anyone who knows
it can read and post), so the topic is masked in what gets logged: the
logged URL is ``<server>/********``, passed to
``http_client.logged_request`` as its ``logged_url``.
"""
import urllib.request

import http_client


class NtfyError(Exception):
    """Raised when a notification could not be delivered.

    Covers a transport failure and any non-200 status. The caller logs it
    and leaves the alert state untouched, so the same notification is
    tried again on the next check.
    """


def _header_safe(text):
    """Makes `text` safe for an HTTP header, which urllib sends as Latin-1.

    Args:
        text (str): A title or tag list.

    Returns:
        str: `text` with any character outside Latin-1 replaced by "?".
        The titles this daemon sends are ASCII, so this is a guard only.
    """
    return text.encode("latin-1", errors="replace").decode("latin-1")


def build_request(cfg, title, message, tags, priority=None):
    """Builds the ntfy publish request.

    Args:
        cfg (dict): As returned by ``config.load_config()`` — uses
            ``server``, ``topic``, ``token``, ``priority``.
        title (str): Notification title.
        message (str): Notification body (UTF-8).
        tags (str): Comma-separated ntfy tags, e.g. ``"warning"``.
        priority (str | None): ntfy priority for this notification (one of
            ``config.PRIORITIES``); None = the configured ``priority``. NWS
            alerts pass their own, chosen by severity.

    Returns:
        urllib.request.Request: The ``POST``, ready to send.
    """
    headers = {
        "Title": _header_safe(title),
        "Priority": priority or cfg["priority"],
        "Tags": _header_safe(tags),
        "Content-Type": "text/plain; charset=utf-8",
    }
    if cfg["token"]:
        headers["Authorization"] = f"Bearer {cfg['token']}"
    return urllib.request.Request(
        f"{cfg['server']}/{cfg['topic']}",
        data=message.encode("utf-8"),
        method="POST",
        headers=headers,
    )


def logged_url(cfg):
    """The URL to log for a publish: the server with the topic masked.

    Args:
        cfg (dict): Uses ``server``.

    Returns:
        str: ``<server>/********``.
    """
    return f"{cfg['server']}/********"


def send(cfg, logger, status_tracker, title, message, tags, priority=None):
    """Delivers one notification.

    Args:
        cfg (dict): As returned by ``config.load_config()``.
        logger (daemon_logging.DailyRotatingLogger): Passed to
            ``http_client.logged_request``.
        status_tracker (daemon_status.StatusTracker): Same.
        title (str): Notification title.
        message (str): Notification body.
        tags (str): ntfy tags.
        priority (str | None): Passed to :func:`build_request`.

    Raises:
        NtfyError: If the request failed outright or ntfy answered
            anything but 200 (e.g. 401/403 for a bad token, 429 when the
            server's rate limit is hit).
    """
    request = build_request(cfg, title, message, tags, priority)
    try:
        status, body = http_client.logged_request(
            request,
            description="ntfy publish",
            logger=logger,
            status_tracker=status_tracker,
            logged_url=logged_url(cfg),
        )
    except http_client.RequestFailed as exc:
        raise NtfyError(str(exc)) from exc
    if status != 200:
        text = body.decode("utf-8", errors="replace").strip()
        raise NtfyError(f"ntfy returned HTTP {status}: {text[:200]!r}")
