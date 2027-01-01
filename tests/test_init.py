"""Setup, sensors, session kept across restarts, reauth when needed."""

from __future__ import annotations

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.eon_myline.const import (
    CONF_TOKEN,
    CONF_UPDATE_HOURS,
    DOMAIN,
    PATH_BALANCE,
    PATH_LOGIN,
)

from .conftest import (
    DUO,
    ELEC,
    GAS,
    mock_account,
    mock_refresh,
    stored_token,
    url,
)


def _id(hass, unique_id, platform="sensor"):
    return er.async_get(hass).async_get_entity_id(platform, DOMAIN, unique_id)


async def _setup(hass, entry):
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_sensors(hass, aioclient_mock, entry_factory, freezer: FrozenDateTimeFactory):
    freezer.move_to("2026-12-25 10:00:00+02:00")
    mock_account(aioclient_mock)
    entry = entry_factory()
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED

    def state(uid, platform="sensor"):
        return hass.states.get(_id(hass, uid, platform))

    total = state(f"{DUO}_total_due")
    assert float(total.state) == 350.5 and total.attributes["unit_of_measurement"] == "RON"
    assert [i["number"] for i in total.attributes["invoices"]] == ["F1", "F2"]
    assert state(f"{DUO}_unpaid_invoices").state == "2"
    assert state(f"{DUO}_next_due_date").state == "2026-12-20"
    assert state(f"{DUO}_days_until_due").state == "-5"
    assert state(f"{DUO}_overdue", "binary_sensor").state == "on"
    assert float(state(f"{DUO}_balance").state) == 350.5
    assert float(state(f"{DUO}_prosumer_balance").state) == -42.1

    gas = state(f"{DUO}_{GAS}_G100_meter_index_gas")
    assert float(gas.state) == 4321
    assert gas.attributes["device_class"] == "gas"
    assert gas.attributes["unit_of_measurement"] == "m³"
    assert gas.attributes["state_class"] == "total_increasing"
    elec = state(f"{DUO}_{ELEC}_E200_meter_index_electricity")
    assert float(elec.state) == 15000 and elec.attributes["unit_of_measurement"] == "kWh"
    delivered = state(f"{DUO}_{ELEC}_E200_delivered_index_electricity")
    assert float(delivered.state) == 9000
    cons = state(f"{DUO}_{GAS}_last_month_consumption_gas")
    assert float(cons.state) == 210 and cons.attributes["month"] == "2026-11"
    assert state(f"{DUO}_{GAS}_reading_window_gas", "binary_sensor").state == "on"
    assert state(f"{DUO}_{ELEC}_reading_window_electricity", "binary_sensor").state == "off"
    pay = state(f"{DUO}_last_payment")
    assert float(pay.state) == 250
    assert [p["date"] for p in pay.attributes["payments"]] == [
        "2026-12-18",
        "2026-11-20",
        "2025-12-15",
    ]
    assert pay.attributes["paid_this_year"] == 560.5
    assert pay.attributes["payments"][1]["channel"] == "Card"
    assert state(f"{DUO}_last_payment_date").state == "2026-12-18"
    assert elec.attributes["readings"] == {
        "2026-10": "14800 (self)",
        "2026-11": "15000 (distributor)",
    }
    assert elec.attributes["last_reading_type"] == "distributor"
    assert delivered.attributes["readings"]["2026-11"] == "8800 (distributor)"
    price = state(f"{DUO}_{ELEC}_price_electricity")
    assert float(price.state) == 0.8338
    assert price.attributes["unit_of_measurement"] == "RON/kWh"
    assert price.attributes["without_vat"] == 0.6891
    assert price.attributes["distribution"] == 0.289
    # no price from E.ON for gas: no sensor
    assert _id(hass, f"{DUO}_{GAS}_price_gas", "sensor") is None
    # no login at all: the stored session was still valid
    assert not [c for c in aioclient_mock.mock_calls if "userauth" in str(c[1])]


async def test_no_prosumer_sensor_without_prosumer_balance(hass, aioclient_mock, entry_factory):
    mock_account(aioclient_mock, prosum=False)
    entry = entry_factory()
    await _setup(hass, entry)
    assert _id(hass, f"{DUO}_prosumer_balance") is None


