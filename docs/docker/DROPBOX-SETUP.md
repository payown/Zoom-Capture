# Connect a Dropbox archive

Local archival works independently of Dropbox. While the installation is in offline inspection, the Dropbox page displays setup instructions. Start consent, exchange tokens, test access and enable uploads only after the operator and runtime admit provider access. Keep local retention set to **Keep all verified local recordings** during acceptance. [Release blockers](RELEASE-BLOCKERS.md)

## Register this installation once

1. Sign in to the Dropbox App Console, select **Create app**, then **Scoped access**. Choose **App folder** for a dedicated archive inside the app’s own folder under Apps. Choose **Full Dropbox** only if recordings must go into an existing folder elsewhere in your personal namespace. Full Dropbox extends the selected permissions across that namespace. Name the app and create it. [Dropbox App Console](https://www.dropbox.com/developers/apps) · [Dropbox content access](https://developers.dropbox.com/oauth-guide)
2. On **Permissions**, enable these three user scopes and submit your changes. `account_info.read` checks the account ID and space usage. `files.metadata.read` checks the destination, lists files and verifies remote IDs, revisions, sizes and content hashes. `files.content.write` uploads recordings, resumes upload sessions and creates the optional write-test file. The app requests these scopes explicitly, including on reauthorization. Sharing and team administration are outside its operations. [Dropbox API reference](https://www.dropbox.com/developers/documentation/http/documentation)
3. On **Settings**, under **OAuth 2**, enable **Allow public clients** for PKCE. Add this exact redirect URI, including its port, without a trailing slash. Copy the **App key** from Settings. Zoom Capture uses a per-attempt PKCE verifier and needs only this public app key. [Dropbox authorization parameters](https://docs.dropboxapi.com/dropbox-api/docs/get-started/authorization)

```text
http://localhost:5500/oauth/dropbox/callback
```

Dropbox documents an HTTP exception for localhost and exact matching against registered URIs. Its App Console requires a sign-in. Confirm that the actual registration saves this value and that consent returns correctly during authorized provider acceptance. [Dropbox OAuth reference](https://docs.dropboxapi.com/dropbox-api/docs/get-started/authorization)

## Connect through the private tunnel

1. On the administrator’s computer, substitute the VPS hostname or IP address, run the following command, and keep the terminal open. The local listener and destination both bind to IPv4 loopback. The return request travels through the operator’s browser and SSH tunnel. [SSH access](REMOTE-ACCESS.md)

   ```sh
   ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:5500:127.0.0.1:5000 payown@VPS_HOST
   ```
2. Open the dashboard using **localhost** and sign in on that hostname. A sign-in on the numeric loopback address uses a different host cookie. Open **Dropbox**, enter the **Dropbox app key**, then choose **Connect to Dropbox**. Dropbox opens in the same tab. Enter account credentials only on Dropbox’s website, review the requested permissions and approve using the intended account. Follow any return link Dropbox displays. [Forwarded Dropbox settings](http://localhost:5500/dropbox)
3. On **Dropbox authorization result**, read the outcome, then choose **Return to Dropbox settings**. Confirm the saved Dropbox account ID. If consent is declined, the login expires or ten minutes elapse, sign in again as needed and start a fresh authorization. Starting another authorization supersedes the pending attempt. A failed reauthorization preserves the previous saved grant.
4. For a browser or origin that cannot receive the redirect, expand **Use a one-time code instead**. Enter the app key, choose **Prepare authorization**, then **Authorize in Dropbox (opens a new tab)**. Copy the code displayed by Dropbox, return to the original tab, enter it and choose **Complete connection**. The fallback omits the redirect URI and uses a separate owner-session-bound PKCE attempt. [Dropbox code flow](https://docs.dropboxapi.com/dropbox-api/docs/get-started/authorization)

## Verify the account and destination

1. Enter the **Dropbox archive folder**. Leave it blank to use the app’s permitted root. For App folder access, enter `/Recordings` for an existing Recordings subfolder inside the app folder. With Full Dropbox access, enter an absolute path within the authorizing user’s personal namespace. Create the destination in Dropbox first and review its existing membership and sharing settings.
2. Choose **Check connection, folder and space**. Compare the account ID, verified email when available, and destination with the intended archive. The email is shown only for this check. The stable Dropbox ID binds the account to the archive. **Verify write access with a test file** writes and independently checks a uniquely named disposable text file. You can remove it yourself in Dropbox. [Dropbox account identity](https://docs.dropboxapi.com/dropbox-api/api-reference/user-endpoints/users/get-current-account)
3. Leave **Keep all verified local recordings** selected. Enable uploads and save only when the operator has approved this destination. Starting the scheduler permits queue processing for existing verified recordings and can contact enabled Zoom accounts. Review pending bytes and verified receipts after the first controlled upload. [Live Dropbox acceptance](DROPBOX-ACCEPTANCE.md)

## Reauthorize and disconnect

Choose **Reauthorize Dropbox** to renew access with the original app and account. A stored grant can be revoked at Dropbox even while the dashboard shows it is saved. Reauthorize when a connection check reports a rejected grant. **Disconnect Dropbox and pause uploads** removes the local grant and resets retention to keep all. A transfer already in progress may finish. For provider-side revocation, remove the app in Dropbox’s Connected apps settings. Consider encrypted grant copies in older backups. [Dropbox connected apps](https://www.dropbox.com/account/connected_apps)

## How the browser return is protected

A new browser attempt generates a 256-bit random state and an independent S256 challenge. The installation stores a digest binding the state to this dashboard login, this provider and this flow. Its pending verifier and long-lived refresh token use the existing encrypted configuration. The fixed callback origin is independent of user input. The configured production Waitress server has no request access logger. Avoid collecting callback URLs, request bodies or browser traces when troubleshooting.

The initial cross-site GET serves a static return page without accessing the owner session or setting a cookie. The page removes the callback query from its history entry, obtains the same-origin CSRF token, and sends the callback result by authenticated POST. The dashboard keeps its Strict, HttpOnly cookie policy. The server claims the pending verifier under a configuration revision lock before contacting the fixed Dropbox token endpoint. A stale result, competing edit, changed account, or revoked login cannot install a replacement grant. The provider client requests offline access, retains short-lived access tokens in memory, and renews them from the encrypted refresh grant. [PKCE](https://datatracker.ietf.org/doc/html/rfc7636) · [OAuth Security Best Current Practice](https://datatracker.ietf.org/doc/html/rfc9700)
