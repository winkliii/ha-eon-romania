"""The dashboard card, served by the integration so there is no resource to add by hand."""

from __future__ import annotations

from pathlib import Path

from homeassistant.components import frontend
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant

from .const import DOMAIN

CARD_FILE = "eon-myline-card.js"
STATIC_URL = f"/{DOMAIN}_static"
FRONTEND_DIR = Path(__file__).parent / "www"
CARD_VERSION = "0.4.0"
CARD_URL = f"{STATIC_URL}/{CARD_FILE}?v={CARD_VERSION}"


async def async_setup_frontend(hass: HomeAssistant) -> None:
    """Serve the card once per Home Assistant start and load it on every dashboard."""
    data = hass.data.setdefault(DOMAIN, {})
    if data.get("frontend"):
        return
    data["frontend"] = True
    await hass.http.async_register_static_paths(
        [StaticPathConfig(STATIC_URL, str(FRONTEND_DIR), False)]
    )
    frontend.add_extra_js_url(hass, CARD_URL)
