"""Shared identity and cloud-state access for Home Assistant entities."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import DOMAIN


class YunlinEntity(CoordinatorEntity):
    """Report state from the most recent successful household refresh."""

    _attr_has_entity_name = True

    def __init__(self, coordinator, house_id, code, device, key):
        super().__init__(coordinator)
        self.code = code
        self._attr_unique_id = f"{house_id}-{code}-{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{house_id}-{code}")},
            name=device.get("devName") or device.get("modelId") or "云邻 e 家设备",
            manufacturer="睿住 / 云邻 e 家",
            model=device.get("modelId"),
        )

    @property
    def status(self):
        status = self.coordinator.data.get(self.code, {}).get("status")
        return status if isinstance(status, dict) else {}

    @property
    def available(self):
        return super().available and self.code in self.coordinator.data


def discover_entities(entry, async_add_entities, candidates):
    """Add entities when a device or a newly reported capability appears."""
    coordinator = entry.runtime_data
    discovered = set()

    def add_entities():
        entities = []
        for code, device in coordinator.data.items():
            for key, entity_factory in candidates(device):
                identity = (code, key)
                if identity not in discovered:
                    discovered.add(identity)
                    entities.append(entity_factory(coordinator, entry.unique_id, code, device, key))
        if entities:
            async_add_entities(entities)

    add_entities()
    entry.async_on_unload(coordinator.async_add_listener(add_entities))
