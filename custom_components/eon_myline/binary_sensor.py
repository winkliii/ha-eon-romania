"""Binary sensors: self-reading window open, something to pay."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import EonConfigEntry, EonCoordinator
from .entity import EonEntity
from .parse import KIND_COLLECTIVE, KIND_GAS, next_due_date, reading_open, reading_window

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: EonConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    entities: list[BinarySensorEntity] = []
    for code, data in (coordinator.data or {}).items():
        entities.append(OverdueSensor(coordinator, code))
        collective = data.kind == KIND_COLLECTIVE
        for meter_code, meter in data.meters.items():
            suffix = ("gas" if meter.kind == KIND_GAS else "electricity") if collective else None
            entities.append(ReadingWindowSensor(coordinator, code, meter_code, suffix))
    async_add_entities(entities)


class OverdueSensor(EonEntity, BinarySensorEntity):
    """On when an unpaid invoice is past its due date."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator: EonCoordinator, contract: str) -> None:
        super().__init__(coordinator, contract, "overdue")

    @property
    def is_on(self) -> bool | None:
        data = self.contract_data
        if data is None:
            return None
        due = next_due_date(data.invoices)
        return bool(due and due < dt_util.now().date())


class ReadingWindowSensor(EonEntity, BinarySensorEntity):
    """On while E.ON accepts the self-reading (autocitire) of the meter."""

    def __init__(
        self, coordinator: EonCoordinator, contract: str, meter: str, suffix: str | None
    ) -> None:
        key = f"reading_window_{suffix}" if suffix else "reading_window"
        super().__init__(coordinator, contract, key, meter)

    def _window(self) -> dict[str, Any]:
        meter = self.meter_data
        return reading_window(meter.meter) if meter else {}

    @property
    def is_on(self) -> bool | None:
        meter = self.meter_data
        if meter is None:
            return None
        return reading_open(self._window(), dt_util.now().date())

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        window = self._window()
        if not window:
            return None
        return {
            "start": window["start"].isoformat() if window.get("start") else None,
            "end": window["end"].isoformat() if window.get("end") else None,
            "allowed": window.get("allowed"),
            "smart_meter": window.get("smart_meter"),
        }
