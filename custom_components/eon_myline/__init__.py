"""E.ON Myline (Romania) integration."""

from __future__ import annotations

from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import EonClient, TokenSet
from .const import CONF_TOKEN
from .coordinator import EonConfigEntry, EonCoordinator

PLATFORMS: list[Platform] = [Platform.SENSOR, Platform.BINARY_SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: EonConfigEntry) -> bool:
    """Set up one Myline account."""
    from .frontend import async_setup_frontend  # noqa: PLC0415

    await async_setup_frontend(hass)

    @callback
    def _save_token(token: TokenSet) -> None:
        # Keep the session across restarts: next start refreshes instead of logging in.
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_TOKEN: token.as_dict()}
        )

    client = EonClient(
        async_get_clientsession(hass),
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
        TokenSet.from_dict(entry.data.get(CONF_TOKEN)),
        _save_token,
    )
    coordinator = EonCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_options_updated))
    return True


async def _options_updated(hass: HomeAssistant, entry: EonConfigEntry) -> None:
    # The listener also fires when the token is saved: reload only for options.
    if dict(entry.options) != entry.runtime_data.options_snapshot:
        await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: EonConfigEntry) -> bool:
    """Unload."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
