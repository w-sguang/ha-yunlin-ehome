"""Network-free refresh, concurrency and recovery checks."""
import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

root = Path(__file__).resolve().parents[1] / "custom_components" / "yunlin_ehome"
sys.path.insert(0, str(root))
source = (root / "polling.py").read_text().replace("from .api import CloudError", "CloudError = RuntimeError").replace("from .mapping", "from mapping")
exec(compile(source, "polling.py", "exec"))


async def run():
    started = asyncio.Event()
    release = asyncio.Event()
    async def devices(house):
        if poll.locks:
            started.set()
            await release.wait()
        return {"lock": {"modelId":LOCK}, "sensor": {"modelId":"midea.ir.001"}}
    async def history(code):
        await started.wait()
        release.set()
        return ["new"]
    client = SimpleNamespace(ensure_session=AsyncMock(), devices=devices, lock_history=AsyncMock(return_value=["first"]))
    poll = HouseholdPoll(client,"home")
    assert (await poll.read())["lock"]["opening_history"] == ["first"]
    client.lock_history.side_effect = history
    assert (await asyncio.wait_for(poll.read(),1))["lock"]["opening_history"] == ["new"]
    client.lock_history.side_effect = CloudError()
    assert (await poll.read())["lock"]["opening_history"] == ["new"]
    await poll.read()
    assert client.lock_history.await_count == 3
    poll.retry_at.clear()
    client.lock_history.side_effect = None
    client.lock_history.return_value = ["recovered"]
    assert (await poll.read())["lock"]["opening_history"] == ["recovered"]
    assert not poll.failures
    assert [delay(n) for n in range(6)] == [5,10,20,40,60,60]
    print("Polling checks passed")


asyncio.run(run())
