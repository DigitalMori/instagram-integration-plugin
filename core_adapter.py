"""Gateway to ZenShop core settings (SRP: isolates core repository access)."""

from sqlalchemy.orm import Session

from app.plugins.instagram_integration.config import InstagramConfig
from app.repositories.settings import SettingsRepository


class CoreInstagramGateway:
    """Reads Instagram plugin configuration from ZenShop's SettingsRepository."""

    def config(self, session: Session) -> InstagramConfig:
        repo = SettingsRepository(session)
        settings = repo.get_settings()
        extra = getattr(settings, "extra_settings", None) or {}
        return InstagramConfig.from_settings(extra)
