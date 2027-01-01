"""Shared fixtures: a fake Myline account."""

from __future__ import annotations

import time
from typing import Any

import pytest
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.eon_myline.const import (
    API_BASE,
    CONF_CONTRACTS,
    CONF_TOKEN,
    DOMAIN,
    PATH_BALANCE,
    PATH_BALANCE_PROSUM,
    PATH_CONTRACT_DETAILS,
    PATH_CONTRACTS,
    PATH_GRAPHIC,
    PATH_INVOICES,
    PATH_LOGIN,
    PATH_METER_HISTORY,
    PATH_METER_INDEX,
    PATH_MFA_LOGIN,
    PATH_PAYMENTS,
    PATH_REFRESH,
)

USER = "test@example.com"
PASSWORD = "parola-de-test"
DUO = "009900000001"
GAS = "002100000002"
ELEC = "003100000003"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable custom integrations in every test."""
    return


def url(path: str) -> str:
    return f"{API_BASE}{path}"


def token_answer(access: str = "acc-1", refresh: str = "ref-1", expires: int = 3600) -> dict:
    return {
        "access_token": access,
        "refresh_token": refresh,
        "token_type": "Bearer",
        "expires_in": expires,
    }


MFA_ANSWER = {
    "code": "6054",
    "description": "mfa-uuid-1",
    "secondFactorType": "EMAIL",
    "secondFactorRecipient": "t***@example.com",
    "secondFactorValidity": 300,
}

CONTRACTS = [
    {
        "accountContract": DUO,
        "utilityType": "00",
        "isCollectiveContract": True,
        "consumptionPointAddress": {
            "street": {"streetType": {"label": "Str."}, "streetName": "Florilor"},
            "streetNumber": "5",
            "locality": {"localityName": "Cluj-Napoca"},
        },
    }
]
SUBCONTRACTS = [
    {"accountContract": GAS, "utilityType": "02"},
    {"accountContract": ELEC, "utilityType": "01"},
]
INVOICES = [
    {
        "invoiceNumber": "F1",
        "issuedValue": 250.5,
        "balanceValue": 250.5,
        "emissionDate": "01.12.2026",
        "maturityDate": "20.12.2026",
    },
    {
        "invoiceNumber": "F2",
        "issuedValue": 300,
        "balanceValue": 100,
        "emissionDate": "15.12.2026",
        "maturityDate": "15.01.2027",
    },
    {"invoiceNumber": "F0", "issuedValue": 80, "balanceValue": 0, "maturityDate": "01.11.2026"},
]
BALANCE = {"balance": 350.5, "refund": False}
GAS_INDEX = {
    "um": "m3",
    "indexDetails": {
        "devices": [
            {
                "deviceNumber": "G100",
                "indexes": [{"code": "R", "currentValue": 4321, "oldValue": 4200}],
            }
        ]
    },
    "readingPeriod": {"startDate": "2026-12-20", "endDate": "2026-12-31", "allowedReading": True},
}
ELEC_INDEX = {
    "um": "kWh",
    "indexDetails": {
        "devices": [
            {
                "deviceNumber": "E200",
                "indexes": [
                    {"code": "R", "currentValue": None, "oldValue": 15000},
                    {"code": "P", "currentValue": 9000, "oldValue": 8800},
                ],
            }
        ]
    },
    "readingPeriod": {"inPeriod": False, "allowedReading": True},
}
PAYMENTS_PAGE1 = {
    "list": [
        {"paymentDate": "2026-11-20", "value": 310.5, "paymentChannel": "Card"},
        {"paymentDate": "2026-12-18", "value": 250},
    ],
    "hasNext": True,
}
PAYMENTS_PAGE2 = {"list": [{"paymentDate": "2025-12-15", "value": 199.99}], "hasNext": False}
ELEC_HISTORY = {
    "history": [
        {
            "year": 2026,
            "meters": [
                {
                    "deviceNumber": "E200",
                    "indexes": [
                        {
                            "code": "R",
                            "readings": [
                                {"month": 10, "value": 14800, "readingType": "02"},
                                {"month": 11, "value": 15000, "readingType": "01"},
                            ],
                        },
                        {
                            "code": "P",
                            "readings": [
                                {"month": 10, "value": 8500, "readingType": "02"},
                                {"month": 11, "value": 8800, "readingType": "01"},
                            ],
                        },
                    ],
                }
            ],
        }
    ]
}
GRAPHIC = {
    "consumption": [
        {"year": 2026, "month": 10, "consumptionValue": 120, "consumptionValueDayValue": 3.9},
        {"year": 2026, "month": 11, "consumptionValue": 210, "consumptionValueDayValue": 7},
        {"year": 2026, "month": None, "consumptionValue": 999, "consumptionValueDayValue": 1},
    ]
}


ELEC_DETAILS = {
    "accountContract": ELEC,
    "supplierAndDistributionPrice": {
        "contractualPrice": 0.6891,
        "contractualPriceWithVat": "0,8338",
        "priceComponents": {
            "supplierPrice": 0.3501,
            "distributionPrice": 0.2890,
            "transportPrice": 0.0500,
        },
        "pcs": None,
    },
}


def mock_account(aioclient_mock, *, prosum: bool = True) -> None:
    """Register the data endpoints (login / refresh are set by each test)."""
    aioclient_mock.get(url(PATH_CONTRACTS) + f"?collectiveContract={DUO}", json=SUBCONTRACTS)
    aioclient_mock.get(url(PATH_CONTRACTS), json=CONTRACTS)
    aioclient_mock.get(url(PATH_INVOICES), json=INVOICES)
    aioclient_mock.get(url(PATH_BALANCE), json=BALANCE)
    if prosum:
        aioclient_mock.get(url(PATH_BALANCE_PROSUM), json={"balance": -42.1})
    else:
        aioclient_mock.get(url(PATH_BALANCE_PROSUM), status=404)
    aioclient_mock.get(url(PATH_METER_INDEX.format(contract=GAS)), json=GAS_INDEX)
    aioclient_mock.get(url(PATH_METER_INDEX.format(contract=ELEC)), json=ELEC_INDEX)
    aioclient_mock.get(url(PATH_GRAPHIC.format(contract=GAS)), json=GRAPHIC)
    aioclient_mock.get(url(PATH_GRAPHIC.format(contract=ELEC)), json={"consumption": []})
    aioclient_mock.get(url(PATH_METER_HISTORY.format(contract=GAS)), json={"history": []})
    aioclient_mock.get(url(PATH_METER_HISTORY.format(contract=ELEC)), json=ELEC_HISTORY)
    aioclient_mock.get(url(PATH_CONTRACT_DETAILS.format(contract=ELEC)), json=ELEC_DETAILS)
    aioclient_mock.get(url(PATH_CONTRACT_DETAILS.format(contract=GAS)), status=404)
    aioclient_mock.get(url(PATH_PAYMENTS) + f"?accountContract={DUO}&page=2", json=PAYMENTS_PAGE2)
    aioclient_mock.get(url(PATH_PAYMENTS), json=PAYMENTS_PAGE1)


def mock_login_ok(aioclient_mock) -> None:
    aioclient_mock.post(url(PATH_LOGIN["mobile"]), json=token_answer())


def mock_login_mfa(aioclient_mock) -> None:
    aioclient_mock.post(url(PATH_LOGIN["mobile"]), status=400, json=MFA_ANSWER)
    aioclient_mock.post(url(PATH_MFA_LOGIN["mobile"]), json=token_answer("acc-mfa", "ref-mfa"))


def mock_refresh(aioclient_mock, ok: bool = True) -> None:
    if ok:
        aioclient_mock.post(url(PATH_REFRESH["mobile"]), json=token_answer("acc-2", "ref-2"))
    else:
        aioclient_mock.post(url(PATH_REFRESH["mobile"]), status=401, json={"code": "401"})
        aioclient_mock.post(url(PATH_REFRESH["web"]), status=401, json={"code": "401"})


def stored_token(expires_in: float = 3000, mfa: bool = False) -> dict[str, Any]:
    return {
        "access_token": "acc-old",
        "refresh_token": "ref-old",
        "token_type": "Bearer",
        "expires_at": time.time() + expires_in,
        "flow": "mobile",
        "mfa": mfa,
    }


@pytest.fixture
def entry_factory(hass):
    def _make(token: dict | None = None, contracts: list[str] | None = None, options=None):
        entry = MockConfigEntry(
            domain=DOMAIN,
            unique_id=USER,
            title=f"E.ON ({USER})",
            data={
                CONF_USERNAME: USER,
                CONF_PASSWORD: PASSWORD,
                CONF_TOKEN: token if token is not None else stored_token(),
                CONF_CONTRACTS: contracts if contracts is not None else [DUO],
            },
            options=options or {},
        )
        entry.add_to_hass(hass)
        return entry

    return _make
