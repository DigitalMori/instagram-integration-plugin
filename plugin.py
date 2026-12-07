from typing import Any, Dict, List, Optional

from fastapi import APIRouter

from app.core.i18n import N_
from app.core.plugins import BasePlugin
from app.plugins.instagram_integration.config import (
    ACCESS_TOKEN_KEY,
    ACCOUNT_ID_KEY,
    DEFAULT_GRAPH_VERSION,
    GRAPH_VERSION_KEY,
)
from app.plugins.instagram_integration.router import MANAGE_PERMISSION
from app.plugins.instagram_integration.router import router as instagram_router

ADMIN_TEMPLATE = "instagram_integration/templates/admin.jinja2"


class InstagramIntegrationPlugin(BasePlugin):
    """Instagram Direct Messaging integration: view all chats and reply from ZenShop."""

    id = "instagram_integration"
    name = "Instagram Integration"
    version = "1.0.0"
    description = "Connects to Instagram Messaging API to view all chats and reply directly from ZenShop."
    author = "DigitalMori"

    def get_permissions(self) -> List[Dict[str, str]]:
        return [
            {
                "code": MANAGE_PERMISSION,
                "description": N_("View Instagram Direct chats and send replies"),
            }
        ]

    def get_api_router(self) -> Optional[APIRouter]:
        return instagram_router

    def get_navigation_items(self) -> List[Dict[str, Any]]:
        return [
            {
                "url": "/backoffice/plugins/instagram_integration/chats",
                "title": N_("Instagram Chats"),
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
                "key": ACCESS_TOKEN_KEY,
                "label": N_("Instagram Access Token"),
                "type": "text",
                "default": "",
                "description": N_("Page or System User token with instagram_manage_messages permission. Stored encrypted."),
            },
            {
                "key": GRAPH_VERSION_KEY,
                "label": N_("Graph API version"),
                "type": "text",
                "default": DEFAULT_GRAPH_VERSION,
                "description": N_("Meta Graph API version, e.g. v24.0."),
            },
        ]
