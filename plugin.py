from typing import Any, Dict, List, Optional

from fastapi import APIRouter

from app.core.i18n import N_
from app.core.plugins import BasePlugin
from app.plugins.instagram_integration.config import (
    ACCESS_TOKEN_KEY,
    ACCOUNT_ID_KEY,
    APP_SECRET_KEY,
    AUTO_REPLY_ENABLED_KEY,
    AUTO_REPLY_MESSAGE_KEY,
    DEFAULT_GRAPH_VERSION,
    GRAPH_VERSION_KEY,
    PAGE_ID_KEY,
    WEBHOOK_VERIFY_TOKEN_KEY,
)
from app.plugins.instagram_integration.router import MANAGE_PERMISSION
from app.plugins.instagram_integration.router import router as instagram_router

ADMIN_TEMPLATE = "instagram_integration/templates/admin.jinja2"


class InstagramIntegrationPlugin(BasePlugin):
    """Instagram integration: Direct chats, post comments, insights, mentions/tags, and webhooks."""

    id = "instagram_integration"
    name = "Instagram Integration"
    version = "1.2.8"
    description = "Connects to Instagram Graph API for Direct chats, post comments, insights, tags/mentions, and auto-reply webhooks."
    author = "DigitalMori"

    def get_permissions(self) -> List[Dict[str, str]]:
        return [
            {
                "code": MANAGE_PERMISSION,
                "description": N_("Manage Instagram Direct chats, comments, insights, and tags"),
            }
        ]

    def get_api_router(self) -> Optional[APIRouter]:
        return instagram_router

    def get_navigation_items(self) -> List[Dict[str, Any]]:
        return [
            {
                "url": "/backoffice/plugins/instagram_integration/chats",
                "title": N_("Instagram"),
                "icon": "ti ti-brand-instagram",
                "active_view": "instagram_integration",
                "permission": MANAGE_PERMISSION,
            }
        ]

    def get_backoffice_pages(self) -> List[Dict[str, Any]]:
        return [
            {
                "slug": "chats",
                "template": ADMIN_TEMPLATE,
                "permission": MANAGE_PERMISSION,
                "active_view": "instagram_integration",
            }
        ]

    def get_extra_settings_schema(self) -> List[Dict[str, Any]]:
        return [
            {
                "key": ACCOUNT_ID_KEY,
                "label": N_("Instagram Account ID"),
                "type": "text",
                "default": "",
                "description": N_("Instagram Professional (Business/Creator) Account ID linked to your Facebook Page."),
            },
            {
                "key": PAGE_ID_KEY,
                "label": N_("Facebook Page ID (optional)"),
                "type": "text",
                "default": "",
                "description": N_("Linked Facebook Page ID used for listing Direct conversations on graph.facebook.com."),
            },
            {
                "key": ACCESS_TOKEN_KEY,
                "label": N_("Instagram Access Token"),
                "type": "text",
                "default": "",
                "description": N_("Page or System User token with instagram_manage_messages, instagram_manage_comments, and instagram_manage_insights. Stored encrypted."),
            },
            {
                "key": GRAPH_VERSION_KEY,
                "label": N_("Graph API version"),
                "type": "text",
                "default": DEFAULT_GRAPH_VERSION,
                "description": N_("Meta Graph API version, e.g. v24.0."),
            },
            {
                "key": WEBHOOK_VERIFY_TOKEN_KEY,
                "label": N_("Webhook verify token"),
                "type": "text",
                "default": "",
                "description": N_("Secret verify token configured in Meta App Webhooks for /api/v1/plugins/instagram_integration/webhook."),
            },
            {
                "key": APP_SECRET_KEY,
                "label": N_("Meta App Secret"),
                "type": "text",
                "default": "",
                "description": N_("Meta App Secret used to verify X-Hub-Signature-256. Required: without it incoming webhooks are rejected. Stored encrypted."),
            },
            {
                "key": AUTO_REPLY_ENABLED_KEY,
                "label": N_("Enable webhook auto-reply"),
                "type": "boolean",
                "default": False,
                "description": N_("Automatically reply to new inbound Direct messages and comments received via webhook."),
            },
            {
                "key": AUTO_REPLY_MESSAGE_KEY,
                "label": N_("Auto-reply message"),
                "type": "text",
                "default": "",
                "description": N_("Template message sent automatically when webhook auto-reply is enabled."),
            },
        ]
