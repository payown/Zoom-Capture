#!/bin/bash
# Disposable native Linux runner only. Verify the one published Compose port.
set -euo pipefail
port=${ZOOM_CAPTURE_HOST_PORT:?}
tmp=$(mktemp -d "$HOME/zc-ssh-XXXXXXXX")
ns="zc-ingress-$$"
iface="zch$$"
peer="zcp$$"
cleanup() {
    if [[ -S "$tmp/control" ]]; then
        ssh -F /dev/null -S "$tmp/control" -O exit localhost >/dev/null 2>&1 || true
    fi
    if [[ -f "$tmp/sshd.pid" ]]; then sudo kill "$(cat "$tmp/sshd.pid")" || true; fi
    sudo ip netns del "$ns" || true
    sudo ip link del "$iface" 2>/dev/null || true
    rm -f -- "$tmp"/{sshd.pid,sshd.conf,host,host.pub,client,client.pub,known_hosts,control}
    rmdir "$tmp"
}
trap cleanup EXIT
sudo ip netns add "$ns"
sudo ip link add "$iface" type veth peer name "$peer"
sudo ip link set "$peer" netns "$ns"
sudo ip addr add 192.0.2.1/30 dev "$iface"
sudo ip -6 addr add 2001:db8:9::1/64 dev "$iface" nodad
sudo ip link set "$iface" up
sudo ip -n "$ns" addr add 192.0.2.2/30 dev "$peer"
sudo ip -n "$ns" -6 addr add 2001:db8:9::2/64 dev "$peer" nodad
sudo ip -n "$ns" link set "$peer" up
sudo ip -n "$ns" link set lo up
for address in 192.0.2.1 2001:db8:9::1; do
    sudo ip netns exec "$ns" ping -c 1 -W 3 "$address" >/dev/null
    if sudo ip netns exec "$ns" nc -z -w 3 "$address" "$port"; then
        echo 'Published dashboard answered on a non-loopback interface' >&2
        exit 1
    fi
done
echo 'An isolated network peer reached both host interfaces. Neither accepted the dashboard port.'

# Use a one-run host key, client key, private known_hosts and loopback-only sshd.
ports=$(python3 -c "import socket; a,b=socket.socket(),socket.socket(); a.bind(('127.0.0.1',0)); b.bind(('127.0.0.1',0)); print(a.getsockname()[1],b.getsockname()[1])")
read -r sshport localport <<< "$ports"
ssh-keygen -q -t ed25519 -N '' -f "$tmp/host"
ssh-keygen -q -t ed25519 -N '' -f "$tmp/client"
printf '[127.0.0.1]:%s %s\n' "$sshport" "$(cat "$tmp/host.pub")" > "$tmp/known_hosts"
cat > "$tmp/sshd.conf" <<EOF
ListenAddress 127.0.0.1
Port $sshport
HostKey $tmp/host
PidFile $tmp/sshd.pid
AuthorizedKeysFile $tmp/client.pub
AllowUsers $(id -un)
AuthenticationMethods publickey
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
UsePAM yes
AllowTcpForwarding local
PermitOpen 127.0.0.1:$port
PermitTTY no
X11Forwarding no
AllowAgentForwarding no
AllowStreamLocalForwarding no
MaxSessions 0
EOF
sudo install -d -m 0755 /run/sshd
sudo /usr/sbin/sshd -f "$tmp/sshd.conf"
ssh -F /dev/null -fNM -S "$tmp/control" -p "$sshport" -i "$tmp/client" \
    -o IdentitiesOnly=yes -o BatchMode=yes -o ExitOnForwardFailure=yes \
    -o StrictHostKeyChecking=yes -o UserKnownHostsFile="$tmp/known_hosts" \
    -L "127.0.0.1:$localport:127.0.0.1:$port" 127.0.0.1
python3 - "$localport" <<'PY'
import json
import sys
from urllib.error import HTTPError
from urllib.request import ProxyHandler, build_opener

base = "http://127.0.0.1:" + sys.argv[1]
client = build_opener(ProxyHandler({}))
with client.open(base + "/api/csrf", timeout=5) as reply:
    assert reply.status == 200 and json.load(reply)["token"]
try:
    client.open(base + "/api/logs/20240101/download", timeout=5)
except HTTPError as reply:
    assert reply.code == 401 and reply.headers["Cache-Control"] == "no-store"
else:
    raise AssertionError("Anonymous download through the tunnel was accepted")
print("Verified a public session token and a protected download through a pinned SSH tunnel.")
PY
