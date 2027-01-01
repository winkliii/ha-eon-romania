"""Sensors: what to pay, due date, balance, meter index, monthly consumption."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfEnergy, UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import ContractData, EonConfigEntry, EonCoordinator, MeterData
from .entity import EonEntity
from .parse import (
    KIND_COLLECTIVE,
    KIND_GAS,
    balance_value,
    contract_price,
    invoice_summary,
    invoices_due,
    meter_registers,
    monthly_consumption,
    next_due_date,
    payment_list,
    reading_history,
    total_due,
)

PARALLEL_UPDATES = 0
CURRENCY = "RON"


@dataclass(frozen=True, kw_only=True)
class ContractSensorDescription(SensorEntityDescription):
    """A sensor computed from the contract data."""

    value: Callable[[ContractData], Any]
    attrs: Callable[[ContractData], dict[str, Any]] | None = None
    exists: Callable[[ContractData], bool] = lambda _: True


def _days_until(data: ContractData) -> int | None:
    due = next_due_date(data.invoices)
    return (due - dt_util.now().date()).days if due else None


def _last_payment(data: ContractData, field: str) -> Any:
    payments = payment_list(data.payments)
    return payments[0][field] if payments else None


def _payment_attrs(data: ContractData) -> dict[str, Any]:
    payments = payment_list(data.payments)
    year = dt_util.now().year
    return {
        "paid_this_year": round(sum(p["value"] for p in payments if p["date"].year == year), 2),
        "payments": [
            {
                "date": p["date"].isoformat(),
                "value": p["value"],
                **({"channel": p["channel"]} if p["channel"] else {}),
                **({"document": p["document"]} if p["document"] else {}),
            }
            for p in payments[:24]
        ],
    }


CONTRACT_SENSORS: tuple[ContractSensorDescription, ...] = (
    ContractSensorDescription(
        key="total_due",
        translation_key="total_due",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY,
        suggested_display_precision=2,
        value=lambda d: total_due(d.invoices),
        attrs=lambda d: {"invoices": [invoice_summary(i) for i in invoices_due(d.invoices)]},
    ),
    ContractSensorDescription(
        key="unpaid_invoices",
        translation_key="unpaid_invoices",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda d: len(invoices_due(d.invoices)),
    ),
    ContractSensorDescription(
        key="next_due_date",
        translation_key="next_due_date",
        device_class=SensorDeviceClass.DATE,
        value=lambda d: next_due_date(d.invoices),
    ),
    ContractSensorDescription(
        key="days_until_due",
        translation_key="days_until_due",
        native_unit_of_measurement="d",
        value=_days_until,
    ),
    ContractSensorDescription(
        key="balance",
        translation_key="balance",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY,
        suggested_display_precision=2,
        value=lambda d: balance_value(d.balance),
        attrs=lambda d: {k: v for k, v in d.balance.items() if not isinstance(v, dict | list)},
    ),
    ContractSensorDescription(
        key="prosumer_balance",
        translation_key="prosumer_balance",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY,
        suggested_display_precision=2,
        value=lambda d: balance_value(d.prosum),
        attrs=lambda d: {k: v for k, v in d.prosum.items() if not isinstance(v, dict | list)},
        exists=lambda d: balance_value(d.prosum) is not None,
    ),
    ContractSensorDescription(
        key="last_payment",
        translation_key="last_payment",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY,
        suggested_display_precision=2,
        value=lambda d: _last_payment(d, "value"),
        attrs=lambda d: _payment_attrs(d),
        exists=lambda d: bool(payment_list(d.payments)),
    ),
    ContractSensorDescription(
        key="last_payment_date",
        translation_key="last_payment_date",
        device_class=SensorDeviceClass.DATE,
        value=lambda d: _last_payment(d, "date"),
        exists=lambda d: bool(payment_list(d.payments)),
    ),
    ContractSensorDescription(
        key="last_update_problems",
        translation_key="last_update_problems",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value=lambda d: len(d.errors),
        attrs=lambda d: {"problems": d.errors},
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: EonConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Create the sensors of every selected contract."""
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = []
    for code, data in (coordinator.data or {}).items():
        entities.extend(
            ContractSensor(coordinator, code, desc)
            for desc in CONTRACT_SENSORS
            if desc.exists(data)
        )
        collective = data.kind == KIND_COLLECTIVE
        for meter_code, meter in data.meters.items():
            suffix = ("gas" if meter.kind == KIND_GAS else "electricity") if collective else None
            registers = meter_registers(meter.meter)
            devices = sorted({r["device"] for r in registers}) or [""]
            for device in devices:
                entities.append(
                    MeterIndexSensor(coordinator, code, meter_code, device, False, suffix)
                )
                if any(r["device"] == device and r["delivered"] for r in registers):
                    entities.append(
                        MeterIndexSensor(coordinator, code, meter_code, device, True, suffix)
                    )
            entities.append(ConsumptionSensor(coordinator, code, meter_code, suffix))
            if contract_price(meter.details):
                entities.append(PriceSensor(coordinator, code, meter_code, suffix))
    async_add_entities(entities)


