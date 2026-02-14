# Zoom Server-to-Server OAuth Setup

This application uses Zoom's **Server-to-Server (S2S) OAuth** to access cloud recordings. Follow these steps to create an app and obtain the credentials needed to add an account.

## 1. Create a Server-to-Server OAuth App

1. Sign in to the [Zoom App Marketplace](https://marketplace.zoom.us/) as an account owner or admin.
2. Click **Develop** in the top menu, then select **Build App**.
3. Find **Server-to-Server OAuth** and click **Create**.
4. Enter a name for your app (e.g., "Recording Archival") and click **Create**.

## 2. Get Your Credentials

After creating the app, the **App Credentials** page displays three values you'll need:

- **Account ID** — enter this in the *Zoom Account ID* field when adding an account
- **Client ID** — enter this in the *Client ID* field
- **Client Secret** — enter this in the *Client Secret* field

> **Warning:** Copy the Client Secret immediately — it cannot be viewed again after leaving the page (though you can regenerate it).

## 3. Fill in App Information

Navigate to the **Information** section and provide the required fields:

- Company Name
- Developer Name
- Developer Email

## 4. Add Required Scopes

Navigate to the **Scopes** section, click **Add Scopes**, and add the following:

| Scope | Purpose |
|-------|---------|
| `cloud_recording:read:list_user_recordings` | List recordings for a user |
| `cloud_recording:read:list_recording_files` | Access recording file download URLs |
| `user:read:user` | Read user info (used for connection testing) |

**Tip:** Search for "cloud_recording" and "user" in the scope picker to find these quickly.

## 5. Activate the App

Click **Activate your app**. Resolve any validation errors shown before activation. Once activated, return to the Zoom Capture web UI, click **Add Account**, and enter the three credential values from step 2.

## Further Reading

- [Create an internal app](https://developers.zoom.us/docs/internal-apps/create/)
- [S2S OAuth guide](https://developers.zoom.us/docs/internal-apps/s2s-oauth/)
