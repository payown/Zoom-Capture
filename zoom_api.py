"""Zoom API integration with OAuth 2.0 Server-to-Server authentication."""

import base64
import logging
import os
import random
import math
import re
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit
import time
from datetime import date
from typing import Optional

import requests

logger = logging.getLogger(__name__)

ZOOM_OAUTH_URL = "https://zoom.us/oauth/token"
ZOOM_API_BASE = "https://api.zoom.us/v2"


class ZoomAuthError(Exception):
    """Raised when OAuth authentication fails."""
    pass


class ZoomAPIError(Exception):
    """Raised when a Zoom API call fails after retries."""
    pass


class ZoomRateLimitError(ZoomAPIError):
    """Raised when rate limit is exhausted after all retries."""
    pass


class ZoomClient:
    """Handles OAuth 2.0 S2S authentication and API calls for a single Zoom account."""

    MAX_RETRIES = 3
    TOKEN_REFRESH_BUFFER = 100  # seconds before expiry to refresh

    def __init__(self, account_id: str, client_id: str, client_secret: str,
                 account_name: str = ""):
        self._account_id = account_id
        self._client_id = client_id
        self._client_secret = client_secret
        self._account_name = account_name
        self._access_token: Optional[str] = None
        self._token_expiry: float = 0
        self._session = requests.Session()

    def _get_basic_auth(self) -> str:
        """Return Base64-encoded 'client_id:client_secret' for Basic auth."""
        credentials = f"{self._client_id}:{self._client_secret}"
        return base64.b64encode(credentials.encode()).decode()

    def authenticate(self) -> str:
        """Obtain or return cached OAuth access token.

        Uses Server-to-Server OAuth with account_credentials grant type.
        Caches token until (expiry - TOKEN_REFRESH_BUFFER).
        Raises ZoomAuthError on failure.
        """
        if self._access_token and time.time() < self._token_expiry:
            return self._access_token

        logger.info("Authenticating account: %s", self._account_name)
        try:
            response = self._session.post(
                ZOOM_OAUTH_URL,
                headers={
                    "Authorization": f"Basic {self._get_basic_auth()}",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
                data={
                    "grant_type": "account_credentials",
                    "account_id": self._account_id,
                },
                timeout=30,
            )
        except requests.RequestException as e:
            raise ZoomAuthError(
                f"Network error authenticating account '{self._account_name}': {e}"
            ) from e

        if response.status_code != 200:
            raise ZoomAuthError(
                f"Authentication failed for account '{self._account_name}': "
                f"HTTP {response.status_code} - {response.text}"
            )

        data = response.json()
        self._access_token = data["access_token"]
        expires_in = data.get("expires_in", 3600)
        self._token_expiry = time.time() + expires_in - self.TOKEN_REFRESH_BUFFER
        logger.debug("Token obtained for %s, expires in %ds",
                      self._account_name, expires_in)
        return self._access_token

    def _request_with_retry(self, method: str, url: str,
                            **kwargs) -> requests.Response:
        """Make an HTTP request with automatic retry on transient errors.

        Handles:
        - 401: Force re-authentication and retry
        - 429: Exponential backoff with jitter
        - 5xx / connection errors: Retry with backoff
        """
        last_exception = None
        for attempt in range(self.MAX_RETRIES + 1):
            try:
                token = self.authenticate()
                headers = kwargs.pop("headers", {})
                headers["Authorization"] = f"Bearer {token}"
                kwargs["headers"] = headers
                kwargs.setdefault("timeout", 30)

                response = self._session.request(method, url, **kwargs)

                if response.status_code == 401:
                    logger.warning("Got 401 for %s, forcing re-auth", url)
                    self._access_token = None
                    continue

                if response.status_code == 429:
                    retry_after = int(
                        response.headers.get("Retry-After", 2 ** attempt)
                    )
                    jitter = random.uniform(0, 1)
                    sleep_time = min(retry_after + jitter, 60)
                    logger.warning("Rate limited on %s. Sleeping %.1fs "
                                   "(attempt %d/%d)",
                                   url, sleep_time, attempt + 1,
                                   self.MAX_RETRIES + 1)
                    time.sleep(sleep_time)
                    continue

                if response.status_code >= 500:
                    logger.warning("Server error %d on %s (attempt %d/%d)",
                                   response.status_code, url, attempt + 1,
                                   self.MAX_RETRIES + 1)
                    time.sleep(2 ** attempt)
                    continue

                response.raise_for_status()
                return response

            except (requests.ConnectionError, requests.Timeout) as e:
                last_exception = e
                logger.warning("Connection error on %s (attempt %d/%d): %s",
                               url, attempt + 1, self.MAX_RETRIES + 1, e)
                time.sleep(2 ** attempt)
            except ZoomAuthError:
                raise
            except requests.HTTPError as e:
                raise ZoomAPIError(
                    f"HTTP error on {url}: {e}"
                ) from e

        if last_exception:
            raise ZoomAPIError(
                f"Failed after {self.MAX_RETRIES + 1} attempts on {url}: "
                f"{last_exception}"
            )
        raise ZoomAPIError(
            f"Failed after {self.MAX_RETRIES + 1} attempts on {url}"
        )

    def list_recordings(self, from_date: date,
                        to_date: date) -> list[dict]:
        """List all recordings between from_date and to_date.

        Handles pagination via next_page_token.
        Returns list of meeting dicts with recording_files arrays.
        """
        all_meetings = []
        next_page_token = ""

        while True:
            params = {
                "from": from_date.strftime("%Y-%m-%d"),
                "to": to_date.strftime("%Y-%m-%d"),
                "page_size": 300,
            }
            if next_page_token:
                params["next_page_token"] = next_page_token

            response = self._request_with_retry(
                "GET",
                f"{ZOOM_API_BASE}/users/me/recordings",
                params=params,
            )
            data = response.json()
            meetings = data.get("meetings", [])
            all_meetings.extend(meetings)

            next_page_token = data.get("next_page_token", "")
            if not next_page_token:
                break

        logger.info("Found %d meetings for %s between %s and %s",
                     len(all_meetings), self._account_name, from_date, to_date)
        return all_meetings

    def get_audio_recordings(self, from_date: date,
                             to_date: date) -> list[dict]:
        """Get only M4A audio recordings, flattened across all meetings.

        Returns list of dicts with: recording_id, meeting_id, meeting_topic,
        recording_start, download_url, file_size, file_type.
        """
        meetings = self.list_recordings(from_date, to_date)
        audio_files = []

        for meeting in meetings:
            topic = meeting.get("topic", "Untitled Meeting")
            meeting_id = meeting.get("uuid", meeting.get("id", ""))
            recording_start = meeting.get("start_time", "")

            for rec_file in meeting.get("recording_files", []):
                if rec_file.get("file_type", "").upper() == "M4A":
                    audio_files.append({
                        "recording_id": rec_file.get("id", ""),
                        "meeting_id": meeting_id,
                        "meeting_topic": topic,
                        "recording_start": recording_start,
                        "download_url": rec_file.get("download_url", ""),
                        "file_size": rec_file.get("file_size", 0),
                        "file_type": "M4A",
                    })

        logger.info("Found %d M4A files for %s", len(audio_files),
                     self._account_name)
        return audio_files

    @staticmethod
    def _media_host(url, *, redirect=False):
        try:
            parts = urlsplit(url)
            host = (parts.hostname or "").lower()
            valid = (parts.scheme == "https" and parts.port in (None, 443)
                     and not parts.username and not parts.password and not parts.fragment
                     and not any(ord(c) < 33 or c == chr(92) for c in url))
        except ValueError:
            valid = False
            host = ""
        first_party = host == "zoom.us" or host.endswith(".zoom.us")
        cdns = {h.strip().lower() for h in os.environ.get("ZOOM_CAPTURE_MEDIA_CDN_HOSTS", "").split(",") if h.strip()}
        if not valid or not (first_party or redirect and host in cdns):
            raise ZoomAPIError("Recording origin is not approved; check the media redirect allowlist")
        return host

    def download_recording(self, download_url: str, dest_path: str,
                           expected_size: Optional[int] = None) -> str:
        """Write an exclusive private stage. ArchiveStore alone validates and publishes it."""
        stage = Path(dest_path)
        if not re.fullmatch(r"\.zc-[0-9a-f]{20}-[0-9a-f]{32}\.part", stage.name):
            raise ValueError("A private archive stage is required")
        initial = self._media_host(download_url)
        current = download_url
        refresh = True
        redirects = 0
        send_bearer = True
        while redirects <= 5:
            headers = {"Accept-Encoding": "identity"}
            if send_bearer:
                headers["Authorization"] = f"Bearer {self.authenticate()}"
            try:
                # Explicit auth suppresses ambient .netrc credentials on signed CDN requests.
                with self._session.get(current, headers=headers, auth=lambda req: req,
                                       stream=True, timeout=(30, 300), allow_redirects=False) as response:
                    status = response.status_code
                    if status in (301, 302, 303, 307, 308):
                        location = response.headers.get("Location")
                        if not location:
                            raise ZoomAPIError("Recording redirect has no destination")
                        current = urljoin(current, location)
                        host = self._media_host(current, redirect=True)
                        send_bearer = send_bearer and host == initial
                        redirects += 1
                        continue
                    if status == 401 and refresh and send_bearer:
                        self._access_token = None
                        refresh = False
                        continue
                    if status == 429:
                        retry_after = response.headers.get("Retry-After", "")
                        try:
                            wait = max(1, int(retry_after))
                        except (TypeError, ValueError):
                            try:
                                wait = max(1, math.ceil(parsedate_to_datetime(retry_after).timestamp() - time.time()))
                            except (TypeError, ValueError, OverflowError):
                                wait = 60
                        error = ZoomRateLimitError(wait)
                        error.retry_after = wait
                        raise error
                    if status != 200:
                        error = ZoomAPIError(f"Recording transfer returned HTTP {status}")
                        error.status_code = status
                        raise error
                    # The file object owns the descriptor from creation until context exit.
                    with open(stage, "xb", opener=lambda path, flags: os.open(path, flags, 0o600)) as output:
                        for chunk in response.iter_content(chunk_size=64 * 1024):
                            if chunk:
                                output.write(chunk)
                    return str(stage)
            except requests.RequestException:
                raise ZoomAPIError("Recording transfer interrupted; refresh the file locator and retry") from None
        raise ZoomAPIError("Recording transfer exceeded the redirect limit")

    def get_meeting_participants(self, meeting_id: str) -> list[dict]:
        """Get participants for a past meeting.

        Requires scope: meeting:read:list_past_participants:admin
        Handles pagination via next_page_token.
        Returns list of participant dicts.
        """
        all_participants = []
        next_page_token = ""

        while True:
            params = {"page_size": 300}
            if next_page_token:
                params["next_page_token"] = next_page_token

            try:
                response = self._request_with_retry(
                    "GET",
                    f"{ZOOM_API_BASE}/past_meetings/{meeting_id}/participants",
                    params=params,
                )
            except ZoomAPIError as e:
                # 400/404 means meeting not found or scope missing — don't crash
                logger.warning("Could not fetch participants for %s: %s",
                               meeting_id, e)
                return all_participants

            data = response.json()
            participants = data.get("participants", [])
            all_participants.extend(participants)

            next_page_token = data.get("next_page_token", "")
            if not next_page_token:
                break

            # Small delay to respect rate limits
            time.sleep(0.2)

        logger.info("Found %d participants for meeting %s",
                     len(all_participants), meeting_id[:20])
        return all_participants

    def test_connection(self) -> dict:
        """Test credentials by authenticating and calling GET /users/me.

        Returns user info dict on success.
        Raises ZoomAuthError or ZoomAPIError on failure.
        """
        self.authenticate()
        response = self._request_with_retry(
            "GET", f"{ZOOM_API_BASE}/users/me"
        )
        return response.json()

    def close(self):
        """Close the requests session."""
        self._session.close()
