"""Environmental measurements and raw detector status codes."""

from dataclasses import dataclass

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription, SensorStateClass
from homeassistant.const import EntityCategory

from .mapping import BREAKER, DETECTORS, ENV_MODEL, LOCK, METHODS, ZONES, last_report, number, opening, zone_code
from .entity import YunlinEntity, discover_entities

@dataclass(frozen=True, kw_only=True)
class Measurement(SensorEntityDescription):
    """Describe how the cloud encodes one measurement."""

    divisor: int = 1
    measurement_range: tuple[int, int] | None = None


def measurement(key, name, device_class, unit=None, divisor=1, measurement_range=None):
    return Measurement(
        key=key, name=name, device_class=device_class, native_unit_of_measurement=unit,
        divisor=divisor, measurement_range=measurement_range,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2 if divisor == 100 else 0,
    )


ENVIRONMENT = {
    item.key: item
    for item in (
        measurement("curTemper", "温度", SensorDeviceClass.TEMPERATURE, "°C", 100, (-50, 100)),
        measurement("curHumidity", "湿度", SensorDeviceClass.HUMIDITY, "%", 100, (0, 100)),
        measurement("PM25", "PM2.5", SensorDeviceClass.PM25, "μg/m³"),
        measurement("PM10", "PM10", SensorDeviceClass.PM10, "μg/m³"),
        measurement("co2", "二氧化碳", SensorDeviceClass.CO2, "ppm"),
        measurement("aqi", "空气质量指数", SensorDeviceClass.AQI),
        measurement("illuminance", "照度", SensorDeviceClass.ILLUMINANCE, "lx"),
    )
}
DETECTOR_CODES = {
    key: SensorEntityDescription(key=key, name=name, entity_category=EntityCategory.DIAGNOSTIC)
    for key, name in {
        "isAlarmState": "报警联动配置码",
        "zoneStatus": "云端区域状态码",
    }.items()
}


def candidates(device):
    model = device.get("modelId")
    if model in DETECTORS:
        yield "last_report", LastReport
    status = device.get("status")
    if not isinstance(status, dict):
        return
    for field in DETAILS.get(model, {}):
        if field in status or field == "opening_history":
            yield field, DeviceDetail
    if model == ENV_MODEL:
        for key in ENVIRONMENT.keys() & status.keys():
            yield key, EnvironmentalSensor
    if model in ZONES:
        if "zoneStatus" not in status and "ZoneStatus" in status:
            yield "zoneStatus", DetectorCode
        for key in DETECTOR_CODES.keys() & status.keys():
            yield key, DetectorCode


async def async_setup_entry(hass, entry, async_add_entities):
    discover_entities(entry, async_add_entities, candidates)


class EnvironmentalSensor(YunlinEntity, SensorEntity):
    """Convert the environmental model's measurements to Home Assistant units."""

    def __init__(self, coordinator, house_id, code, device, key):
        super().__init__(coordinator, house_id, code, device, key)
        self.entity_description = ENVIRONMENT[key]

    @property
    def available(self):
        return super().available and self.status.get("onlineStatus") in (1, "1")

    @property
    def native_value(self):
        description = self.entity_description
        value = self.status.get(description.key)
        if type(value) is not int:
            return None
        decoded = value / description.divisor if description.divisor != 1 else value
        if description.measurement_range is not None:
            minimum, maximum = description.measurement_range
        else:
            minimum, maximum = 0, float("inf")
        return decoded if minimum <= decoded <= maximum else None


class LastReport(YunlinEntity, SensorEntity):
    """Keep the last cloud timestamp readable even when the device is offline."""

    _attr_name = "最后上报时间"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self):
        return last_report(self.status)


class DetectorCode(YunlinEntity, SensorEntity):
    """Expose a raw cloud field without interpreting it as an alarm."""

    def __init__(self, coordinator, house_id, code, device, key):
        super().__init__(coordinator, house_id, code, device, key)
        self.entity_description = DETECTOR_CODES[key]

    @property
    def available(self):
        return super().available and self.status.get("onlineStatus") in (1, "1")

    @property
    def native_value(self):
        if self.entity_description.key == "zoneStatus":
            return zone_code(self.coordinator.data.get(self.code, {}).get("modelId"), self.status)
        value = self.status.get(self.entity_description.key)
        return str(value) if type(value) in (int, str) else None


DETAILS = {
    LOCK: {"batteryRemaining": "门锁电量", "openRecord": "最近开锁方式",
           "opening_history": "最近开门记录"},
    BREAKER: {"current": "电流", "switchTimes": "分合闸次数",
              "overLoadTimes": "过载次数", "shortErrorTimes": "短路次数",
              "tripFlag": "跳闸标志", "ctrlStatus": "控制模式"},
}


class DeviceDetail(YunlinEntity, SensorEntity):
    def __init__(self, coordinator, house_id, code, device, key):
        super().__init__(coordinator, house_id, code, device, key)
        self.field = key
        self._attr_name = DETAILS[device["modelId"]][key]
        if key == "openRecord":
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = list(dict.fromkeys([*METHODS.values(), "未知开锁方式"]))
        if key == "current":
            self._attr_native_unit_of_measurement = "A"
            self._attr_device_class = SensorDeviceClass.CURRENT
            self._attr_state_class = SensorStateClass.MEASUREMENT
        if key == "batteryRemaining":
            self._attr_native_unit_of_measurement = "%"
            self._attr_device_class = SensorDeviceClass.BATTERY

    @property
    def records(self):
        return self.coordinator.data.get(self.code, {}).get("opening_history")

    @property
    def available(self):
        if self.field == "opening_history":
            return super().available and self.records is not None
        return super().available and self.status.get("onlineStatus") in (1, "1")

    @property
    def native_value(self):
        if self.field == "opening_history":
            return self.records[0]["时间"] if self.records else None
        value = number(self.status.get(self.field))
        if self.field == "openRecord":
            return opening(value)
        if self.field == "ctrlStatus":
            return {0: "远程模式", 1: "手动模式"}.get(value)
        if value is None or value < 0:
            return None
        if self.field == "current":
            return value / 100
        if self.field == "batteryRemaining" and value > 100:
            return None
        return value

    @property
    def extra_state_attributes(self):
        if self.field == "opening_history" and self.records:
            return {"最近开锁": self.records}
        return None
