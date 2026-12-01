# Secure remote dashboard access

Use SSH forwarding for initial enrollment and single-administrator operation. Docker Engine 28 or later fixes a historical issue with localhost-published ports on the same layer-2 network. Retain host firewall and Docker forwarding rules that prevent direct access to the container subnet. Restrict access to the host itself. [Docker port publishing](https://docs.docker.com/engine/network/port-publishing/)

On the administrator's computer, replace `ADMIN@HOST` with the authorized SSH login and host. Run `ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:5500:127.0.0.1:5000 ADMIN@HOST`. If `ZOOM_CAPTURE_HOST_PORT` differs, replace the final port 5000. Keep the terminal open and visit the forwarded dashboard. Docker passes the host connection through the configured private bridge gateway. Plain HTTP accepts a loopback Host and a loopback or configured tunnel peer. This path is intended for a trusted local host and its SSH users. [Forwarded dashboard](http://127.0.0.1:5500/)

## An existing host HTTPS proxy

In `deployment.env`, set `ZOOM_CAPTURE_TRUSTED_HOSTS` to the actual dashboard hostname and `ZOOM_CAPTURE_TRUSTED_PROXY` to the one observed upstream peer address. A host proxy forwarding to the loopback-published port normally appears as the Compose bridge gateway. Everyone able to connect from the same trusted host shares this IP trust boundary. Restrict local access. For a container proxy, attach only the proxy and application to a dedicated network, pin the proxy's address, and trust that exact address. Keep the SSH route available for recovery.

Forward the original permitted Host and set the scheme and client-address headers at the proxy. Trust only the final hop. Route HTTP to HTTPS on the public listener. Replace `capture.example.org` with the administrator's actual hostname. A host Caddy configuration is:

```caddyfile
capture.example.org {
    reverse_proxy 127.0.0.1:5000 {
        header_up X-Forwarded-Proto https
        header_up X-Forwarded-For {remote_host}
    }
}
```

For an existing Nginx TLS virtual host, use the following location inside its HTTPS server block. Keep its certificate and renewal configuration:

```nginx
location / {
    proxy_pass http://127.0.0.1:5000;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto https;
    proxy_set_header X-Forwarded-For $remote_addr;
}
```

For Traefik configure a TLS HTTP router matching the exact Host and a load-balancer service with port 5000 and passHostHeader enabled. A containerized proxy must use the private service address. Disable insecure forwarded-header trust on the public entry point. Do not use wildcard proxy addresses. Check effective peer, scheme, Host and secure cookies on the installed topology. Caddy, Nginx and Traefik examples require site verification. [Caddy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy) · [Nginx](https://nginx.org/en/docs/http/ngx_http_proxy_module.html) · [Traefik](https://doc.traefik.io/traefik/routing/overview/) · [Waitress proxy headers](https://docs.pylonsproject.org/projects/waitress/en/stable/reverse-proxy.html)

From `/opt/zoom-capture`, recreate the application with `docker compose --env-file deployment.env up -d --no-build --wait`. Confirm the certificate chain is trusted, sign-in and sign-out work, an authenticated export succeeds, signed-out access is denied, and the HTTPS session cookie has Secure, HttpOnly and SameSite=Strict attributes. Reauthenticate after session expiration using the labeled sign-in link and submit the intended action explicitly. Validate the origin port is unreachable from outside the host. The local regression exercises HTTPS termination, credential submission, session expiry and authorized downloads against the production Waitress settings. Rehearse the actual site's certificate, proxy, forwarding path and firewall separately. [Proxy regression](../../tests/test_dashboard_proxy.py)
