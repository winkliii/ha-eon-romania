"""Base entity."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import ATTRIBUTION, DOMAIN, MANUFACTURER
from .coordinator import ContractData, EonCoordinator, MeterData
from .parse import KIND_COLLECTIVE, KIND_GAS

_MODEL = {KIND_GAS: "Gaz natural", KIND_COLLECTIVE: "Gaz + energie electrică"}


class EonEntity(CoordinatorEntity[EonCoordinator]):
    """An entity of one contract (one device per contract)."""

    _attr_has_entity_name = True
    _attr_attribution = ATTRIBUTION

    def __init__(
        self, coordinator: EonCoordinator, contract: str, key: str, meter: str | None = None
    ) -> None:
        super().__init__(coordinator)
        self._contract = contract
        self._meter = meter
        self._attr_translation_key = key
        self._attr_unique_id = f"{contract}_{meter}_{key}" if meter else f"{contract}_{key}"
        data = coordinator.data.get(contract) if coordinator.data else None
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, contract)},
            name=f"E.ON {contract}",
            manufacturer=MANUFACTURER,
            model=_MODEL.get(data.kind if data else "", "Energie electrică"),
            serial_number=contract,
            entry_type=DeviceEntryType.SERVICE,
            configuration_url="https://www.eon.ro/myline",
        )

    @property
    def contract_data(self) -> ContractData | None:
        """This contract's data."""
        return (self.coordinator.data or {}).get(self._contract)

    @property
    def meter_data(self) -> MeterData | None:
        """This meter's data."""
        data = self.contract_data
        return data.meters.get(self._meter) if data and self._meter else None

    @property
    def available(self) -> bool:
        return super().available and self.contract_data is not None