class ContractSensor(EonEntity, SensorEntity):
    """Value from the contract's invoices / balance."""

    entity_description: ContractSensorDescription

    def __init__(
        self, coordinator: EonCoordinator, contract: str, description: ContractSensorDescription
    ) -> None:
        super().__init__(coordinator, contract, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        data = self.contract_data
        return self.entity_description.value(data) if data else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        data = self.contract_data
        if not data or self.entity_description.attrs is None:
            return None
        return self.entity_description.attrs(data)


def _key(base: str, suffix: str | None) -> str:
    return f"{base}_{suffix}" if suffix else base


class _MeterSensor(EonEntity, SensorEntity):
    def __init__(self, coordinator: EonCoordinator, contract: str, meter: str, key: str) -> None:
        super().__init__(coordinator, contract, key, meter)

    @property
    def _gas(self) -> bool:
        meter: MeterData | None = self.meter_data
        return bool(meter and meter.unit == "m3")

    @property
    def native_unit_of_measurement(self) -> str:
        return UnitOfVolume.CUBIC_METERS if self._gas else UnitOfEnergy.KILO_WATT_HOUR


class MeterIndexSensor(_MeterSensor):
    """Last index of a meter register (usable in the Energy dashboard)."""

    _attr_state_class = SensorStateClass.TOTAL_INCREASING

    def __init__(
        self,
        coordinator: EonCoordinator,
        contract: str,
        meter: str,
        device: str,
        delivered: bool,
        suffix: str | None,
    ) -> None:
        key = _key("delivered_index" if delivered else "meter_index", suffix)
        super().__init__(coordinator, contract, meter, key)
        self._device = device
        self._delivered = delivered
        self._attr_unique_id = f"{contract}_{meter}_{device or 'meter'}_{key}"

    @property
    def device_class(self) -> SensorDeviceClass:
        if self._gas and not self._delivered:
            return SensorDeviceClass.GAS
        return SensorDeviceClass.ENERGY

    def _register(self) -> dict[str, Any] | None:
        meter = self.meter_data
        if meter is None:
            return None
        for reg in meter_registers(meter.meter):
            if reg["device"] == self._device and reg["delivered"] == self._delivered:
                return reg
        return None

    @property
    def native_value(self) -> float | None:
        reg = self._register()
        return reg["value"] if reg else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        reg = self._register()
        if not reg:
            return None
        attrs: dict[str, Any] = {
            "meter_number": reg["device"],
            "register": reg["code"],
            "previous_index": reg["old_value"],
            "min_accepted": reg["min_value"],
            "max_accepted": reg["max_value"],
            "contract": self._meter,
        }
        readings = self._readings(reg["code"])
        if readings:
            last = readings[-1]
            attrs["last_reading_month"] = f"{last['year']}-{last['month']:02d}"
            attrs["last_reading_type"] = last["type"]
            attrs["readings"] = {
                f"{r['year']}-{r['month']:02d}": (
                    r["value"] if not r["type"] else f"{r['value']:g} ({r['type']})"
                )
                for r in readings[-36:]
            }
        return attrs

    def _readings(self, code: str) -> list[dict[str, Any]]:
        meter = self.meter_data
        if meter is None:
            return []
        return [
            r
            for r in reading_history(meter.history)
            if r["delivered"] == self._delivered
            and (not r["device"] or r["device"] == self._device)
            and (not code or not r["code"] or r["code"] == code)
        ]


class ConsumptionSensor(_MeterSensor):
    """Consumption of the last invoiced month (history in the attributes)."""

    def __init__(
        self, coordinator: EonCoordinator, contract: str, meter: str, suffix: str | None
    ) -> None:
        super().__init__(coordinator, contract, meter, _key("last_month_consumption", suffix))

    def _months(self) -> list[dict[str, Any]]:
        meter = self.meter_data
        return monthly_consumption(meter.graphic) if meter else []

    @property
    def native_value(self) -> float | None:
        months = self._months()
        return months[-1]["value"] if months else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        months = self._months()
        if not months:
            return None
        last = months[-1]
        return {
            "month": date(last["year"], last["month"], 1).isoformat()[:7],
            "per_day": last["per_day"],
            "history": {f"{m['year']}-{m['month']:02d}": m["value"] for m in months[-24:]},
        }


class PriceSensor(_MeterSensor):
    """Contractual price per kWh with VAT (for the Energy dashboard), parts in the attributes."""

    _attr_suggested_display_precision = 4

    def __init__(
        self, coordinator: EonCoordinator, contract: str, meter: str, suffix: str | None
    ) -> None:
        super().__init__(coordinator, contract, meter, _key("price", suffix))

    def _price(self) -> dict[str, float] | None:
        meter = self.meter_data
        return contract_price(meter.details) if meter else None

    @property
    def native_unit_of_measurement(self) -> str:
        # E.ON bills in lei whatever the currency set in Home Assistant.
        return f"RON/{UnitOfEnergy.KILO_WATT_HOUR}"

    @property
    def native_value(self) -> float | None:
        price = self._price()
        if not price:
            return None
        return price.get("with_vat", price.get("without_vat"))

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        price = self._price()
        if not price:
            return None
        return {k: v for k, v in price.items() if k != "with_vat"}
