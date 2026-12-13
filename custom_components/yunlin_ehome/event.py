"""One Home Assistant event per fresh opening, including repeated methods."""
from time import time

from homeassistant.components.event import EventEntity
from homeassistant.core import callback

from .entity import YunlinEntity, discover_entities
from .mapping import LOCK, METHODS, new_openings


def candidates(device):
    if device.get("modelId") == LOCK:
        yield "unlock_event", UnlockEvent


async def async_setup_entry(hass, entry, async_add_entities):
    discover_entities(entry, async_add_entities, candidates)


class UnlockEvent(YunlinEntity, EventEntity):
    _attr_name = "开锁事件"
    _attr_event_types = list(dict.fromkeys([*METHODS.values(), "未知开锁方式"]))

    def __init__(self, coordinator, house_id, code, device, key):
        super().__init__(coordinator, house_id, code, device, key)
        self._latest, _ = new_openings(None, device.get("opening_history"), time())

    @property
    def available(self):
        return super().available and self.coordinator.data[self.code].get("opening_history") is not None

    @callback
    def _handle_coordinator_update(self):
        records = self.coordinator.data.get(self.code, {}).get("opening_history")
        self._latest, events = new_openings(
            self._latest, records if self.available else None, time()
        )
        for event in events:
            self._trigger_event(event["方式"], {"opened_at": event["时间"]})
            self.async_write_ha_state()
        if not events:
            self.async_write_ha_state()
