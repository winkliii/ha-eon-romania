"""Config flow: e-mail + password, optional 2FA code, contract choice, reauth."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    EonAuthError,
    EonClient,
    EonConnectionError,
    EonError,
    EonMfaRequired,
    MfaChallenge,
    TokenSet,
)
from .const import (
    CONF_CONTRACTS,
    CONF_TOKEN,
    CONF_UPDATE_HOURS,
    DEFAULT_UPDATE_HOURS,
    DOMAIN,
    MAX_UPDATE_HOURS,
    MIN_UPDATE_HOURS,
    NAME,
)
from .parse import KIND_COLLECTIVE, KIND_GAS, contract_address, contract_kind

_LOGGER = logging.getLogger(__name__)

CONF_CODE = "code"
CONF_RESEND = "resend"

_KIND_LABEL = {KIND_GAS: "gaz", KIND_COLLECTIVE: "gaz + curent", "electricity": "curent"}


def _contract_label(contract: dict[str, Any]) -> str:
    code = contract["accountContract"]
    address = contract_address(contract)
    kind = _KIND_LABEL.get(contract_kind(contract), "")
    label = f"{code} ({kind})" if kind else code
    return f"{label} — {address}" if address else label


class EonConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add an E.ON Myline account."""

    VERSION = 1

    def __init__(self) -> None:
        self._username = ""
        self._password = ""
        self._client: EonClient | None = None
        self._challenge: MfaChallenge | None = None
        self._token: TokenSet | None = None
        self._contracts: list[dict[str, Any]] = []

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Options."""
        return EonOptionsFlow()

    # -------------------------------------------------------------- helpers

    def _new_client(self) -> EonClient:
        return EonClient(async_get_clientsession(self.hass), self._username, self._password)

    async def _login(self) -> dict[str, str]:
        """Try to log in; returns form errors ({} = token or 2FA challenge ready)."""
        self._client = self._new_client()
        self._challenge = None
        self._token = None
        try:
            self._token = await self._client.login()
        except EonMfaRequired as err:
            self._challenge = err.challenge
        except EonAuthError:
            return {"base": "invalid_auth"}
        except EonConnectionError:
            return {"base": "cannot_connect"}
        except EonError:
            _LOGGER.exception("Unexpected Myline login answer")
            return {"base": "unknown"}
        return {}

    async def _after_login(self) -> ConfigFlowResult:
        if self._challenge is not None:
            return await self.async_step_mfa()
        return await self._logged_in()

    async def _logged_in(self) -> ConfigFlowResult:
        assert self._token is not None and self._client is not None
        if self.source == "reauth":
            entry = self._get_reauth_entry()
            return self.async_update_reload_and_abort(
                entry,
                data_updates={
                    CONF_PASSWORD: self._password,
                    CONF_TOKEN: self._token.as_dict(),
                },
            )
        try:
            self._contracts = await self._client.contracts()
        except EonError:
            _LOGGER.warning("Could not read the contract list", exc_info=True)
            self._contracts = []
        if len(self._contracts) <= 1:
            return self._create([c["accountContract"] for c in self._contracts])
        return await self.async_step_contracts()

    def _create(self, contracts: list[str]) -> ConfigFlowResult:
        assert self._token is not None
        return self.async_create_entry(
            title=f"{NAME} ({self._username})",
            data={
                CONF_USERNAME: self._username,
                CONF_PASSWORD: self._password,
                CONF_TOKEN: self._token.as_dict(),
                CONF_CONTRACTS: contracts,
            },
        )

    # -------------------------------------------------------------- steps

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """E-mail and password."""
        errors: dict[str, str] = {}
        if user_input is not None:
            self._username = user_input[CONF_USERNAME].strip()
            self._password = user_input[CONF_PASSWORD]
            await self.async_set_unique_id(self._username.lower())
            self._abort_if_unique_id_configured()
            errors = await self._login()
            if not errors:
                return await self._after_login()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_USERNAME, default=self._username): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.EMAIL, autocomplete="username")
                    ),
                    vol.Required(CONF_PASSWORD): TextSelector(
                        TextSelectorConfig(
                            type=TextSelectorType.PASSWORD, autocomplete="current-password"
                        )
                    ),
                }
            ),
            errors=errors,
        )

    async def async_step_mfa(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The code E.ON sent by e-mail / SMS."""
        assert self._client is not None and self._challenge is not None
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input.get(CONF_RESEND):
                try:
                    await self._client.resend_mfa(self._challenge)
                except EonError:
                    errors["base"] = "resend_failed"
            else:
                try:
                    self._token = await self._client.complete_mfa(
                        self._challenge, str(user_input.get(CONF_CODE, ""))
                    )
                except EonAuthError:
                    errors[CONF_CODE] = "invalid_code"
                except EonConnectionError:
                    errors["base"] = "cannot_connect"
                except EonError:
                    errors["base"] = "unknown"
                else:
                    return await self._logged_in()
        return self.async_show_form(
            step_id="mfa",
            data_schema=vol.Schema(
                {
                    vol.Optional(CONF_CODE): TextSelector(
                        TextSelectorConfig(autocomplete="one-time-code")
                    ),
                    vol.Optional(CONF_RESEND, default=False): BooleanSelector(),
                }
            ),
            description_placeholders={
                "recipient": self._challenge.recipient or self._challenge.type,
            },
            errors=errors,
        )

    async def async_step_contracts(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the contracts (default: all)."""
        errors: dict[str, str] = {}
        if user_input is not None:
            chosen = list(user_input.get(CONF_CONTRACTS) or [])
            if chosen:
                return self._create(chosen)
            errors[CONF_CONTRACTS] = "no_contract"
        options = [
            SelectOptionDict(value=c["accountContract"], label=_contract_label(c))
            for c in self._contracts
        ]
        return self.async_show_form(
            step_id="contracts",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_CONTRACTS, default=[o["value"] for o in options]
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=options, multiple=True, mode=SelectSelectorMode.LIST
                        )
                    )
                }
            ),
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Session lost: ask the user to log in again."""
        self._username = entry_data[CONF_USERNAME]
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Password again (a 2FA code follows if the account uses it)."""
        errors: dict[str, str] = {}
        if user_input is not None:
            self._password = user_input[CONF_PASSWORD]
            errors = await self._login()
            if not errors:
                return await self._after_login()
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_PASSWORD): TextSelector(
                        TextSelectorConfig(
                            type=TextSelectorType.PASSWORD, autocomplete="current-password"
                        )
                    )
                }
            ),
            description_placeholders={"username": self._username},
            errors=errors,
        )


class EonOptionsFlow(OptionsFlow):
    """How often to read the account."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                data={CONF_UPDATE_HOURS: int(user_input[CONF_UPDATE_HOURS])}
            )
        current = self.config_entry.options.get(CONF_UPDATE_HOURS, DEFAULT_UPDATE_HOURS)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_UPDATE_HOURS, default=current): NumberSelector(
                        NumberSelectorConfig(
                            min=MIN_UPDATE_HOURS,
                            max=MAX_UPDATE_HOURS,
                            step=1,
                            mode=NumberSelectorMode.BOX,
                            unit_of_measurement="h",
                        )
                    )
                }
            ),
        )
