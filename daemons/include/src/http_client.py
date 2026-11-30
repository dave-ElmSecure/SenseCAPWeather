#!/usr/bin/env python3
"""Shared, logged HTTP request helper for all SenseCAP Weather daemons.

daemons/REQUIREMENTS.md requires that "All url requests and return status
will be logged", and that logging use the SUCCESS/FAILURE/ERROR
vocabulary from :mod:`daemon_logging`. Every daemon that talks to an
outside HTTP API (the poller talking to SenseCAP today; a future pusher
daemon talking to Weather Underground or similar) needs the same three
things around every request it makes: send it, log the outcome, and
update the shared request counters from :mod:`daemon_status`. This module
does all three in one call so individual daemons don't reimplement (or
subtly diverge on) that plumbing.
"""
import urllib.error
import urllib.parse
import urllib.request


#: Query-parameter names whose values are secrets and must never reach a
#: log file. Matched case-insensitively, so Weather Underground's
#: ``PASSWORD`` and a lowercase ``password`` are both covered. ``key`` is
#: Weathercloud's device key and ``appid`` OpenWeatherMap's API key — both
#: carried in the query string by those publishers' upload requests.
_SECRET_QUERY_PARAMS = frozenset({"password", "passwd", "pass", "key", "appid"})

#: What a redacted value is replaced with in logged URLs — a fixed-width
#: mask, deliberately not the secret's real length, so the log doesn't
#: leak how long the credential is.
_REDACTION = "*" * 8


def redact_url(url):
    """Returns `url` with any secret query-parameter values masked.

    daemons/REQUIREMENTS.md requires that every URL request be logged,
    but the Weather Underground PWS Upload Protocol carries the station
    key in a ``PASSWORD`` query parameter (see
    ``wunderground_client.build_request``), so logging the URL verbatim
    writes that credential in cleartext into every log line and into the
    rotated daily files. Masking it here — in the one place every daemon
    funnels its request logging through — keeps the requirement
    satisfied (the URL and its parameters are still logged) without the
    log becoming a place credentials are stored.

    Args:
        url (str): The full request URL, as taken from
            ``urllib.request.Request.full_url``.

    Returns:
        str: The same URL with the value of every query parameter named
        in :data:`_SECRET_QUERY_PARAMS` replaced by :data:`_REDACTION`.
        A URL with no query string, or none of those parameters, is
        returned unchanged.
    """
    parts = urllib.parse.urlsplit(url)
    if not parts.query:
        return url
    # keep_blank_values so a valueless parameter survives the round-trip
    # rather than being silently dropped from the logged URL.
    pairs = urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
    if not any(name.lower() in _SECRET_QUERY_PARAMS for name, _ in pairs):
        return url
    redacted = [
        (name, _REDACTION if name.lower() in _SECRET_QUERY_PARAMS else value)
        for name, value in pairs
    ]
    # safe="*" keeps the mask readable as literal asterisks in the log
    # rather than percent-encoding it to "%2A%2A...". This URL is only
    # ever logged, never sent, so the encoding only has to be legible.
    return urllib.parse.urlunsplit(
        parts._replace(query=urllib.parse.urlencode(redacted, safe="*"))
    )


class RequestFailed(Exception):
    """Raised when a request could not be completed at all.

    This covers network-level failures (DNS, connection refused, TLS
    errors, timeouts) — situations where there is no HTTP response to
    even inspect. It is distinct from a request that completed but
    returned a non-2xx status, which callers see as a normal
    ``(status, body)`` return with ``status >= 300`` — that case has a
    real response to log and possibly act on, so it isn't raised as an
    exception here.

    Attributes:
        reason (str): Human-readable description of the failure, suitable
            for both logging and for a status-tracker's error detail.
    """

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def logged_request(request, description, logger, status_tracker=None, timeout=15, logged_url=None):
    """Sends a urllib Request, logging and status-tracking the outcome.

    Args:
        request (urllib.request.Request): A fully-built request (method,
            URL, headers, and body already set by the caller — this
            function only concerns itself with sending it and recording
            what happened, not with constructing it, so it works equally
            for a GET against SenseCAP today and a future POST against a
            third-party weather aggregator).
        description (str): Short human-readable label for what this
            request is doing, used as a prefix in the log line (e.g.
            ``"view_latest_telemetry_data"``). Keep it short — the URL
            itself is always included in the log line too.
        logger (daemon_logging.DailyRotatingLogger): Logger to write the
            SUCCESS/FAILURE/ERROR line to.
        status_tracker (daemon_status.StatusTracker | None): When given,
            :meth:`~daemon_status.StatusTracker.record_request_result` is
            called with the outcome, so the daemon's status counters and
            last-success/last-failure timestamps stay in sync with every
            request this function sends. Pass ``None`` for a request that
            deliberately shouldn't count toward those totals (uncommon —
            in practice every daemon should track every request it makes).
        timeout (int | float): Socket timeout in seconds for the request.
        logged_url (str | None): The URL to write to the log and status
            file in place of the real one, for a request whose secret
            isn't a plain query parameter :func:`redact_url` can find —
            e.g. AWEKAS's password hash, which is one field of a
            semicolon-separated ``val`` string, or the ntfy topic, which
            is part of the URL *path*. The caller masks it itself.
            ``None`` (the default) logs ``redact_url(request.full_url)``.

    Returns:
        tuple[int, bytes]: ``(status_code, response_body)``. An HTTP
        response with a non-2xx status is returned here, not raised —
        callers decide for themselves whether e.g. a 404 is actionable.
        Both 2xx and non-2xx responses count as "the request completed"
        for logging purposes; only a non-2xx status is logged/tracked as
        a FAILURE (see below).

    Raises:
        RequestFailed: If the request could not be completed at all
            (timeout, DNS failure, connection refused, etc.). The
            attempt is still logged (as FAILURE) and recorded on
            ``status_tracker`` before this is raised, so callers only
            need to catch it for their own control flow, not to ensure
            it gets logged.
    """
    url = request.full_url
    # Everything below logs or status-tracks `logged_url`, never `url` —
    # see redact_url() for why the raw URL must not reach a log file.
    logged_url = redact_url(url) if logged_url is None else logged_url
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = response.status
            body = response.read()
    except urllib.error.HTTPError as exc:
        # The server responded, just with a non-2xx status — this is a
        # completed request, not a RequestFailed.
        status = exc.code
        body = exc.read()
    except urllib.error.URLError as exc:
        reason = f"Could not reach {logged_url}: {exc.reason}"
        logger.failure(f"{description}: {reason}")
        if status_tracker is not None:
            status_tracker.record_request_result(False, error_detail=reason)
        raise RequestFailed(reason) from exc
    except TimeoutError as exc:
        reason = f"Timed out waiting for {logged_url}"
        logger.failure(f"{description}: {reason}")
        if status_tracker is not None:
            status_tracker.record_request_result(False, error_detail=reason)
        raise RequestFailed(reason) from exc

    ok = 200 <= status < 300
    if ok:
        logger.success(f"{description}: {request.get_method()} {logged_url} -> HTTP {status}")
    else:
        logger.failure(f"{description}: {request.get_method()} {logged_url} -> HTTP {status}")
    if status_tracker is not None:
        detail = None if ok else f"HTTP {status} from {logged_url}"
        status_tracker.record_request_result(ok, error_detail=detail)

    return status, body
