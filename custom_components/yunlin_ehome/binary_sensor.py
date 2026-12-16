"""Online status and the reported power state for 云邻 e 家 devices."""

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from .mapping import BREAKER, DETECTORS, VALVE, ZONES, battery_alarm, triggered
from .entity import YunlinEntity, discover_entities

STATUS_FIELDS = {
    "onlineStatus", "isAlarmState", "alarmStatus", "lowBattery", "batteryRemaining",
    "doorState", "ZoneStatus", "zoneStatus", "batteryAlarmState", "guard",
    "curTemper", "currTemp", "curHumidity", "currHum", "PM25", "PM10", "aqi",
    "co2", "illuminance", "currPower", "accumulatedPower", "lastStatusUpdate",
}


def candidates(device):
    yield "onlineStatus", DeviceStatus
    if device.get("modelId") in DETECTORS:
        yield "battery_alarm", DeviceStatus
    status = device.get("status")
    if isinstance(status, dict):
        if device.get("modelId") in ZONES:
            yield "detected", DeviceStatus
        for key in sorted(status):
            if key.startswith("power_") and key[6:].isdigit():
                yield key, DeviceStatus


async def async_setup_entry(hass, entry, async_add_entities):
    discover_entities(entry, async_add_entities, candidates)


class DeviceStatus(YunlinEntity, BinarySensorEntity):
    """Expose connectivity or the reported power state of a channel."""

    def __init__(self, coordinator, house_id, code, device, field):
        super().__init__(coordinator, house_id, code, device, field)
        self.field = field
        self.model = device.get("modelId")
        if field == "battery_alarm":
            self._attr_name = "低电量报警"
            self._attr_device_class = BinarySensorDeviceClass.BATTERY
        elif field == "detected":
            self._attr_name, self._attr_device_class = ZONES[self.model]
        elif field == "power_1" and self.model in (VALVE, BREAKER):
            self._attr_name = "阀门开启" if self.model == VALVE else "断路器合闸"
        elif field == "onlineStatus":
            self._attr_name = "在线"
            self._attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
        else:
            self._attr_name = f"通道 {field[6:]} 通电状态"
            self._attr_device_class = BinarySensorDeviceClass.POWER

    @property
    def available(self):
        return super().available and (
            self.field == "onlineStatus" or self.status.get("onlineStatus") in (1, "1")
        )

    @property
    def is_on(self):
        if self.field == "battery_alarm":
            return battery_alarm(self.model, self.status)
        if self.field == "detected":
            return triggered(self.model, self.status)
        value = self.status.get(self.field)
        if value in (0, 1, "0", "1"):
            return value in (1, "1")
        return None

    @property
    def extra_state_attributes(self):
        if self.field != "onlineStatus":
            return None
        return {key: value for key, value in self.status.items() if key in STATUS_FIELDS}
