# Security and owner recovery

The Docker host administrator controls the installation. Access to the Docker daemon can grant access to every mounted recording, configuration file and key. Restrict SSH, sudo, Docker-group membership, host backups and local shell access to the intended operators. Keep the Docker socket outside the application container. [Docker daemon access](https://docs.docker.com/engine/security/protect-access/)

## Dashboard and credentials

Enroll through the loopback-published service over SSH. The random setup code is available to the local service owner through `python service.py setup-code`. Codes expire after 15 minutes. The command refuses to issue a code once the owner is enrolled. Use a private interactive terminal and password manager. Treat terminal scrollback containing an enrollment code as private.

Waitress serves one application process. Flask checks authentication and CSRF on state-changing requests, uses a salted password verifier, and expires signed-in sessions after 12 hours. HTTPS sessions use Secure, HttpOnly and SameSite=Strict cookies. Plain HTTP is limited to a loopback host name and loopback or explicitly configured tunnel peer. Configure one exact proxy IP and allowed hostnames before offering HTTPS to remote clients. Discard inbound client-supplied forwarding information at the reverse proxy. Keep direct access to the backend restricted. [Remote access](REMOTE-ACCESS.md)

The normal installation generates service-owned keys under `/data/state/.zoom-capture-secrets`. The configuration stores encrypted Zoom client secrets and the encrypted Dropbox refresh grant. It also contains account and destination information and must remain private. The session key signs browser cookies. SQLite, logs and recordings can reveal meeting or participant details. Protect each mount and backup, including `deployment.env` and any separate key escrow. At-rest credential encryption relies on keeping the host and the key protected.

The Docker setup uses the authenticated dashboard for provider authorization. Compose secrets can mount a file for a selected service, but there is no provider credential-file importer in the standard installation. Entering rotating credentials through the dashboard updates the protected configuration used by the worker. Keep provider secrets out of deployment environment variables, build arguments, image layers, commands, shared logs and support tickets. [Compose secrets](https://docs.docker.com/compose/how-tos/use-secrets/) · [Dropbox enrollment](DROPBOX-SETUP.md)

The service runs as UID and GID 10001 with a read-only image filesystem, dropped Linux capabilities, and no-new-privileges. Its supported persistent mounts are local, private, distinct and writable by that identity. Preserve the configuration, database, credentials key, signing key, protected archive and recovery data as one backup set. [Storage requirements](STORAGE-REQUIREMENTS.md) · [Backup and restore](BACKUP-AND-RESTORE.md)

## Recover a forgotten dashboard passphrase

Use your authorized SSH login to the Docker host. An operator with host-level control can change the enrolled owner's passphrase without knowing the previous one. The operation takes the service and archive ownership locks and requires a stopped installation. A one-time container prompts on a private terminal. The dashboard has no remote recovery endpoint.

1. Work from the deployment directory in an unrecorded interactive SSH terminal. If another administrator is signed in, finish active work first. Stop the service and check its status.

   ```sh
   cd /opt/zoom-capture
   sudo docker compose --env-file deployment.env stop zoom-capture
   sudo docker compose --env-file deployment.env ps --all
   ```

2. Run the recovery command in that same terminal. Keep standard input and standard error attached to the terminal. Enter the new passphrase (12–1024 characters), press Enter, then repeat it. The terminal announces each prompt and suppresses input echo. A mismatch, Ctrl+C or unavailable echo protection leaves the existing verifier in place. A running writer or backup must release ownership before recovery can proceed.

   ```sh
   sudo docker compose --env-file deployment.env run --rm --no-deps zoom-capture reset-owner-password
   ```

3. After the success message, restart the configured service and reconnect using the tunnel or approved HTTPS endpoint.

   ```sh
   sudo docker compose --env-file deployment.env up -d --no-build --wait
   ```

4. Sign in with the new passphrase and inventory the account and archive state. Previous web sessions require fresh sign-in. Take a new protected backup after the change. Older snapshots contain their previous password verifier, so repeat recovery on a stopped restored installation before reopening access.

A lost signing or encryption key, missing database or failed installation-identity check requires the matching protected backup. A password reset replaces the owner verifier and revokes all dashboard sessions. [Backup and restore](BACKUP-AND-RESTORE.md)
