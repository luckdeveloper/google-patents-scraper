from gp_errors import (
    GPError,
    FetchError,
    HTTPStatusError,
    NetworkRequestError,
    RetryExhaustedError,
    ParseError,
    PatentNotFound,
    FieldMissingError,
    RenderError,
)


def test_exception_hierarchy():
    assert issubclass(HTTPStatusError, FetchError)
    assert issubclass(NetworkRequestError, FetchError)
    assert issubclass(RetryExhaustedError, FetchError)
    assert issubclass(PatentNotFound, ParseError)
    assert issubclass(FieldMissingError, ParseError)
    assert issubclass(FetchError, GPError)
    assert issubclass(ParseError, GPError)
    assert issubclass(RenderError, GPError)
    assert issubclass(GPError, Exception)


def test_http_error_holds_status_and_url():
    e = HTTPStatusError("too many requests", 429, "http://x")
    assert e.status_code == 429
    assert e.url == "http://x"


def test_field_missing_holds_field_name():
    e = FieldMissingError("abstract")
    assert e.field == "abstract"