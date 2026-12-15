"""Home Assistant setup for 云邻 e 家."""

import logging
from datetime import timedelta
from weakref import WeakValueDictionary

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


def account_client(hass, data):
    """Share login state, never household data or command confirmations."""
    accounts = hass.data.setdefault(DOMAIN, {}).setdefault("accounts", WeakValueDictionary())
    mobile = data["mobile"].strip()
    client = accounts.get(mobile)
    if client is None:
        client = CloudClient(
            async_get_clientsession(hass), mobile, data["password"], data["device_id"]
        )
        accounts[mobile] = client
    return client


def sync_credentials(hass, client, skip=None):
    """Keep saved credentials consistent for the next HA restart."""
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry is skip or entry.data["mobile"].strip() != client.mobile:
            continue
        data = {**entry.data, "password": client.password, "device_id": client.device_id}
        if data != entry.data:
            hass.config_entries.async_update_entry(entry, data=data)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    pending = hass.data.setdefault(DOMAIN, {}).setdefault("pending", {})
    client = pending.pop(entry.unique_id, None) or account_client(hass, entry.data)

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
    sync_credentials(hass, client)
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
