"""Data update coordinator for E.ON Myline."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    EonApiError,
    EonClient,
    EonConnectionError,
    EonError,
    EonMfaRequired,
    EonReauthRequired,
)
from .const import (
    CONF_CONTRACTS,
    CONF_UPDATE_HOURS,
    DEFAULT_UPDATE_HOURS,
    DOMAIN,
    PAYMENT_PAGES,
)
from .history import async_import_history
from .parse import KIND_COLLECTIVE, KIND_GAS, contract_address, contract_kind, meter_unit

_LOGGER = logging.getLogger(__name__)


@dataclass
class MeterData:
    """One meter point (a gas or electricity contract)."""

    code: str
    kind: str
    unit: str
    info: dict[str, Any] = field(default_factory=dict)
    meter: dict[str, Any] = field(default_factory=dict)
    graphic: dict[str, Any] = field(default_factory=dict)
    history: dict[str, Any] = field(default_factory=dict)
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class ContractData:
    """One selected contract (the 'cod de încasare' on the invoice)."""

    code: str
    kind: str
    address: str
    info: dict[str, Any] = field(default_factory=dict)
    invoices: list[dict[str, Any]] = field(default_factory=list)
    balance: dict[str, Any] = field(default_factory=dict)
    prosum: dict[str, Any] = field(default_factory=dict)
    payments: list[dict[str, Any]] = field(default_factory=list)
    meters: dict[str, MeterData] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


type EonConfigEntry = ConfigEntry[EonCoordinator]


class EonCoordinator(DataUpdateCoordinator[dict[str, ContractData]]):
    """Fetch all selected contracts in one go."""

    config_entry: EonConfigEntry

    def __init__(self, hass: HomeAssistant, entry: EonConfigEntry, client: EonClient) -> None:
        hours = int(entry.options.get(CONF_UPDATE_HOURS, DEFAULT_UPDATE_HOURS))
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(hours=hours),
        )
        self.client = client
        self.options_snapshot = dict(entry.options)
        self._contracts: list[dict[str, Any]] | None = None

    async def _async_update_data(self) -> dict[str, ContractData]:
        try:
            return await self._fetch()
        except (EonReauthRequired, EonMfaRequired) as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except EonConnectionError as err:
            raise UpdateFailed(f"E.ON Myline unreachable: {err}") from err
        except EonError as err:
            raise UpdateFailed(f"E.ON Myline error: {err}") from err

    async def _fetch(self) -> dict[str, ContractData]:
        wanted = list(self.config_entry.data.get(CONF_CONTRACTS) or [])
        if self._contracts is None or self.data is None:
            self._contracts = await self.client.contracts()
        by_code = {str(c["accountContract"]): c for c in self._contracts}
        if not wanted:
            wanted = list(by_code)

        previous = self.data or {}
        result: dict[str, ContractData] = {}
        for code in wanted:
            info = by_code.get(code, {"accountContract": code})
            result[code] = await self._fetch_contract(code, info, previous.get(code))
        await async_import_history(self.hass, result)
        return result

    async def _part(self, data: ContractData, name: str, call, fallback, quiet: bool = False):
        """One endpoint; on a server error keep the previous value."""
        try:
            return await call
        except (EonApiError, EonConnectionError) as err:
            _LOGGER.debug("%s %s failed: %s", data.code, name, err)
            if not quiet:
                data.errors.append(f"{name}: {err}")
            return fallback

    async def _fetch_contract(
        self, code: str, info: dict[str, Any], old: ContractData | None
    ) -> ContractData:
        kind = contract_kind(info)
        data = ContractData(code=code, kind=kind, address=contract_address(info), info=info)
        c = self.client
        data.invoices = await self._part(
            data, "invoices", c.invoices_unpaid(code), old.invoices if old else []
        )
        data.balance = await self._part(
            data, "balance", c.invoice_balance(code), old.balance if old else {}
        )
        data.payments = await self._part(
            data,
            "payments",
            c.payments(code, PAYMENT_PAGES),
            old.payments if old else [],
            True,
        )
        if kind != KIND_GAS:
            # Only prosumers have it; an error here just means "not a prosumer".
            data.prosum = await self._part(
                data, "prosum", c.invoice_balance_prosum(code), old.prosum if old else {}, True
            )

        if kind == KIND_COLLECTIVE:
            subs = await self._part(
                data,
                "subcontracts",
                c.contracts(collective=code),
                [m.info for m in old.meters.values()] if old else [],
            )
        else:
            subs = [info]
        for sub in subs:
            sub_code = str(sub.get("accountContract") or code)
            sub_kind = contract_kind(sub)
            prev = old.meters.get(sub_code) if old else None
            meter = await self._part(
                data, f"meter {sub_code}", c.meter_index(sub_code), prev.meter if prev else {}
            )
            graphic = await self._part(
                data,
                f"consumption {sub_code}",
                c.graphic_consumption(sub_code),
                prev.graphic if prev else {},
            )
            history = await self._part(
                data,
                f"history {sub_code}",
                c.meter_history(sub_code),
                prev.history if prev else {},
                True,
            )
            details = await self._part(
                data,
                f"details {sub_code}",
                c.contract_details(sub_code),
                prev.details if prev else {},
                True,
            )
            data.meters[sub_code] = MeterData(
                code=sub_code,
                kind=sub_kind,
                unit=meter_unit(meter, sub_kind),
                info=sub,
                meter=meter,
                graphic=graphic,
                history=history,
                details=details,
            )

        if old is None and data.errors and len(data.errors) >= 2 + len(subs) * 2:
            # Nothing at all came back the first time: let HA retry the setup.
            raise EonConnectionError("; ".join(data.errors))
        return data