async def test_session_refreshed_and_saved(hass, aioclient_mock, entry_factory):
    """A stored token near its end is refreshed (no login) and the new one is saved."""
    mock_account(aioclient_mock)
    mock_refresh(aioclient_mock)
    entry = entry_factory(token=stored_token(expires_in=60, mfa=True))
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert entry.data[CONF_TOKEN]["access_token"] == "acc-2"
    assert entry.data[CONF_TOKEN]["refresh_token"] == "ref-2"
    assert entry.data[CONF_TOKEN]["mfa"] is True
    assert not [c for c in aioclient_mock.mock_calls if str(c[1]) == url(PATH_LOGIN["mobile"])]


async def test_expired_2fa_session_starts_reauth(hass, aioclient_mock, entry_factory):
    mock_refresh(aioclient_mock, ok=False)
    entry = entry_factory(token=stored_token(expires_in=-100, mfa=True))
    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress()
    assert [f["context"]["source"] for f in flows] == ["reauth"]
    # no background login that would e-mail a useless code
    assert not [c for c in aioclient_mock.mock_calls if str(c[1]) == url(PATH_LOGIN["mobile"])]


async def test_server_down_retries_setup(hass, aioclient_mock, entry_factory):
    aioclient_mock.get(url("/partners/v2/account-contracts/list"), status=503)
    entry = entry_factory()
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_partial_failure_keeps_old_value(
    hass, aioclient_mock, entry_factory, freezer: FrozenDateTimeFactory
):
    mock_account(aioclient_mock)
    entry = entry_factory()
    await _setup(hass, entry)
    uid = _id(hass, f"{DUO}_balance")
    assert float(hass.states.get(uid).state) == 350.5

    # balance endpoint breaks, everything else keeps working
    aioclient_mock._mocks = [m for m in aioclient_mock._mocks if url(PATH_BALANCE) != str(m._url)]
    aioclient_mock.get(url(PATH_BALANCE), status=500)
    mock_account(aioclient_mock)
    mock_refresh(aioclient_mock)  # 7 h later the stored token has expired

    async def no_wait(_):
        return None

    entry.runtime_data.client._sleep = no_wait  # retries back off; time is frozen here
    freezer.tick(timedelta(hours=7))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert float(hass.states.get(uid).state) == 350.5
    assert entry.runtime_data.data[DUO].errors


async def test_token_save_does_not_reload_but_options_do(hass, aioclient_mock, entry_factory):
    mock_account(aioclient_mock)
    entry = entry_factory()
    await _setup(hass, entry)
    coordinator = entry.runtime_data
    hass.config_entries.async_update_entry(entry, data={**entry.data, CONF_TOKEN: stored_token()})
    await hass.async_block_till_done()
    assert entry.runtime_data is coordinator
    hass.config_entries.async_update_entry(entry, options={CONF_UPDATE_HOURS: 3})
    await hass.async_block_till_done()
    assert entry.runtime_data is not coordinator
    assert entry.runtime_data.update_interval == timedelta(hours=3)


async def test_unload(hass, aioclient_mock, entry_factory):
    mock_account(aioclient_mock)
    entry = entry_factory()
    await _setup(hass, entry)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_diagnostics_redacts(hass, aioclient_mock, entry_factory):
    from custom_components.eon_myline.diagnostics import async_get_config_entry_diagnostics

    mock_account(aioclient_mock)
    entry = entry_factory()
    await _setup(hass, entry)
    diag = await async_get_config_entry_diagnostics(hass, entry)
    text = str(diag)
    assert "parola-de-test" not in text and "acc-old" not in text and "ref-old" not in text
    assert "Florilor" not in text
    assert diag["session"]["has_refresh_token"] is True


async def test_history_skipped_without_recorder(hass):
    from custom_components.eon_myline.coordinator import ContractData, MeterData
    from custom_components.eon_myline.history import async_import_history

    from .conftest import GRAPHIC

    meter = MeterData(code="G1", kind="02", unit="m3", graphic=GRAPHIC)
    await async_import_history(
        hass, {"C": ContractData(code="C", kind="02", address="", meters={"G1": meter})}
    )
