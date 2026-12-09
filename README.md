# Instagram Integration Plugin for ZenShop

Connects ZenShop to the **Instagram Graph API** so you can manage Direct chats, post comments, insights, mentions/tags, and webhook auto-replies from the ZenShop backoffice.

## Features

- **Direct Chats**: View Instagram Direct conversations and reply from **Backoffice -> Instagram -> Chats**.
- **Post & Reel Comments**: List media, read comments, reply, hide/unhide, or delete comments.
- **Insights**: View account-level metrics (`impressions`, `reach`, `profile_views`) and per-media insights.
- **Mentions & Tags**: Monitor posts where your account is tagged.
- **Webhooks & Auto-Reply**: Verify Meta webhook challenges (`GET /webhook`), validate `X-Hub-Signature-256` (`POST /webhook`), and optionally send automatic replies to new inbound DMs and comments.
- **Encrypted credentials**: `instagram_access_token`, `instagram_app_secret` and `instagram_webhook_verify_secret` are stored encrypted and masked by ZenShop core.

## Requirements

1. An **Instagram Professional** account (Business or Creator) linked to a Facebook Page.
2. A Meta App with `instagram_manage_messages`, `instagram_manage_comments`, and `instagram_manage_insights` permissions.
3. Your **Instagram Account ID** and a **Page / System User Access Token**.
4. For webhooks, the **Meta App Secret**. Without it every incoming webhook is rejected.

## Webhook setup

1. In the plugin settings, enter the **Meta App Secret** and a **Webhook verify token** of your choice (a long random string).
2. In the Meta App Webhooks page, set the callback URL to `https://<your-store>/api/v1/plugins/instagram_integration/webhook` and enter the same verify token.
3. Subscribe to the `messages`, `comments` and `mentions` fields.
4. Optional: enable **webhook auto-reply** and write the message.

## Upgrading to 1.2.0

- Enter the **Meta App Secret**: webhooks are now rejected without it.
- Enter the **Webhook verify token** again. The setting is now `instagram_webhook_verify_secret`; the old `instagram_webhook_verify_token` value is no longer read and stays unencrypted in the database until you delete it.
- If you used an earlier version with a real access token, generate a new one: the old versions sent it in the request URL, which can end up in logs.

## Security notes

- Incoming webhooks must carry a valid `X-Hub-Signature-256`.
- The access token is sent to Meta in the `Authorization` header.
- Instagram object IDs are validated before a request URL is built.
- Automatic replies are limited: one per event (redeliveries are ignored), one per person per hour and 100 per hour for the account. The counters live in ZenShop's shared store, so they hold across workers and restarts. An event without an id is never answered.
- The webhook body is limited to 1 MB and is parsed only after its signature is verified.
- A failed auto-reply is logged and not retried.

## Release

Pushing a new `version` in `plugin.py` to `main` triggers `.github/workflows/release.yml`, which creates the GitHub tag and release for the ZenShop Workshop.

## License

AGPL-3.0
