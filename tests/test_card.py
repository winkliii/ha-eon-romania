"""The dashboard card: served by the integration and able to find its entities alone."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from custom_components.eon_myline.frontend import CARD_URL, CARD_VERSION, STATIC_URL

from .conftest import mock_account

CARD = Path(__file__).parent.parent / "custom_components/eon_myline/www/eon-myline-card.js"


async def test_card_is_served(hass, hass_client, aioclient_mock, entry_factory):
    mock_account(aioclient_mock)
    entry = entry_factory()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL

    assert CARD_URL in hass.data[DATA_EXTRA_MODULE_URL].urls
    client = await hass_client()
    resp = await client.get(f"{STATIC_URL}/eon-myline-card.js")
    assert resp.status == 200
    assert "eon-myline-card" in await resp.text()


def test_card_version_matches_manifest():
    manifest = json.loads((CARD.parent.parent / "manifest.json").read_text())
    assert CARD_VERSION == manifest["version"]
    assert f'EMC_VERSION = "{CARD_VERSION}"' in CARD.read_text()


FIND = """
global.HTMLElement = class {}; global.customElements = {get: () => true, define() {}};
global.window = {customCards: []};
const {emcFindEntities} = require(process.argv[1]);
const ent = (id, tk, dev = "d1") => [id, {entity_id: id, platform: "eon_myline", translation_key: tk, device_id: dev}];
const hass = JSON.parse(process.argv[2]);
hass.entities = Object.fromEntries(hass.entities.map(e => ent(...e)));
console.log(JSON.stringify(emcFindEntities(hass, process.argv[3] || undefined)));
"""


def _find(entities, states=None, devices=None, contract=""):
    hass = {"entities": entities, "states": states or {}, "devices": devices or {}}
    out = subprocess.run(
        ["node", "-e", FIND, str(CARD), json.dumps(hass), contract],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(out.stdout)


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_card_finds_duo_entities_whatever_their_ids():
    found = _find(
        [
            ["sensor.anything_1", "total_due"],
            ["sensor.anything_2", "meter_index_gas"],
            ["sensor.anything_3", "last_month_consumption_gas"],
            ["sensor.anything_4", "meter_index_electricity"],
            ["sensor.anything_5", "delivered_index_electricity"],
            ["binary_sensor.x", "reading_window_electricity"],
            ["sensor.other_contract", "total_due", "d2"],
        ]
    )
    assert found["total"] == "sensor.anything_1"
    assert found["gas"]["meter_index"] == "sensor.anything_2"
    assert found["electricity"]["delivered_index"] == "sensor.anything_5"
    assert found["electricity"]["reading_window"] == "binary_sensor.x"


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_card_gas_only_contract_and_contract_choice():
    found = _find(
        [
            ["sensor.a", "total_due"],
            ["sensor.b", "meter_index"],
            ["sensor.c", "last_month_consumption"],
            ["sensor.z", "total_due", "d2"],
        ],
        states={"sensor.b": {"attributes": {"unit_of_measurement": "m³"}}},
    )
    assert found["gas"]["meter_index"] == "sensor.b"
    assert found["electricity"] is None
    chosen = _find(
        [["sensor.a", "total_due"], ["sensor.z", "total_due", "d2"]],
        devices={"d2": {"name": "E.ON 0021999", "identifiers": [["eon_myline", "0021999"]]}},
        contract="0021999",
    )
    assert chosen["total"] == "sensor.z"
