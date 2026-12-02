"""Small, fixed-origin Dropbox v2 client. Provider bodies never enter logs or error messages."""

import hashlib
import json
import sys
import time
import unicodedata
import uuid

import requests
from provider_http import ProviderSession


BLOCK = 4 * 1024 * 1024
CHUNK = 2 * BLOCK
MAX_SESSION = 2**41 - BLOCK
API = "https://api.dropboxapi.com/2/"
CONTENT = "https://content.dropboxapi.com/2/"
TOKEN = "https://api.dropboxapi.com/oauth2/token"
SCOPES = "account_info.read files.metadata.read files.content.write"


class DropboxError(ValueError):
    def __init__(self, message, kind="retry", delay=0):
        super().__init__(message)
        self.kind = kind
        self.delay = delay


def hashes(stream, check=None):
    """Return conventional SHA-256, Dropbox block hash and byte count for one open file."""
    ordinary = hashlib.sha256()
    combined = hashlib.sha256()
    size = 0
    while block := stream.read(BLOCK):
        if check:
            check()
        ordinary.update(block)
        combined.update(hashlib.sha256(block).digest())
        size += len(block)
    return ordinary.hexdigest(), combined.hexdigest(), size


def validate_root(value):
    if not isinstance(value, str):
        raise DropboxError("Enter an absolute Dropbox folder path.", "action")
    if value in ("", "/"):
        return ""
    parts = unicodedata.normalize("NFC", value).split("/")
    if (parts[0] or len(value.encode("utf-8")) > 1400 or any(
        not part or part in (".", "..") or part != part.strip() or part.endswith(".")
        or len(part.encode("utf-8")) > 255 or any(ord(c) < 32 or c in '<>:"|?*\\' for c in part)
        for part in parts[1:]
    )):
        raise DropboxError("Choose an existing absolute Dropbox folder with portable path components.", "action")
    return "/".join(parts)


def _json(response):
    try:
        value = response.json()
        return value if isinstance(value, dict) else {}
    except ValueError:
        return {}
    except requests.RequestException:
        raise DropboxError("Dropbox response was interrupted. Progress is retained for retry.") from None


def _token(session, fields):
    try:
        response = session.post(TOKEN, data=fields, timeout=(10, 30), allow_redirects=False, stream=True)
    except requests.RequestException:
        raise DropboxError("Dropbox authorization service is unavailable. Retry later.") from None
    with response:
        if response.status_code in (400, 401, 403):
            if fields["grant_type"] == "refresh_token":
                raise DropboxError("Dropbox rejected the saved grant. Reauthorize the original app and account.", "action")
            raise DropboxError("Dropbox authorization was rejected. Reconnect the intended account.", "action")
        if response.status_code != 200:
            raise DropboxError("Dropbox authorization service is unavailable. Retry later.")
        return _json(response)


def _tags(error):
    if isinstance(error, dict):
        for name, value in error.items():
            if name == ".tag" and isinstance(value, str):
                yield value
            elif isinstance(value, dict):
                yield from _tags(value)


def _failure(response):
    code = response.status_code
    if 300 <= code < 400:
        return DropboxError("Dropbox returned an unexpected redirect. Check the service and retry.")
    tags = set(_tags(_json(response).get("error")))
    if code == 429:
        try:
            delay = max(1, int(response.headers.get("Retry-After", "60")))
        except ValueError:
            delay = 60
        return DropboxError("Dropbox rate limit reached. An automatic retry is scheduled.", "throttle", delay)
    if code >= 500 and code != 507:
        return DropboxError("Dropbox is temporarily unavailable. An automatic retry is scheduled.")
    if code == 507 or "insufficient_space" in tags:
        return DropboxError("Dropbox quota is exhausted. Free remote space and retry.", "action")
    if code == 409 and "not_found" in tags:
        return DropboxError("Dropbox could not find the requested item.", "missing")
    if code == 409 and "incorrect_offset" in tags:
        return DropboxError("Upload progress changed. Restart the private upload session.", "session")
    if tags & {"closed", "not_closed"}:
        return DropboxError("The upload session expired. Restart the private upload session.", "session")
    if "conflict" in tags:
        return DropboxError("Another item occupies the Dropbox destination. Both copies were preserved.", "conflict")
    if code in (401, 403):
        return DropboxError("Dropbox denied access. Check the authorization and permissions.", "action")
    if code in (400, 409):
        return DropboxError("Dropbox rejected the destination or request. Check the folder and permissions.", "action")
    return DropboxError("Dropbox returned an unexpected response. An automatic retry is scheduled.")


