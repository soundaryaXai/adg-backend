"""
Tests the retryable/non-retryable classification against real
httpx.Response objects (constructed directly, not mocked) so the header
parsing logic is genuinely exercised — httpx.Response.headers is a real
case-insensitive multidict here, not a stand-in.
"""

import time

import httpx

from app.integrations.github_client import GitHubAPIError, _classify_error


def _response(status_code: int, headers: dict, body: str = "{}") -> httpx.Response:
    return httpx.Response(status_code=status_code, headers=headers, text=body)


def test_primary_rate_limit_is_retryable_with_computed_countdown():
    reset_at = int(time.time()) + 120
    response = _response(
        403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(reset_at)},
        body='{"message":"API rate limit exceeded"}',
    )
    error = _classify_error(response)
    assert error.retryable is True
    assert 100 <= error.retry_after_seconds <= 120


def test_secondary_rate_limit_retry_after_header_is_retryable():
    response = _response(403, {"retry-after": "45"}, body='{"message":"secondary rate limit"}')
    error = _classify_error(response)
    assert error.retryable is True
    assert error.retry_after_seconds == 45


def test_429_without_headers_is_still_retryable():
    response = _response(429, {}, body='{"message":"too many requests"}')
    error = _classify_error(response)
    assert error.retryable is True


def test_plain_403_permission_denied_is_not_retryable():
    """A 403 with no rate-limit signal at all means we genuinely don't
    have access — retrying won't grant permission."""
    response = _response(403, {}, body='{"message":"Resource not accessible"}')
    error = _classify_error(response)
    assert error.retryable is False


def test_404_is_not_retryable():
    response = _response(404, {}, body='{"message":"Not Found"}')
    error = _classify_error(response)
    assert error.retryable is False


def test_transient_5xx_is_retryable():
    response = _response(503, {}, body="Service Unavailable")
    error = _classify_error(response)
    assert error.retryable is True


def test_401_bad_credentials_is_not_retryable():
    response = _response(401, {}, body='{"message":"Bad credentials"}')
    error = _classify_error(response)
    assert error.retryable is False
