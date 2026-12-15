"""Configuration and reauthentication forms."""

from uuid import uuid4

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType

from . import DOMAIN, account_client, sync_credentials
from .api import AuthenticationError, CloudError

PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


class YunlinConfigFlow(ConfigFlow, domain=DOMAIN):
    """Sign in and select a household by its stable cloud ID."""

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            self._credentials = {
                "mobile": user_input["mobile"].strip(),
                "password": user_input["password"],
                "device_id": uuid4().hex,
            }
            self._client = account_client(self.hass, self._credentials)
            try:
                await self._client.authenticate(self._credentials["password"])
                self._credentials["device_id"] = self._client.device_id
                self._houses = await self._client.households()
            except AuthenticationError:
                errors["base"] = "invalid_auth"
            except CloudError:
                errors["base"] = "cannot_connect"
            else:
                if len(self._houses) == 1:
                    return await self._finish(next(iter(self._houses)))
                if self._houses:
                    return await self.async_step_household()
                errors["base"] = "house_not_found"
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({
                vol.Required("mobile"): str,
                vol.Required("password"): PASSWORD,
            }),
            errors=errors,
        )

    async def async_step_household(self, user_input=None):
        if user_input and user_input.get("house_id") in self._houses:
            return await self._finish(user_input["house_id"])
        labels = {
            key: f"{name} ({key})" if list(self._houses.values()).count(name) > 1 else name
            for key, name in self._houses.items()
        }
        return self.async_show_form(
            step_id="household",
            data_schema=vol.Schema({vol.Required("house_id"): vol.In(labels)}),
        )

    async def _finish(self, house_id):
        await self.async_set_unique_id(house_id)
        self._abort_if_unique_id_configured()
        self.hass.data[DOMAIN].setdefault("pending", {})[house_id] = self._client
        name = self._houses[house_id]
        return self.async_create_entry(
            title=name,
            data={**self._credentials, "house_id": house_id, "house_name": name},
        )

    async def async_step_reauth(self, entry_data):
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        errors = {}
        if user_input is not None:
            entry = self._get_reauth_entry()
            data = {**entry.data, "password": user_input["password"]}
            client = account_client(self.hass, data)
            try:
                await client.authenticate(data["password"], force=True)
                data["device_id"] = client.device_id
                if str(entry.data["house_id"]) not in await client.households():
                    raise AuthenticationError("Household access lost")
            except AuthenticationError:
                errors["base"] = "invalid_auth"
            except CloudError:
                errors["base"] = "cannot_connect"
            else:
                sync_credentials(self.hass, client, skip=entry)
                self.hass.data[DOMAIN].setdefault("pending", {})[entry.unique_id] = client
                return self.async_update_reload_and_abort(entry, data=data)
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required("password"): PASSWORD}),
            errors=errors,
        )