class DropboxClient:
    def __init__(self, app_key, refresh_token):
        self.app_key = app_key
        self.refresh_token = refresh_token
        self.session = ProviderSession()
        self.token = None
        self.expires = 0

    def close(self):
        self.session.close()

    @staticmethod
    def exchange_code(app_key, code, verifier, *, redirect_uri=None):
        fields = {"grant_type": "authorization_code", "client_id": app_key,
                  "code": code, "code_verifier": verifier}
        if redirect_uri is not None:
            fields["redirect_uri"] = redirect_uri
        with ProviderSession() as session:
            data = _token(session, fields)
        if not all(isinstance(data.get(k), str) and data[k] for k in ("account_id", "refresh_token")):
            raise DropboxError("Offline authorization is incomplete. Repeat Dropbox connection.", "action")
        granted = data.get("scope", SCOPES)
        if not isinstance(granted, str) or set(granted.split()) != set(SCOPES.split()):
            raise DropboxError("Dropbox returned different permissions. Review the app permissions and reauthorize.", "action")
        return {k: data[k] for k in ("account_id", "refresh_token")}

    def call(self, route, arg=None, *, content=None):
        for attempt in range(2):
            if not self.token or time.monotonic() >= self.expires:
                info = _token(self.session, {"grant_type": "refresh_token", "refresh_token": self.refresh_token,
                                             "client_id": self.app_key})
                token = info.get("access_token")
                lifetime = info.get("expires_in")
                if (not isinstance(token, str) or not token or type(lifetime) not in (int, float)
                        or not 0 < lifetime <= sys.float_info.max):
                    raise DropboxError("Dropbox returned incomplete token information. Reconnect the account.", "action")
                self.token = token
                self.expires = time.monotonic() + max(0, lifetime - 60)
            headers = {"Authorization": "Bearer " + self.token}
            if content is None:
                headers["Content-Type"] = "application/json"
                url, body = API + route, json.dumps(arg).encode()
            else:
                headers.update({"Content-Type": "application/octet-stream", "Dropbox-API-Arg": json.dumps(arg, ensure_ascii=True)})
                url, body = CONTENT + route, content
            try:
                response = self.session.post(url, data=body, headers=headers, timeout=(10, 90),
                                             allow_redirects=False, stream=True)
            except requests.RequestException:
                raise DropboxError("Dropbox transfer was interrupted. Progress is retained for retry.") from None
            with response:
                if response.status_code == 401 and attempt == 0:
                    self.token = None
                    continue
                if response.status_code != 200:
                    raise _failure(response)
                return _json(response)

    def metadata(self, path):
        try:
            meta = self.call("files/get_metadata", {"path": path})
            if meta.get(".tag") not in ("file", "folder") or not meta.get("id"):
                raise DropboxError("Dropbox returned incomplete metadata. Retry verification.")
            return meta
        except DropboxError as exc:
            if exc.kind != "missing":
                raise
            return None

    def folder_id(self, root):
        root = validate_root(root)
        if not root:
            return "namespace-root"
        meta = self.metadata(root)
        if not meta or meta.get(".tag") != "folder" or not meta.get("id"):
            raise DropboxError("The selected Dropbox folder is missing. Select an existing folder.", "action")
        return meta["id"]

    def _account_profile(self):
        profile = self.call("users/get_current_account")
        if not isinstance(profile.get("account_id"), str) or not profile["account_id"]:
            raise DropboxError("Dropbox account identity could not be confirmed.", "action")
        return profile

    def account(self):
        return self._account_profile()["account_id"]

    def check(self, root, write=False):
        root = validate_root(root)
        profile = self._account_profile()
        folder = self.folder_id(root)
        usage = self.call("users/get_space_usage")
        if write:
            name = "/zoom-capture-write-check-" + uuid.uuid4().hex + ".txt"
            dest = (folder if root else "") + name
            data = b"Zoom Capture verified write access. This disposable test file can be removed.\n"
            result = self.call("files/upload", self.commit(dest), content=data)
            returned = self.metadata(result.get("id") or dest)
            digest = hashlib.sha256(hashlib.sha256(data).digest()).hexdigest()
            if not returned or returned.get("content_hash") != digest or returned.get("size") != len(data):
                raise DropboxError("Dropbox write check could not verify the disposable file.", "verification")
        email = profile.get("email") if profile.get("email_verified") is True else None
        return {"account_id": profile["account_id"], "verified_email": email if isinstance(email, str) else None,
                "used": usage.get("used"), "allocated": usage.get("allocation", {}).get("allocated")}

    @staticmethod
    def commit(path):
        return {"path": path, "mode": "add", "autorename": False, "strict_conflict": True}

    def upload(self, stream, size, path, session_id, offset, checkpoint, before_commit):
        if size > MAX_SESSION:
            raise DropboxError("This recording exceeds the Dropbox upload session limit.", "action")
        commit = self.commit(path)
        if size <= CHUNK:
            before_commit()
            return self.call("files/upload", commit, content=stream.read(CHUNK))
        if not session_id:
            started = self.call("files/upload_session/start", {}, content=b"")
            session_id = started.get("session_id")
            if not session_id:
                raise DropboxError("Dropbox did not confirm creation of an upload session.")
            offset = 0
            checkpoint(session_id, offset)
        stream.seek(offset)
        while True:
            chunk = stream.read(CHUNK)
            cursor = {"session_id": session_id, "offset": offset}
            if offset + len(chunk) == size:
                before_commit()
                return self.call("files/upload_session/finish", {"cursor": cursor, "commit": commit}, content=chunk)
            if not chunk or offset + len(chunk) > size:
                raise DropboxError("The local recording changed during upload. Retain both copies for review.", "verification")
            self.call("files/upload_session/append_v2", {"cursor": cursor}, content=chunk)
            offset += len(chunk)
            checkpoint(session_id, offset)
