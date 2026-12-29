"""Monthly history from E.ON Myline written into Home Assistant's long-term statistics.

Home Assistant only records what a sensor shows from the day it exists. E.ON keeps
24 months of invoiced consumption and the meter readings of several years, so they
are imported as external statistics: they show in the Energy dashboard and in
statistics graphs for the past, not only from today.

* ``eon_myline:<contract>_consumption`` - invoiced consumption of each month (m³ or kWh).
* ``eon_myline:<contract>_<meter>_returned`` - energy delivered to the grid by a
  prosumer meter, from the monthly index readings.

A month's value is stored at the first hour of the month, because E.ON only knows
whole months.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.const import UnitOfEnergy, UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .parse import monthly_consumption, reading_history

if TYPE_CHECKING:
    from .coordinator import ContractData

_LOGGER = logging.getLogger(__name__)

_IMPORTED = f"{DOMAIN}_imported_statistics"


def statistic_id(*parts: str) -> str:
    """eon_myline:<lowercase parts joined by _>, only characters HA accepts."""
    name = "_".join(p for p in parts if p)
    return f"{DOMAIN}:" + re.sub(r"[^a-z0-9_]", "_", name.lower())


def month_start(year: int, month: int) -> datetime:
    """First hour of a month in Home Assistant's time zone, as UTC."""
    local = datetime(year, month, 1, tzinfo=dt_util.get_default_time_zone())
    return dt_util.as_utc(local)


def consumption_rows(months: list[dict[str, Any]], base: float) -> list[dict[str, Any]]:
    """Statistic rows (start, state, sum) with the sum continuing from base."""
    rows = []
    total = base
    for m in months:
        total += m["value"]
        rows.append(
            {
                "start": month_start(m["year"], m["month"]),
                "state": m["value"],
                "sum": round(total, 3),
            }
        )
    return rows


def returned_rows(readings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Statistic rows from delivered-energy index readings (the index is the sum)."""
    by_month: dict[tuple[int, int], float] = {}
    for r in readings:
        by_month[(r["year"], r["month"])] = r["value"]
    rows = []
    last: float | None = None
    for (year, month), value in sorted(by_month.items()):
        if last is not None and value < last:
            # A meter swap or a wrong reading: skip it rather than show a negative month.
            continue
        rows.append({"start": month_start(year, month), "state": value, "sum": value})
        last = value
    return rows


async def _sum_before(hass: HomeAssistant, stat_id: str, before: datetime) -> float:
    """Sum of the last row already stored before ``before`` (0 if none)."""
    from homeassistant.components.recorder import get_instance
    from homeassistant.components.recorder.statistics import statistics_during_period

    stats = await get_instance(hass).async_add_executor_job(
        statistics_during_period,
        hass,
        before - timedelta(days=70),
        before,
        {stat_id},
        "hour",
        None,
        {"sum"},
    )
    rows = stats.get(stat_id) or []
    if rows and rows[-1].get("sum") is not None:
        return float(rows[-1]["sum"])
    return 0.0


def _add(hass: HomeAssistant, stat_id: str, name: str, gas: bool, rows: list) -> None:
    from homeassistant.components.recorder.models import StatisticMeanType
    from homeassistant.components.recorder.statistics import async_add_external_statistics

    metadata = {
        "mean_type": StatisticMeanType.NONE,
        "has_sum": True,
        "name": name,
        "source": DOMAIN,
        "statistic_id": stat_id,
        "unit_class": "volume" if gas else "energy",
        "unit_of_measurement": UnitOfVolume.CUBIC_METERS if gas else UnitOfEnergy.KILO_WATT_HOUR,
    }
    async_add_external_statistics(hass, metadata, rows)


async def async_import_history(hass: HomeAssistant, contracts: dict[str, ContractData]) -> None:
    """Write the monthly history of every meter; never fails the update."""
    if "recorder" not in hass.config.components:
        return
    done: dict[str, Any] = hass.data.setdefault(_IMPORTED, {})
    for contract in contracts.values():
        for meter in contract.meters.values():
            gas = meter.unit == "m3"
            what = "gaz" if gas else "curent"
            try:
                months = monthly_consumption(meter.graphic)
                if months:
                    stat_id = statistic_id(meter.code, "consumption")
                    key = tuple((m["year"], m["month"], m["value"]) for m in months)
                    if done.get(stat_id) != key:
                        first = month_start(months[0]["year"], months[0]["month"])
                        base = await _sum_before(hass, stat_id, first)
                        _add(
                            hass,
                            stat_id,
                            f"E.ON {meter.code} consum {what}",
                            gas,
                            consumption_rows(months, base),
                        )
                        done[stat_id] = key

                delivered = [r for r in reading_history(meter.history) if r["delivered"]]
                for device in sorted({r["device"] for r in delivered}):
                    rows = returned_rows([r for r in delivered if r["device"] == device])
                    if not rows:
                        continue
                    stat_id = statistic_id(meter.code, device, "returned")
                    key = tuple((r["start"], r["sum"]) for r in rows)
                    if done.get(stat_id) == key:
                        continue
                    _add(
                        hass,
                        stat_id,
                        f"E.ON {meter.code} energie livrată {device}".strip(),
                        False,
                        rows,
                    )
                    done[stat_id] = key
            except Exception:  # noqa: BLE001 - history must never break the sensors
                _LOGGER.exception("Could not import the history of %s", meter.code)
