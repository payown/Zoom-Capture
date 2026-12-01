"""Authenticated API requests with sanitized errors and provider-aware retry delays."""

import base64
import re
import sys
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import requests
from provider_http import ProviderSession

ZOOM_OAUTH_URL = "https://zoom.us/oauth/token"
ZOOM_API_BASE = "https://api.zoom.us/v2"


class ZoomAuthError(Exception):
    """Authentication did not establish a usable account token."""


class ZoomAPIError(Exception):
    """Safe to show to the administrator; never embeds request URLs or raw upstream messages."""


class ZoomRateLimitError(ZoomAPIError):
    def __init__(self, retry_after):
        self.retry_after = retry_after
        super().__init__(f"Zoom rate limit reached. Retry after {retry_after} seconds.")


def retry_delay(value, default):
    try:
        return max(0, int(value))
    except (TypeError, ValueError, OverflowError):
        try:
            target = parsedate_to_datetime(value)
            return max(0, int((target - datetime.now(timezone.utc)).total_seconds()) + 1)
        except (ValueError, TypeError, OverflowError):
            return default


def object_body(response):
    try:
        data = response.json()
    except (ValueError, TypeError):
        raise ZoomAPIError("Zoom returned invalid JSON. Discovery is incomplete.") from None
    except requests.RequestException:
        raise ZoomAPIError("Zoom response was interrupted. Discovery is incomplete.") from None
    if not isinstance(data, dict):
        raise ZoomAPIError("Zoom returned an unexpected response. Discovery is incomplete.")
    return data


class ZoomTransport:
    MAX_RETRIES = 3
    TOKEN_REFRESH_BUFFER = 100

    def __init__(self, account_id, client_id, client_secret, account_name=""):
        self._account_id = account_id
        self._client_id = client_id
        self._client_secret = client_secret
        self._account_name = account_name
        self._access_token = None
        self._token_expiry = 0
        self._base = ZOOM_API_BASE
        self._session = ProviderSession()

    def authenticate(self):
        if self._access_token and time.monotonic() < self._token_expiry:
            return self._access_token
        encoded = base64.b64encode(f"{self._client_id}:{self._client_secret}".encode()).decode()
        try:
            response = self._session.post(
                ZOOM_OAUTH_URL,
                headers={"Authorization": "Basic " + encoded},
                data={"grant_type": "account_credentials", "account_id": self._account_id},
                timeout=(10, 30),
                stream=True,
                allow_redirects=False,
            )
        except requests.RequestException:
            raise ZoomAuthError("Unable to reach the Zoom token endpoint.") from None
        with response:
            if response.status_code == 429:
                raise ZoomRateLimitError(retry_delay(response.headers.get("Retry-After"), 60))
            if response.status_code != 200:
                raise ZoomAuthError(
                    f"Authentication failed (HTTP {response.status_code}). Check app activation and credentials."
                )
            data = object_body(response)
        token = data.get("access_token")
        try:
            lifetime = int(data.get("expires_in"))
        except (ValueError, TypeError, OverflowError):
            lifetime = 0
        if (not isinstance(token, str) or not token or type(data.get("expires_in")) is bool
                or not 0 < lifetime <= sys.float_info.max):
            raise ZoomAuthError("Zoom did not issue a usable access token.")
        cluster = data.get("api_url")
        base = ZOOM_API_BASE
        if cluster is not None:
            match = isinstance(cluster, str) and re.fullmatch(
                r"https://((?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+zoom\.us)(?::443)?/?",
                cluster, re.ASCII | re.IGNORECASE,
            )
            if not match:
                raise ZoomAuthError(
                    "Zoom returned an unsupported API cluster. Check the tenant region."
                )
            base = f"https://{match.group(1).lower()}/v2"
        self._base = base
        self._access_token = token
        self._token_expiry = time.monotonic() + max(0, lifetime - self.TOKEN_REFRESH_BUFFER)
        return token

    def _request_with_retry(self, method, url, scope=None, **kwargs):
        if not url.startswith(ZOOM_API_BASE + "/"):
            raise ZoomAPIError("Unsupported Zoom API origin.")
        for attempt in range(self.MAX_RETRIES + 1):
            headers = {
                **kwargs.get("headers", {}),
                "Authorization": "Bearer " + self.authenticate(),
            }
            options = {**kwargs, "headers": headers, "timeout": (10, 30), "allow_redirects": False, "stream": True}
            # Authenticate may have selected the tenant's documented Zoom cluster.
            endpoint = self._base + url[len(ZOOM_API_BASE) :]
            try:
                response = self._session.request(method, endpoint, **options)
            except requests.RequestException:
                if attempt == self.MAX_RETRIES:
                    raise ZoomAPIError("Zoom API network request failed after retries.") from None
                time.sleep(2**attempt)
                continue
            code = response.status_code
            if code == 200:
                return response
            try:
                if code == 401:
                    if scope:
                        try:
                            error_code = response.json().get("code")
                        except (ValueError, AttributeError, requests.RequestException):
                            error_code = None
                        if error_code in (4700, 4711):
                            raise ZoomAPIError(
                                f"Missing Zoom grant. Check {scope} and administrator permissions."
                            )
                    self._access_token = None
                    if attempt == self.MAX_RETRIES:
                        raise ZoomAPIError("Zoom rejected the renewed access token (HTTP 401).")
                elif code == 429:
                    delay = retry_delay(response.headers.get("Retry-After"), 2**attempt)
                    if delay > 120 or attempt == self.MAX_RETRIES:
                        raise ZoomRateLimitError(delay)
                    time.sleep(delay)
                elif 500 <= code < 600 and attempt < self.MAX_RETRIES:
                    time.sleep(2**attempt)
                else:
                    permission = (
                        f" Check the app's {scope} grant and administrator permissions."
                        if scope and code in (400, 403)
                        else ""
                    )
                    error = ZoomAPIError(f"Zoom API request failed (HTTP {code}).{permission}")
                    error.status_code = code
                    raise error
            finally:
                response.close()
        raise ZoomAPIError("Zoom API retry budget exhausted.")

    def close(self):
        self._session.close()
