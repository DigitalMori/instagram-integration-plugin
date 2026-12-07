# Instagram Integration Plugin for ZenShop

Connects ZenShop to the **Instagram Messaging API** (Meta Graph API) so you can view all Instagram Direct conversations and reply directly from the ZenShop backoffice.

## Features

- **Conversations list**: View recent Instagram Direct threads with participant username and last message preview.
- **Message history**: Read inbound and outbound messages in chronological order.
- **Direct replies**: Reply to customers directly from **Backoffice -> Instagram Chats**.
- **Encrypted credentials**: `instagram_access_token` is stored encrypted and masked by ZenShop core.

## Requirements

1. An **Instagram Professional** account (Business or Creator) linked to a Facebook Page.
2. A Meta App with the `instagram_manage_messages` permission.
3. Your **Instagram Account ID** and a **Page / System User Access Token**.

## Configuration

1. Install and enable **Instagram Integration** from the ZenShop Workshop / Plugins page.
2. Open the plugin settings and fill in:
   - **Instagram Account ID**
   - **Instagram Access Token**
   - **Graph API version** (default: `v24.0`)
3. Open **Instagram Chats** in the backoffice sidebar.

## Release

Pushing a new `version` in `plugin.py` to `main` triggers `.github/workflows/release.yml`, which creates the GitHub tag and release for the ZenShop Workshop.

## License

AGPL-3.0
