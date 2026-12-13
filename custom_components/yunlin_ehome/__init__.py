"""Home Assistant setup for 云邻 e 家."""

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .polling import HouseholdPoll, INTERVAL, delay
from .api import AuthenticationError, CloudClient, CloudError

DOMAIN = "yunlin_ehome"
PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR, Platform.SWITCH, Platform.BUTTON, Platform.EVENT]
_LOGGER = logging.getLogger(__name__)


class YunlinCoordinator(DataUpdateCoordinator):
    """Coordinate household reads and provide its authenticated cloud client."""

    def __init__(self, hass, name, client, refresh):
        super().__init__(
            hass, _LOGGER, name=name, update_interval=timedelta(seconds=INTERVAL),
            update_method=refresh,
        )
        self.client = client
        self.confirmations = {}


def new_client(hass, data):
    return CloudClient(
        async_get_clientsession(hass), data["mobile"], data["password"], data["device_id"]
    )


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    pending = hass.data.setdefault(DOMAIN, {})
    client = pending.pop(entry.unique_id, None) or new_client(hass, entry.data)

    poll = HouseholdPoll(client, entry.data["house_id"])
    failures = 0

    async def refresh():
        nonlocal failures
        try:
            devices = await poll.read()
            failures = 0
            return devices
        except AuthenticationError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except CloudError as err:
            failures += 1
            raise UpdateFailed(str(err)) from err
        finally:
            coordinator.update_interval = timedelta(seconds=delay(failures))

    coordinator = YunlinCoordinator(hass, entry.title, client, refresh)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
