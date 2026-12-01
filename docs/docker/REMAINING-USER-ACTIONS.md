# Actions requiring the administrator

Start with the [physical Pi rehearsal](RASPBERRY-PI-STAGING.md) and the [paused installation commands](QUICK-START.md). Keep live provider credentials out of the first installation. Use the [RackNerd host checklist](VPS-DEPLOYMENT.md) before moving any protected state to a VPS.

1. Designate the isolated staging host, its architecture, dedicated local storage, an encrypted independent backup destination, retention and key custodians. Authorize the installation and choose SSH forwarding or the site's existing TLS endpoint.
2. Verify SSH, firewall, Docker access, service ownership, backup access and the intended remote proxy from the real host and a separate client. Rehearse backup restoration on separate storage, a host reboot, mount unavailability and recovery. Confirm the administrator can access a private terminal for enrollment and recovery.
3. Authorize the test Zoom accounts, hosts and exact scope. Supply credentials through the authenticated dashboard. Build the independent inventory and compare actual results. [Live Zoom acceptance](LIVE-ZOOM-ACCEPTANCE.md)
4. If Dropbox is the intended permanent archive, select the app-access scope and dedicated test folder. Grant consent directly to Dropbox, then approve the controlled live verification. Decide local retention only after verifying an independent backup. [Dropbox acceptance](DROPBOX-ACCEPTANCE.md)
5. Complete the native screen-reader and spreadsheet-reader checks using the actual software. Record workflow outcomes and assistance needed privately. [Screen-reader acceptance](SCREEN-READER-ACCEPTANCE.md)
6. Review outstanding vendor advisories with the system owner and approve the actual image digest, schedule and go-live decision after the blockers close. Keep production and broad tenant access on hold until that decision.
7. Assign the weekly advisory review. GitHub's native cron activates when the workflow is on the default branch. Until then, dispatch the branch qualification each week and save both complete artifacts before expiry. Record vendor release checks and approve each replacement image separately. [Maintenance commands](SECURITY-MAINTENANCE.md)
