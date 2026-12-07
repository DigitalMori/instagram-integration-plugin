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

## Release

Pushing a new `version` in `plugin.py` to `main` triggers `.github/workflows/release.yml`, which creates the GitHub tag and release for the ZenShop Workshop.

## License

AGPL-3.0
