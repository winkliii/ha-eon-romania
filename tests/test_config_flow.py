"""Config flow: add account, 2FA, contract choice, reauth, options."""

from __future__ import annotations

from unittest.mock import patch

from homeassistant import config_entries
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.data_entry_flow import FlowResultType

from custom_components.eon_myline.const import (
    CONF_CONTRACTS,
    CONF_TOKEN,
    CONF_UPDATE_HOURS,
    DOMAIN,
    PATH_CONTRACTS,
    PATH_LOGIN,
    PATH_MFA_LOGIN,
    PATH_MFA_RESEND,
)

from .conftest import (
    DUO,
    MFA_ANSWER,
    PASSWORD,
    USER,
    mock_login_mfa,
    mock_login_ok,
    token_answer,
    url,
)

SETUP = "custom_components.eon_myline.async_setup_entry"
TWO = [
    {"accountContract": "002100000002", "utilityType": "02"},
    {"accountContract": "003100000003", "utilityType": "01"},
]


async def _start(hass):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )


async def test_single_contract_created_directly(hass, aioclient_mock):
    mock_login_ok(aioclient_mock)
    aioclient_mock.get(url(PATH_CONTRACTS), json=[{"accountContract": DUO, "utilityType": "00"}])
    result = await _start(hass)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "user"
    with patch(SETUP, return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_USERNAME: f" {USER} ", CONF_PASSWORD: PASSWORD}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    data = result["data"]
    assert data[CONF_USERNAME] == USER and data[CONF_CONTRACTS] == [DUO]
    assert data[CONF_TOKEN]["access_token"] == "acc-1"
    assert result["result"].unique_id == USER


async def test_choose_contracts(hass, aioclient_mock):
    mock_login_ok(aioclient_mock)
    aioclient_mock.get(url(PATH_CONTRACTS), json=TWO)
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: USER, CONF_PASSWORD: PASSWORD}
    )
    assert result["step_id"] == "contracts"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_CONTRACTS: []})
    assert result["errors"] == {CONF_CONTRACTS: "no_contract"}
    with patch(SETUP, return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_CONTRACTS: ["003100000003"]}
        )
    assert result["data"][CONF_CONTRACTS] == ["003100000003"]


async def test_two_factor(hass, aioclient_mock):
    aioclient_mock.post(url(PATH_LOGIN["mobile"]), status=400, json=MFA_ANSWER)
    aioclient_mock.post(url(PATH_MFA_RESEND), json={})
    aioclient_mock.get(url(PATH_CONTRACTS), json=[{"accountContract": DUO}])
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: USER, CONF_PASSWORD: PASSWORD}
    )
    assert result["step_id"] == "mfa"
    assert result["description_placeholders"]["recipient"] == "t***@example.com"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"resend": True})
    assert result["step_id"] == "mfa" and not result["errors"]

    aioclient_mock.post(url(PATH_MFA_LOGIN["mobile"]), status=400, json={"code": "x"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"code": "000"})
    assert result["errors"] == {"code": "invalid_code"}

    aioclient_mock.clear_requests()
    aioclient_mock.post(url(PATH_MFA_LOGIN["mobile"]), json=token_answer("acc-m"))
    aioclient_mock.get(url(PATH_CONTRACTS), json=[{"accountContract": DUO}])
    with patch(SETUP, return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"code": "123456"}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_TOKEN]["mfa"] is True


async def test_errors(hass, aioclient_mock):
    aioclient_mock.post(url(PATH_LOGIN["mobile"]), status=400, json={"code": "6101"})
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: USER, CONF_PASSWORD: "gresit"}
    )
    assert result["errors"] == {"base": "invalid_auth"}
    aioclient_mock.clear_requests()
    aioclient_mock.post(url(PATH_LOGIN["mobile"]), status=503)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: USER, CONF_PASSWORD: PASSWORD}
    )
    assert result["errors"] == {"base": "cannot_connect"}


async def test_already_configured(hass, aioclient_mock, entry_factory):
    entry_factory()
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: USER.upper(), CONF_PASSWORD: PASSWORD}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth_with_2fa(hass, aioclient_mock, entry_factory):
    entry = entry_factory()
    mock_login_mfa(aioclient_mock)
    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    assert result["description_placeholders"]["username"] == USER
    with patch(SETUP, return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_PASSWORD: "parola-noua"}
        )
        assert result["step_id"] == "mfa"
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"code": "654321"}
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_PASSWORD] == "parola-noua"
    assert entry.data[CONF_TOKEN]["access_token"] == "acc-mfa"
    assert entry.data[CONF_CONTRACTS] == [DUO]


async def test_options(hass, entry_factory):
    entry = entry_factory()
    with patch(SETUP, return_value=True):
        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {CONF_UPDATE_HOURS: 12}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {CONF_UPDATE_HOURS: 12}
