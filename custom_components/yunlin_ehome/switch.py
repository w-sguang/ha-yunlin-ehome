"""Control supported lights and outlets in the configured household."""

import asyncio
from time import monotonic

from .mapping import BREAKER, VALVE, number

from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity
from homeassistant.exceptions import HomeAssistantError

from .api import CloudError
from .entity import YunlinEntity, discover_entities

SINGLE_CHANNEL_MODELS = {VALVE, BREAKER, "remac.padSwitch.001", "midea.socket.001"}
PANEL_MODELS = {
    "ruixiang.switch.control.102": 2,
    "remac.switch.control.102.003": 2,
    "remac.switch.control.103.003": 3,
}


def control_channels(device):
    model = device.get("modelId")
    identifier = device.get("identifier")
    if device.get("td") is not True or not isinstance(identifier, str) or not identifier:
        return ()
    if model in SINGLE_CHANNEL_MODELS:
        return (1,)
    if model not in PANEL_MODELS:
        return ()
    switches = device.get("switches")
    if not isinstance(switches, list):
        return ()
    return tuple(
        item["endpoint"]
        for item in switches
        if isinstance(item, dict)
        and item.get("type") == "light"
        and type(item.get("endpoint")) is int
        and 1 <= item["endpoint"] <= PANEL_MODELS[model]
    )


def candidates(device):
    for channel in control_channels(device):
        yield f"channel_{channel}_control", YunlinSwitch


async def async_setup_entry(hass, entry, async_add_entities):
    discover_entities(entry, async_add_entities, candidates)


class YunlinSwitch(YunlinEntity, SwitchEntity):
    """Report device state from the coordinator, including after commands."""

    _attr_name = "开关"
    _attr_device_class = SwitchDeviceClass.SWITCH

    def __init__(self, coordinator, house_id, code, device, key):
        super().__init__(coordinator, house_id, code, device, key)
        self._command_lock = asyncio.Lock()
        self.channel = int(key.split("_")[1])
        self.power_field = f"power_{self.channel}"
        self.model = device.get("modelId")
        if self.model == VALVE:
            self._attr_name = "水阀开关"
        elif self.model == BREAKER:
            self._attr_name = "分合闸（需先确认）"
        elif self.model == "midea.socket.001":
            self._attr_device_class = SwitchDeviceClass.OUTLET
        elif device.get("modelId") in PANEL_MODELS:
            self._attr_name = f"通道 {self.channel} 开关"

    @property
    def available(self):
        return super().available and self.status.get("onlineStatus") in (1, "1")

    @property
    def is_on(self):
        value = self.status.get(self.power_field)
        if value in (0, 1, "0", "1"):
            return value in (1, "1")
        return None

    async def async_turn_on(self, **kwargs):
        await self._set_power(True)

    async def async_turn_off(self, **kwargs):
        await self._set_power(False)

    async def _set_power(self, enabled):
        async with self._command_lock:
            if self.model in (VALVE, BREAKER):
                confirmation = self.coordinator.confirmations.pop(self.code, None)
                await self.coordinator.async_refresh()
                if self.is_on is None:
                    raise HomeAssistantError("设备开关状态未知")
                if self.model == BREAKER:
                    if (not confirmation or monotonic() > confirmation[0]
                            or self.status.get("power_1") != confirmation[1]):
                        raise HomeAssistantError("请先确认无人检修且现场安全，再按设备上的确认按钮，15 秒内操作一次")
                    fields = ("ctrlStatus", "tripFlag", "pretripFlag", "protectStatus", "alarmStatus")
                    if any(number(self.status.get(key)) != 0 for key in fields):
                        raise HomeAssistantError("手动模式、保护或异常状态，无法远程分合闸")
                if not self.available:
                    raise HomeAssistantError("设备离线或刷新失败")
                if self.is_on is enabled:
                    return
            device = self.coordinator.data.get(self.code, {})
            if not self.available or device.get("modelId") != self.model or self.channel not in control_channels(device):
                raise HomeAssistantError("设备当前不可用")
            try:
                await self.coordinator.client.set_power(
                    self.code, device["identifier"], self.channel, enabled
                )
            except CloudError as err:
                raise HomeAssistantError(f"云邻 e 家开关请求失败（{err}）") from err

            delays = (2, 5, 5, 5, 5, 5) if self.model == VALVE else (0, 1, 2)
            for delay in delays:
                if delay:
                    await asyncio.sleep(delay)
                await self.coordinator.async_refresh()
                if self.available and self.is_on is enabled:
                    return
            raise HomeAssistantError("云端已接受请求，但尚未读到目标开关状态")
