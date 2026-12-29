"""Monthly history written into Home Assistant's statistics."""

from __future__ import annotations

from datetime import UTC

import pytest
from homeassistant.components.recorder.statistics import statistics_during_period
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.eon_myline import history
from custom_components.eon_myline.coordinator import ContractData, MeterData

from .conftest import ELEC_HISTORY, GRAPHIC


def test_rows():
    months = [{"year": 2026, "month": 10, "value": 120}, {"year": 2026, "month": 11, "value": 210}]
    rows = history.consumption_rows(months, 1000)
    assert [r["sum"] for r in rows] == [1120, 1330]
    assert history.statistic_id("0021X", "consumption") == "eon_myline:0021x_consumption"
    readings = [
        {"year": 2026, "month": 9, "value": 500},
        {"year": 2026, "month": 10, "value": 450},  # wrong reading, skipped
        {"year": 2026, "month": 11, "value": 600},
    ]
    assert [r["sum"] for r in history.returned_rows(readings)] == [500, 600]


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(recorder_mock, enable_custom_integrations):
    """The recorder has to start before hass in this module."""
    return


@pytest.fixture
def contracts():
    gas = MeterData(code="G1", kind="02", unit="m3", graphic=GRAPHIC)
    elec = MeterData(code="E1", kind="01", unit="kWh", history=ELEC_HISTORY)
    return {"C": ContractData(code="C", kind="00", address="", meters={"G1": gas, "E1": elec})}


async def test_import(recorder_mock, hass, contracts):
    await hass.config.async_set_time_zone("Europe/Bucharest")
    await history.async_import_history(hass, contracts)
    await async_wait_recording_done(hass)

    def read():
        from datetime import datetime

        return statistics_during_period(
            hass,
            datetime(2026, 1, 1, tzinfo=UTC),
            None,
            {"eon_myline:g1_consumption", "eon_myline:e1_e200_returned"},
            "hour",
            None,
            {"state", "sum"},
        )

    stats = await recorder_mock.async_add_executor_job(read)
    assert [r["sum"] for r in stats["eon_myline:g1_consumption"]] == [120, 330]
    assert [r["sum"] for r in stats["eon_myline:e1_e200_returned"]] == [8500, 8800]

    # A newer window continues the sum from what is already stored.
    contracts["C"].meters["G1"].graphic = {
        "consumption": [
            {"year": 2026, "month": 11, "consumptionValue": 210},
            {"year": 2026, "month": 12, "consumptionValue": 300},
        ]
    }
    await history.async_import_history(hass, contracts)
    await async_wait_recording_done(hass)
    stats = await recorder_mock.async_add_executor_job(read)
    assert [r["sum"] for r in stats["eon_myline:g1_consumption"]] == [120, 330, 630]
