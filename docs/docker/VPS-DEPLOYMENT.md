# RackNerd VPS deployment over SSH

Use a supported 64-bit Linux VPS with rootful Docker, a local persistent filesystem, and sufficient disk for recordings, interrupted transfers and recovery. Check the provider's rescue console before changing SSH or firewall rules. The initial deployment needs one administrator SSH route and a browser on the administrator's computer.

## Install Docker on a fresh Debian 13 host

The commands below target a new Debian 13 AMD64 or ARM64 host. Use the corresponding vendor instructions for Ubuntu or another supported host. Update the OS, apply kernel updates and reboot when required. Use a currently supported Docker Engine at least 28.0.0 and the maintained Compose plugin. Record the installed versions. [Docker's Debian installation guide](https://docs.docker.com/engine/install/debian/) · [Loopback publishing behavior](https://docs.docker.com/engine/network/port-publishing/)

```sh
sudo apt-get update
sudo apt-get upgrade
sudo apt-get install ca-certificates curl git
sudo install -d -m 0755 /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod 0644 /etc/apt/keyrings/docker.asc
printf 'deb [arch=%s signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian trixie stable\n' \
  "$(dpkg --print-architecture)" | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
sudo apt-get update
sudo apt-get install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo systemctl enable --now docker
sudo docker version
sudo docker compose version
```

## Before starting the application

- Verify the host key out of band. Test an SSH key in a second session, keep rescue access, then disable password authentication, keyboard-interactive password fallback and direct root login. Validate with `sudo sshd -t` and check the effective configuration with `sudo sshd -T`. Permit local forwarding for the administrator. Treat sudo and Docker daemon access as root-equivalent. Use sudo for each Docker command or designate a trusted Docker administrator. The application itself always uses UID/GID 10001.
- Restrict incoming SSH to the authorized management networks where practical. Deny other unsolicited inbound TCP traffic over both IPv4 and IPv6 at provider and host firewalls. Permit necessary ICMPv6 and return traffic. Keep Docker's firewall integration active. Docker port publishing uses forwarding/NAT that can precede UFW input filtering. Inspect the active iptables or nftables backend, including Docker forwarding rules. Keep direct routing to the container subnet disabled and disallow public forwarding to it. Record effective rules with `sudo nft list ruleset` or `sudo iptables-save` and `sudo ip6tables-save`. [Docker firewall behavior](https://docs.docker.com/engine/network/packet-filtering-firewalls/)
- Allocate private storage at `/srv/zoom-capture`. Verify local filesystem, mount identity and available bytes/inodes. Arrange boot ordering for separately mounted disks. For this RackNerd host, prepare a [file-backed encrypted snapshot and an independently held off-server copy](RACKNERD-RECOVERY.md). Host snapshots and full backups contain both ciphertext and decryption keys. Treat access to any complete snapshot as access to the grants. [Storage](STORAGE-REQUIREMENTS.md) · [Backup permissions and restore drill](BACKUP-AND-RESTORE.md)
- Install the reviewed SHA with the [exact paused installation and local SSH forwarding commands](QUICK-START.md). Leave trusted proxy and trusted hosts unset for tunnel operation. Keep the service on its own bridge with outbound DNS and HTTPS for the providers when authorized. Do not attach unrelated containers.

## Verify the real host

```sh
cd /opt/zoom-capture
zc() { sudo docker compose --env-file deployment.env "$@"; }
zc ps
zc port zoom-capture 5000
zc exec -T zoom-capture python container_runtime.py health
zc exec -T zoom-capture python service.py check-runtime
sudo ss -ltn
sudo docker info --format '{{json .SecurityOptions}}'
sudo docker inspect --format '{{.AppArmorProfile}} {{json .HostConfig.SecurityOpt}}' "$(zc ps -q zoom-capture)"
df -h /srv/zoom-capture
df -i /srv/zoom-capture
```

For the default port, `zc port` must report **127.0.0.1:5000**. Check Docker's published binding even when no userland proxy appears in `ss`. From an independent network with routes to the VPS, try `nc -4 -vz -w 5 "$VPS_IPV4" 5000` and, for each assigned public IPv6 address, `nc -6 -vz -w 5 "$VPS_IPV6" 5000`. Each connection must fail. Verify the SSH tunnel works from the administrator's computer. If a public connection succeeds, stop the service, correct routing/publishing and repeat. Record whether the VPS has globally routed IPv6.

Enable disk and inode alerts with enough lead time for a provider outage. Monitor OOM kills, disk latency and free space under competing VPS workloads. Perform a supervised reboot and a cold restore on separate storage. Confirm the same mounts, service identity, healthy paused dashboard, usable owner login and intact recordings. Review OS security updates regularly and schedule reboots around recording jobs. Update the application by qualifying a replacement immutable image and rehearsing rollback. [Update procedure](SECURITY-MAINTENANCE.md) · [Production gates](RELEASE-BLOCKERS.md)

## Signed-out acceptance before connecting providers

After enrolling, run these from the administrator's workstation through the SSH forward. Keep the browser signed in for the separate positive check. Curl starts without the browser's cookie. Expected status codes, in order, are 401, 401, 401, 302 with a local `/login` location, and 404. Check for `Cache-Control: no-store`. Use only synthetic data for this rehearsal.

```sh
BASE=http://127.0.0.1:5500
curl --noproxy '*' -sSI "$BASE/api/stats/export"
curl --noproxy '*' -sS -D - -o /dev/null -H 'Range: bytes=0-7' "$BASE/api/logs/20250115/download"
curl --noproxy '*' -sSI "$BASE/api/dropbox/status"
curl --noproxy '*' -sSI "$BASE/archive"
curl --noproxy '*' -sSI "$BASE/data/archive/private-recording.m4a"
```

In the owner browser, open Archive and Statistics, export a synthetic report, then log out. Open the saved export URL again and verify access is denied. If installing a public HTTPS proxy, repeat these same cookie-free checks from a separate network against the real HTTPS origin and verify its certificate, security headers and cache behavior. Repeat the public TCP checks above even with a proxy. Keep file-serving aliases, directory indexes and access to data or backup mounts out of the proxy configuration. [Dashboard route inventory and Dropbox privacy checks](RECORDING-CONFIDENTIALITY.md)
