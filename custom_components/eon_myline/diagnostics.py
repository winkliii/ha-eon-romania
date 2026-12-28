"""Diagnostics (passwords, tokens and personal data removed)."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from .const import CONF_TOKEN
from .coordinator import EonConfigEntry

TO_REDACT = {
    CONF_PASSWORD,
    CONF_USERNAME,
    CONF_TOKEN,
    "access_token",
    "refresh_token",
    "email",
    "firstName",
    "lastName",
    "mobilePhoneNumber",
    "fixPhoneNumber",
    "consumptionPointAddress",
    "mailingAddress",
    "pod",
    "address",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: EonConfigEntry
) -> dict[str, Any]:
    """Return redacted diagnostics."""
    coordinator = entry.runtime_data
    token = coordinator.client.token
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "options": dict(entry.options),
        "session": {
            "flow": token.flow if token else None,
            "uses_2fa": token.mfa if token else None,
            "expires_at": token.expires_at if token else None,
            "has_refresh_token": bool(token and token.refresh_token),
        },
        "data": async_redact_data(
            {code: asdict(data) for code, data in (coordinator.data or {}).items()}, TO_REDACT
        ),
    }
