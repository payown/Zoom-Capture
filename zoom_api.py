"""Zoom Server-to-Server discovery, media and optional attendance."""

import math
import os
import re
import time
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Optional
from urllib.parse import quote, urljoin, urlsplit

import requests

from zoom_transport import (
    ZoomTransport,
    ZoomAPIError,
    ZoomAuthError,
    ZoomRateLimitError,
    ZOOM_API_BASE,
    object_body,
)

ROSTER_SCOPE = "user:read:list_users:admin"
LIST_SCOPE = "cloud_recording:read:list_user_recordings:admin"
FILE_SCOPE = "cloud_recording:read:list_recording_files:admin"
ATTENDANCE_SCOPE = "meeting:read:list_past_participants:admin"


def identifier(value):
    if not isinstance(value, str) or not value.strip() or value.strip() in (".", ".."):
        raise ZoomAPIError("Zoom returned an invalid identifier. Discovery is incomplete.")
    return value.strip()


def occurrence(value, *, attendance=False):
    value = identifier(value)
    encoded = quote(value, safe="")
    double_encode = "/" in value if attendance else value.startswith("/") or "//" in value
    return quote(encoded, safe="") if double_encode else encoded


class ZoomClient(ZoomTransport):
    def _items(self, resource, key, scope, **filters):
        cursor = ""
        seen = set()
        listed_ids = set()
        total = None
        pages = None
        count = 0
        page_number = 1
        while True:
            params = {**filters, "page_size": 300}
            if cursor:
                params["next_page_token"] = cursor
            elif page_number > 1:
                params["page_number"] = page_number
            response = self._request_with_retry(
                "GET", ZOOM_API_BASE + resource, params=params, scope=scope
            )
            try:
                body = object_body(response)
            finally:
                response.close()
            items = body.get(key)
            if not isinstance(items, list):
                raise ZoomAPIError("Zoom omitted the expected list. Discovery is incomplete.")
            if "total_records" in body:
                reported = body["total_records"]
                if (
                    type(reported) is not int
                    or reported < 0
                    or total is not None
                    and reported != total
                ):
                    raise ZoomAPIError(
                        "Zoom returned an inconsistent pagination total. Retry discovery."
                    )
                total = reported
            for item in items:
                if key in ("users", "meetings") and isinstance(item, dict):
                    identity = item.get("id" if key == "users" else "uuid")
                    if isinstance(identity, str):
                        if identity in listed_ids:
                            raise ZoomAPIError(
                                "Zoom repeated an item during pagination. Retry discovery."
                            )
                        listed_ids.add(identity)
                count += 1
                yield item
            cursor = body.get("next_page_token", "")
            if "page_count" in body:
                reported_pages = body["page_count"]
                if type(reported_pages) is not int or reported_pages < 0 or (
                    pages is not None and pages != reported_pages
                ):
                    raise ZoomAPIError("Zoom returned an inconsistent page count. Retry discovery.")
                pages = reported_pages
            current = body.get("page_number", page_number)
            if pages == 0 and count == 0 and not cursor and type(current) is int and current == 0:
                current = 1
            if type(current) is not int or current != page_number or (
                pages == 0 and count > 0 or pages is not None and 0 < pages < current
            ):
                raise ZoomAPIError("Zoom returned inconsistent pagination metadata. Retry discovery.")
            if cursor == "":
                if key == "users" and pages is not None and page_number < pages:
                    if not items:
                        raise ZoomAPIError("Zoom returned an empty nonterminal user page.")
                    page_number += 1
                    continue
                if pages is not None and page_number < pages:
                    raise ZoomAPIError("Zoom omitted a continuation for an incomplete page.")
                if total is not None and count != total:
                    raise ZoomAPIError(
                        "Zoom pagination ended before the reported total. Discovery is incomplete."
                    )
                return
            if not isinstance(cursor, str) or cursor in seen:
                raise ZoomAPIError(
                    "Zoom returned an invalid continuation token. Discovery is incomplete."
                )
            if pages is not None and page_number >= pages:
                raise ZoomAPIError("Zoom returned a continuation beyond the reported last page.")
            seen.add(cursor)
            page_number += 1

    def iter_hosts(self, mode, hosts):
        if mode == "selected":
            if not hosts:
                raise ZoomAPIError("Select at least one recording host.")
            values = hosts
        elif mode == "all_active":
            values = (
                row.get("id") if isinstance(row, dict) else None
                for row in self._items("/users", "users", ROSTER_SCOPE, status="active")
            )
        else:
            raise ZoomAPIError("Configure host coverage for this account before running discovery.")
        seen = set()
        for value in values:
            host = identifier(value)
            if host.lower() == "me":
                raise ZoomAPIError("Enter an explicit Zoom host ID or email.")
            if host not in seen:
                seen.add(host)
                yield host

    def iter_recordings(self, host, first, last):
        if last < first or (last - first).days >= 31:
            raise ValueError("Zoom recording requests must cover no more than one month.")
        return self._items(
            "/users/" + quote(identifier(host), safe="") + "/recordings",
            "meetings",
            LIST_SCOPE,
            **{"from": first.isoformat(), "to": last.isoformat()},
        )

    def list_recordings(self, from_date: date, to_date: date, host_id: str):
        return list(self.iter_recordings(host_id, from_date, to_date))

    def meeting_recordings(self, meeting_id):
        response = self._request_with_retry(
            "GET",
            ZOOM_API_BASE + "/meetings/" + occurrence(meeting_id) + "/recordings",
            scope=FILE_SCOPE,
        )
        try:
            data = object_body(response)
        finally:
            response.close()
        if data.get("uuid") != meeting_id or not isinstance(data.get("recording_files"), list):
            raise ZoomAPIError(
                "Zoom did not return the requested meeting instance and recording files."
            )
        return data

    def get_meeting_participants(self, meeting_id):
        participants = list(
            self._items(
                "/past_meetings/" + occurrence(meeting_id, attendance=True) + "/participants",
                "participants",
                ATTENDANCE_SCOPE,
            )
        )
        if not all(isinstance(item, dict) for item in participants):
            raise ZoomAPIError("Zoom returned incomplete participant information.")
        return participants

    def test_connection(self, host_mode=None, host_ids=None):
        self.authenticate()
        result = {"authenticated": True, "discovery": "complete", "hosts_checked": 0, "errors": []}
        if not host_mode:
            result.update(
                discovery="unconfigured", errors=["Choose host coverage for this account."]
            )
            return result
        day = datetime.now(timezone.utc).date()
        try:
            for host in self.iter_hosts(host_mode, host_ids or []):
                try:
                    for _ in self.iter_recordings(host, day, day):
                        pass
                    result["hosts_checked"] += 1
                except ZoomRateLimitError:
                    raise
                except (ZoomAPIError, ZoomAuthError) as exc:
                    result["errors"].append(f"{host}: {exc}")
        except (ZoomAPIError, ZoomAuthError) as exc:
            result["errors"].append(str(exc))
        if result["errors"]:
            result["discovery"] = "incomplete"
        return result

    @staticmethod
    def _media_host(url, *, redirect=False):
        try:
            parts = urlsplit(url)
            host = (parts.hostname or "").lower()
            valid = (
                parts.scheme == "https"
                and parts.port in (None, 443)
                and parts.username is None
                and parts.password is None
                and not parts.fragment
                and not any(ord(c) < 33 or c == chr(92) for c in url)
            )
        except ValueError:
            valid = False
            host = ""
        first_party = host == "zoom.us" or host.endswith(".zoom.us")
        cdns = {
            h.strip().lower()
            for h in os.environ.get("ZOOM_CAPTURE_MEDIA_CDN_HOSTS", "").split(",")
            if h.strip()
        }
        if not valid or not (first_party or redirect and host in cdns):
            raise ZoomAPIError(
                "Recording origin is not approved; check the media redirect allowlist"
            )
        return host

    def download_recording(
        self, download_url: str, dest_path: str, expected_size: Optional[int] = None
    ) -> str:
        """Write an exclusive private stage. ArchiveStore alone validates and publishes it."""
        stage = Path(dest_path)
        if not re.fullmatch(r"\.zc-[0-9a-f]{20}-[0-9a-f]{32}\.part", stage.name):
            raise ValueError("A private archive stage is required")
        from file_manager import require_download_space
        require_download_space(stage.parent, expected_size)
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
                with self._session.get(
                    current,
                    headers=headers,
                    stream=True,
                    timeout=(30, 300),
                    allow_redirects=False,
                ) as response:
                    status = response.status_code
                    if status in (301, 302, 303, 307, 308):
                        location = response.headers.get("Location")
                        if not location:
                            raise ZoomAPIError("Recording redirect has no destination")
                        try:
                            current = urljoin(current, location)
                        except (TypeError, ValueError, UnicodeError):
                            raise ZoomAPIError("Recording redirect has an invalid destination.") from None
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
                                wait = max(
                                    1,
                                    math.ceil(
                                        parsedate_to_datetime(retry_after).timestamp() - time.time()
                                    ),
                                )
                            except (TypeError, ValueError, OverflowError):
                                wait = 60
                        error = ZoomRateLimitError(wait)
                        error.retry_after = wait
                        raise error
                    if status != 200:
                        error = ZoomAPIError(f"Recording transfer returned HTTP {status}")
                        error.status_code = status
                        raise error
                    if response.headers.get("Content-Range"):
                        raise ZoomAPIError("Recording transfer returned partial content.")
                    declared = None
                    length = response.headers.get("Content-Length")
                    if length is not None and response.headers.get("Content-Encoding", "identity").lower() == "identity":
                        if not isinstance(length, str) or not re.fullmatch(r"[0-9]{1,20}", length):
                            raise ZoomAPIError("Recording response contained an invalid byte count.")
                        declared = int(length)
                        if expected_size is not None and declared != expected_size:
                            raise ZoomAPIError("Recording response length conflicts with the Zoom file size.")
                    ceiling = expected_size if expected_size is not None else declared
                    require_download_space(stage.parent, ceiling)
                    received = 0
                    space_check_at = 8 * 1024**2
                    # The file object owns the descriptor from creation until context exit.
                    with open(
                        stage, "xb", opener=lambda path, flags: os.open(path, flags, 0o600)
                    ) as output:
                        for chunk in response.iter_content(chunk_size=64 * 1024):
                            if chunk:
                                received += len(chunk)
                                if ceiling is not None and received > ceiling:
                                    raise ZoomAPIError("Recording response exceeds its expected byte count.")
                                if received >= space_check_at:
                                    require_download_space(stage.parent)
                                    space_check_at = received + 8 * 1024**2
                                output.write(chunk)
                        if ceiling is not None and received != ceiling:
                            raise ZoomAPIError("Recording response ended before its expected byte count.")
                    return str(stage)
            except requests.RequestException:
                raise ZoomAPIError(
                    "Recording transfer interrupted; refresh the file locator and retry"
                ) from None
        raise ZoomAPIError("Recording transfer exceeded the redirect limit")
