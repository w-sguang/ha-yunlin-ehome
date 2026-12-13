"""Offline checks against the integration without importing Home Assistant."""
import ast
import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from time import monotonic

root = Path(__file__).resolve().parents[1] / "custom_components" / "yunlin_ehome"
exec((root / "mapping.py").read_text())
tree = ast.parse((root / "switch.py").read_text())
tree.body = [item for item in tree.body if not isinstance(item, (ast.Import, ast.ImportFrom))]
YunlinEntity = type("YunlinEntity", (), {"available": True})
SwitchEntity = type("SwitchEntity", (), {})
SwitchDeviceClass = SimpleNamespace(SWITCH="switch")
HomeAssistantError = RuntimeError
CloudError = ValueError
exec(compile(tree, "switch.py", "exec"))


async def check():
    switch = YunlinSwitch.__new__(YunlinSwitch)
    switch.code = "mock"
    switch.channel = 1
    switch.power_field = "power_1"
    switch.model = BREAKER
    switch._command_lock = asyncio.Lock()
    switch.status = dict(onlineStatus=1, power_1=0, ctrlStatus=0, tripFlag=0,
                         pretripFlag=0, protectStatus=0, alarmStatus=0)
    device = dict(modelId=BREAKER, devName="Custom name", identifier="test", td=True)
    async def send(code, identifier, channel, enabled):
        switch.status["power_1"] = int(enabled)
    client = SimpleNamespace(set_power=AsyncMock(side_effect=send))
    switch.coordinator = SimpleNamespace(data={"mock":device}, client=client,
                                        confirmations={}, async_refresh=AsyncMock())
    async def blocked():
        try:
            await switch.async_turn_on()
        except RuntimeError:
            return
        raise AssertionError("Expected rejection")
    await blocked()
    switch.coordinator.confirmations["mock"] = (monotonic()-1, 0)
    await blocked()
    for field in ["ctrlStatus","tripFlag","pretripFlag","protectStatus","alarmStatus"]:
        switch.status[field] = 1
        switch.coordinator.confirmations["mock"] = (monotonic()+10, 0)
        await blocked()
        switch.status[field] = 0
        await blocked()
    client.set_power.assert_not_called()
    switch.coordinator.confirmations["mock"] = (monotonic()+10, 0)
    await switch.async_turn_on()
    assert switch.is_on
    client.set_power.assert_awaited_once()
    device.update(modelId=VALVE, devName="Renamed")
    switch.model = VALVE
    await switch.async_turn_off()
    assert not switch.is_on


if __name__ == "__main__":
    asyncio.run(check())
    print("Mock breaker and valve checks passed")
