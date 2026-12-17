"""Exercise the production WSGI settings behind a disposable loopback HTTPS proxy."""

import http.client
import ipaddress
import os
import secrets
import ssl
import tempfile
import threading
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import requests
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from waitress import create_server, wasyncore

from app import create_app
from dropbox_api import DropboxClient, DropboxError
from runtime_secrets import bootstrap_token
from service import dashboard_server_options
from zoom_api import ZoomAuthError, ZoomClient


def ephemeral_tls(root):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.oid.NameOID.COMMON_NAME, "fixture")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(now + timedelta(hours=1)).add_extension(x509.SubjectAlternativeName([
                x509.IPAddress(ipaddress.ip_address("127.0.0.1"))
            ]), critical=False).sign(key, hashes.SHA256()))
    cert_file, key_file = root / "fixture-cert.pem", root / "fixture-key.pem"
    cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_file.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                          serialization.NoEncryption()))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert_file, key_file)
    return context, cert_file


@contextmanager
def https_proxy(app, root):
    channels = {}
    upstream = create_server(app, map=channels, **dashboard_server_options())
    stopping = threading.Event()

    def serve_upstream():
        while not stopping.is_set():
            wasyncore.loop(timeout=0.05, count=1, map=channels)

    class Proxy(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def forward(self):
            conn = http.client.HTTPConnection("127.0.0.1", upstream.effective_port, timeout=10)
            try:
                size = int(self.headers.get("Content-Length", "0"))
                headers = {k: self.headers[k] for k in ("Content-Type", "Cookie", "X-CSRF-Token") if k in self.headers}
                headers.update({"Host": "capture.example.test", "X-Forwarded-Proto": "https",
                                "X-Forwarded-For": "192.0.2.21", "Connection": "close"})
                conn.request(self.command, self.path, self.rfile.read(size) if size else None, headers)
                reply = conn.getresponse()
                self.send_response(reply.status)
                for key, value in reply.getheaders():
                    if key.lower() not in ("server", "date", "connection", "transfer-encoding"):
                        self.send_header(key, value)
                self.end_headers()
                self.wfile.write(reply.read())
            finally:
                conn.close()

        do_GET = do_POST = forward

    context, cert = ephemeral_tls(root)
    with ThreadingHTTPServer(("127.0.0.1", 0), Proxy) as proxy:
        proxy.socket = context.wrap_socket(proxy.socket, server_side=True)
        backend = threading.Thread(target=serve_upstream, daemon=True)
        front = threading.Thread(target=proxy.serve_forever, daemon=True)
        backend.start()
        front.start()
        try:
            yield "https://127.0.0.1:" + str(proxy.server_port), str(cert)
        finally:
            proxy.shutdown()
            front.join(5)
            stopping.set()
            backend.join(5)
            upstream.close()
            upstream.task_dispatcher.shutdown()
            wasyncore.close_all(channels)


class DashboardProxyTests(unittest.TestCase):
    def test_provider_clients_reject_untrusted_tls_before_sending_a_grant(self):
        received = []
        negotiated = []

        class TokenEndpoint(BaseHTTPRequestHandler):
            def do_POST(self):
                received.append(self.path)
                negotiated.append((self.connection.version(), self.connection.cipher()[0]))
                self.send_response(403)
                self.send_header("Set-Cookie", "fixture=synthetic; Secure; Path=/")
                self.end_headers()

            def log_message(self, *_):
                pass

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        context, cert = ephemeral_tls(root)
        server = self.enterContext(ThreadingHTTPServer(("127.0.0.1", 0), TokenEndpoint))
        server.socket = context.wrap_socket(server.socket, server_side=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.shutdown)
        endpoint = "https://127.0.0.1:" + str(server.server_port)
        self.enterContext(patch("zoom_transport.ZOOM_OAUTH_URL", endpoint + "/zoom"))
        self.enterContext(patch("dropbox_api.TOKEN", endpoint + "/dropbox"))
        # Ambient CA overrides must not redirect trust for either provider.
        self.enterContext(patch.dict(os.environ, {"REQUESTS_CA_BUNDLE": str(cert)}))
        zoom = ZoomClient("fixture", "fixture", "fixture")
        dropbox = DropboxClient("fixture", "fixture")
        self.addCleanup(zoom.close)
        self.addCleanup(dropbox.close)
        for path, session, invoke, error in (
            ("/zoom", zoom._session, zoom.authenticate, ZoomAuthError),
            ("/dropbox", dropbox.session, dropbox.account, DropboxError),
        ):
            with self.subTest(path=path):
                received.clear()
                negotiated.clear()
                with self.assertRaises(error):
                    invoke()
                self.assertEqual(received, [])
                # Prove the same fixture is reachable when explicitly trusted.
                session.verify = str(cert)
                with self.assertRaises(error):
                    invoke()
                self.assertEqual(received, [path])
                self.assertFalse(list(session.cookies))
                protocol, suite = negotiated[0]
                self.assertIn(protocol, ("TLSv1.2", "TLSv1.3"))
                self.assertNotIn("SIV", suite)
                # Retain only the protocol and cipher in native qualification logs.
                print(f"Synthetic {path[1:]} token request negotiated {protocol} {suite}")

    def test_remote_https_owner_and_download(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {
            "ZOOM_CAPTURE_PORT": "0", "ZOOM_CAPTURE_TRUSTED_PROXY": "127.0.0.1",
            "ZOOM_CAPTURE_TRUSTED_HOSTS": "capture.example.test",
        }):
            root = Path(folder)
            app = create_app(root / "config.json", root / "zoom_capture.db", testing=True)
            cfg = app.extensions["config_manager"]
            cfg.update_settings({"log_path": str(root)})
            log_file = root / "zoom_archival_20240101.log"
            log_file.write_text("Synthetic system status", encoding="utf-8")
            with https_proxy(app, root) as (origin, certificate), requests.Session() as client:
                client.trust_env = False
                client.verify = certificate

                def get(path, **kwargs):
                    return client.get(origin + path, timeout=10, **kwargs)

                def post(path, **data):
                    return client.post(origin + path, json=data, timeout=10)

                csrf = get("/api/csrf")
                for attr in ("Secure", "HttpOnly", "SameSite=Strict"):
                    self.assertIn(attr, csrf.headers["Set-Cookie"])
                self.assertEqual(get("/dropbox", allow_redirects=False).headers["Location"], "/setup")
                self.assertIn("max-age=", csrf.headers["Strict-Transport-Security"])
                self.assertEqual(post("/api/setup").status_code, 403)
                client.headers["X-CSRF-Token"] = csrf.json()["token"]
                password = secrets.token_urlsafe(32)
                self.assertTrue(post("/api/setup", setup_code=bootstrap_token(root), password=password).ok)
                client.headers["X-CSRF-Token"] = get("/api/csrf").json()["token"]
                grant = secrets.token_urlsafe(32)
                resp = post("/api/accounts", custom_name="Fixture", account_id="f", client_id="f",
                            client_secret=grant, host_mode="selected", host_ids=["fixture"])
                self.assertEqual(resp.status_code, 201)
                self.assertNotIn(grant, resp.text)
                downloaded = get("/api/logs/20240101/download")
                self.assertEqual(downloaded.text, "Synthetic system status")
                self.assertIn("attachment", downloaded.headers["Content-Disposition"])
                app.permanent_session_lifetime = timedelta(seconds=-1)
                self.assertEqual(get("/api/logs/20240101/download").status_code, 401)
                self.assertEqual(get("/dropbox", allow_redirects=False).headers["Location"], "/login")

    def test_exact_hosts_proxy_and_tunnel_peer(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {
            "ZOOM_CAPTURE_TUNNEL_PEER": "172.30.248.1", "ZOOM_CAPTURE_TRUSTED_HOSTS": "capture.example.test",
        }):
            root = Path(folder)
            app = create_app(root / "config.json", root / "zoom_capture.db", testing=True)
            client = app.test_client()
            self.assertEqual(client.get("/setup", environ_overrides={"REMOTE_ADDR": "172.30.248.1"}).status_code, 200)
            self.assertEqual(client.get("/setup", environ_overrides={"REMOTE_ADDR": "172.30.248.2"}).status_code, 403)
            self.assertEqual(client.get("/setup", base_url="https://other.example.test").status_code, 400)
            with patch.dict(os.environ, {"ZOOM_CAPTURE_TRUSTED_PROXY": "*"}):
                with self.assertRaisesRegex(ValueError, "literal IP"):
                    dashboard_server_options()
