"""Client for the REMAC cloud protocol."""

from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime
from uuid import uuid4

from aiohttp import ClientError, ClientSession, ClientTimeout

from .rsa import encrypt

BASE_URL = "https://app.smartmideazy.com"
DEVICE_FIELDS = [
    "domain", "house", "master", "status", "switches", "orviboUid",
    "remote", "isVirtual", "extraAttr", "td",
]

class CloudError(Exception):
    """The cloud response could not be used."""

class AuthenticationError(CloudError):
    """The account or session was rejected."""

class CloudClient:
    """Maintain one logged-in session per account across households."""

    def __init__(self, session: ClientSession, mobile: str, password: str, device_id: str):
        self._login_lock = asyncio.Lock()
        self.session = session
        self.mobile = mobile
        self.password = password
        self.device_id = device_id
        self.token: str | None = None
        self.expires_at = 0.0

    async def _request(self, path: str, data: dict, *, use_token: bool = True):
        agent = {
            "deviceId": self.device_id, "buildVersion": "260617.2",
            "os": "18.7.8", "clientType": "iOS", "model": "iPhone13,2",
            "version": "3.4.0", "ip": "127.0.0.1",
        }
        headers = {
            "language": "zh_CN",
            "version": "",
            "X-PACKAGES-ENV": "xxxx",
            "User-Agent": "SmartLifeCommunity/3.4.0 (iPhone; iOS 18.7.8; Scale/3.00)",
            "app-agent": json.dumps(agent, separators=(",", ":")),
        }
        if use_token and self.token:
            headers["Authorization"] = self.token
        try:
            async with self.session.post(
                BASE_URL + path,
                params={"appId": "1010", "src": "23", "stamp": datetime.now().strftime("%Y%m%d%H%M%S")},
                json={**data, "msgId": uuid4().hex[:18]},
                headers=headers,
                timeout=ClientTimeout(total=12),
                allow_redirects=False,
            ) as response:
                if not 200 <= response.status < 300:
                    raise CloudError(f"HTTP {response.status}")
                reply = await response.json(content_type=None)
        except (ClientError, TimeoutError, ValueError):
            raise CloudError("Could not read REMAC response") from None
        if not isinstance(reply, dict):
            raise CloudError("Unexpected REMAC response")
        code = reply.get("errorCode")
        if code in (3000, 3153, 4003) and (code == 3000 or path == "/sl/cas/authorize/token"):
            raise AuthenticationError(f"REMAC rejected the session or credentials ({code})")
        if code != 0:
            raise CloudError(f"REMAC request failed ({code})")
        return reply.get("data")

    async def authenticate(self, password, *, force=False):
        """Validate changed credentials before replacing a working session."""
        async with self._login_lock:
            if force or password != self.password or not self._valid():
                await self._login(password)

    def _valid(self):
        return bool(self.token) and time.monotonic() < self.expires_at

    async def _login(self, password):
        data = await self._request("/sl/home/config/getConfig", {"type": "rsa"}, use_token=False)
        try:
            encrypted = encrypt(password, data["rsa"]["publicKey"][0])
        except (IndexError, KeyError, TypeError, ValueError):
            raise CloudError("Invalid REMAC public key") from None
        result = await self._request(
            "/sl/cas/authorize/token",
            {
                "loginId": self.mobile,
                "password": encrypted,
                "clientId": self.device_id,
                "pushData": {
                    "appDeviceId": "", "appDeviceToken": "",
                    "appDeviceOs": "iOS", "providerNo": "AliyunPush",
                },
                "encrypt": True,
            },
            use_token=False,
        )
        if not isinstance(result, dict) or not result.get("accessToken"):
            raise CloudError("REMAC did not return an access token")
        self.password = password
        self.token = result["accessToken"]
        self.expires_at = time.monotonic() + int(result.get("expires") or 7200)

    async def households(self) -> dict[str, str]:
        data = await self._request("/sl/home/house/list", {})
        houses = data.get("houses") if isinstance(data, dict) else data
        if not isinstance(houses, list):
            raise CloudError("Unexpected household list")
        result = {}
        for house in houses:
            if not isinstance(house, dict):
                continue
            key = house.get("houseId") or house.get("id")
            if key:
                result[str(key)] = str(house.get("houseName") or house.get("name") or key)
        return result

    async def ensure_session(self):
        if not self._valid():
            async with self._login_lock:
                if not self._valid():
                    await self._login(self.password)

    async def devices(self, house_id: str) -> dict[str, dict]:
        await self.ensure_session()
        devices = await self._request(
            "/sl/home/device/v2/list", {"houseId": house_id, "fields": DEVICE_FIELDS}
        )
        if not isinstance(devices, list):
            raise CloudError("Unexpected device list")
        return {
            str(item["devCode"]): item
            for item in devices if isinstance(item, dict) and item.get("devCode")
        }

    async def set_power(
        self, code: str, identifier: str, channel: int, enabled: bool
    ) -> None:
        """Set one relay using the official app's observed request."""
        await self._request(
            "/sl/home/device/td/control",
            {
                "devCode": code,
                "identifier": identifier,
                "data": {
                    "action": "setProperties",
                    "input": {f"power_{channel}": int(enabled)},
                },
                "requestOrigin": "plugin",
            },
        )

    async def lock_history(self, code):
        from .mapping import history

        return history(await self._request("/sl/home/device/log/list", {
            "devCode": code, "page": {"pageNo": 1, "pageSize": 30},
            "requestOrigin": "plugin",
        }))
