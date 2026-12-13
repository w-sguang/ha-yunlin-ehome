"""Single-use confirmation for the household breaker."""
from time import monotonic

from homeassistant.components.button import ButtonEntity
from homeassistant.exceptions import HomeAssistantError

from .entity import YunlinEntity, discover_entities
from .mapping import BREAKER
from .switch import control_channels


def candidates(device):
    if device.get("modelId") == BREAKER and control_channels(device):
        yield "confirm_breaker", ConfirmBreaker


async def async_setup_entry(hass, entry, async_add_entities):
    discover_entities(entry, async_add_entities, candidates)


class ConfirmBreaker(YunlinEntity, ButtonEntity):
    _attr_name = "确认现场安全并允许一次分合闸（15 秒）"

    async def async_press(self):
        await self.coordinator.async_refresh()
        if not self.available or self.status.get("onlineStatus") not in (1, "1"):
            raise HomeAssistantError("断路器离线或状态未知")
        self.coordinator.confirmations[self.code] = (monotonic() + 15, self.status.get("power_1"))
