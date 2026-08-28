import time
from unittest import mock

import pytest
import requests

from gp_fetcher import GpFetcher
from gp_errors import HTTPStatusError, RetryExhaustedError


def make_resp(status=200, text="<html>ok</html>"):
    r = requests.Response()
    r.status_code = status
    r._content = text.encode("utf-8")
    r.url = "http://patents.google.com/patent/X/en"
    return r


def test_url_built_from_id():
    f = GpFetcher()
    assert f.build_url("US10656857B2") == \
        "https://patents.google.com/patent/US10656857B2/en"


def test_retries_on_429_then_succeeds():
    f = GpFetcher(retries=3, delay=0.0)
    responses = [make_resp(429), make_resp(429), make_resp(200, "<html>yes</html>")]
    calls = []

    def fake_get(url, timeout):
        calls.append(url)
        return responses.pop(0)

    with mock.patch.object(f.session, "get", side_effect=fake_get):
        html = f.fetch("US10656857B2")

    assert html == "<html>yes</html>"
    assert len(calls) == 3


def test_raises_after_retries_exhausted_on_connection_error():
    f = GpFetcher(retries=2, delay=0.0)
    with mock.patch.object(
        f.session, "get", side_effect=requests.ConnectionError("boom")
    ):
        with pytest.raises(RetryExhaustedError):
            f.fetch("US10656857B2")


def test_non_retryable_404_raises_http_status():
    f = GpFetcher(retries=3, delay=0.0)
    with mock.patch.object(f.session, "get", return_value=make_resp(404, "")):
        with pytest.raises(HTTPStatusError) as exc_info:
            f.fetch("US1111111A")
    assert exc_info.value.status_code == 404


def test_fetches_utf8_text_not_mojibake():
    """Regression: page served as text/html without charset must decode as UTF-8,
    not requests' default ISO-8859-1 (which mangles U+201C curly quotes into 'â')."""
    f = GpFetcher(delay=0.0)
    # UTF-8 bytes of: to move “x” from (real U+201C curly quotes)
    body = 'to move “x” from'.encode("utf-8")
    r = requests.Response()
    r.status_code = 200
    r._content = body
    r.url = "http://patents.google.com/patent/X/en"
    # Simulate Google's header: text/html with NO charset.
    r.headers["Content-Type"] = "text/html"

    with mock.patch.object(f.session, "get", return_value=r):
        html = f.fetch("US10656857B2")

    assert "“" in html            # U+201C must survive intact
    assert "â" not in html        # no mojibake


def test_rate_limit_enforces_minimum_delay():
    f = GpFetcher(delay=0.15)
    start = time.monotonic()
    f._sleep_before_request()
    assert time.monotonic() - start >= 0.10  # tolerance: allow scheduling/granularity slack