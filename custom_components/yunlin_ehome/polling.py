"""Poll the household once per cycle, regardless of the number of sensors."""
import asyncio
from time import monotonic

from .api import CloudError
from .mapping import LOCK

INTERVAL = 5


def delay(failures):
    return min(60, INTERVAL * 2 ** min(failures, 4))


class HouseholdPoll:
    def __init__(self, client, house_id):
        self.client = client
        self.house_id = house_id
        self.locks = set()
        self.cache = {}
        self.failures = {}
        self.retry_at = {}

    async def _history(self, code):
        if monotonic() < self.retry_at.get(code, 0):
            return
        try:
            records = await asyncio.wait_for(self.client.lock_history(code), timeout=4)
            if records is None:
                raise CloudError("Invalid history response")
        except (CloudError, asyncio.TimeoutError):
            failures = self.failures.get(code, 0) + 1
            self.failures[code] = failures
            self.retry_at[code] = monotonic() + delay(failures)
            if failures >= 3:
                self.cache.pop(code, None)
        else:
            self.failures.pop(code, None)
            self.retry_at.pop(code, None)
            self.cache[code] = records

    async def read(self):
        await self.client.ensure_session()
        # Never query an unknown lock. Discover it through the household first.
        results = await asyncio.gather(
            self.client.devices(self.house_id),
            *(self._history(code) for code in self.locks),
            return_exceptions=True,
        )
        for result in results:
            if isinstance(result, BaseException):
                raise result
        devices = results[0]
        locks = {code for code, device in devices.items() if device.get("modelId") == LOCK}
        for code in self.locks - locks:
            self.cache.pop(code, None)
            self.failures.pop(code, None)
            self.retry_at.pop(code, None)
        for code in locks - self.locks:
            await self._history(code)
        self.locks = locks
        for code in locks:
            devices[code]["opening_history"] = self.cache.get(code)
        return devices
