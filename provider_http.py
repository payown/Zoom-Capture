"""HTTPS sessions for fixed-origin API calls and application-validated media redirects."""

from http.cookiejar import DefaultCookiePolicy

import requests


class ProviderSession(requests.Session):
    def __init__(self):
        super().__init__()
        self.trust_env = False
        self.cookies.set_policy(DefaultCookiePolicy(allowed_domains=()))

    def get_redirect_target(self, response):
        # Requests otherwise prepares Response.next even when allow_redirects is false,
        # parsing Location and draining the body before the application can reject it.
        return None
