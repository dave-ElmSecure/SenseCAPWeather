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
import urllib.request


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


def logged_request(request, description, logger, status_tracker=None, timeout=15):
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
        reason = f"Could not reach {url}: {exc.reason}"
        logger.failure(f"{description}: {reason}")
        if status_tracker is not None:
            status_tracker.record_request_result(False, error_detail=reason)
        raise RequestFailed(reason) from exc
    except TimeoutError as exc:
        reason = f"Timed out waiting for {url}"
        logger.failure(f"{description}: {reason}")
        if status_tracker is not None:
            status_tracker.record_request_result(False, error_detail=reason)
        raise RequestFailed(reason) from exc

    ok = 200 <= status < 300
    if ok:
        logger.success(f"{description}: {request.get_method()} {url} -> HTTP {status}")
    else:
        logger.failure(f"{description}: {request.get_method()} {url} -> HTTP {status}")
    if status_tracker is not None:
        detail = None if ok else f"HTTP {status} from {url}"
        status_tracker.record_request_result(ok, error_detail=detail)

    return status, body
