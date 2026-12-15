"""Exercise the account pool and real auth methods with a fake transport."""
import ast
import asyncio
import time
from pathlib import Path
from types import SimpleNamespace
from weakref import WeakValueDictionary

root = Path(__file__).resolve().parents[1] / "custom_components" / "yunlin_ehome"
DOMAIN = "yunlin_ehome"
ClientSession = object
DEVICE_FIELDS = ["status"]


def get_defs(filename, names):
    source = ast.parse((root / filename).read_text())
    source.body = [n for n in source.body if getattr(n, "name", "") in names]
    exec(compile(source, filename, "exec"), globals())


def async_get_clientsession(hass):
    return None


def encrypt(password, public):
    return password


get_defs("api.py", {"CloudClient", "CloudError", "AuthenticationError"})
get_defs("__init__.py", {"account_client", "sync_credentials"})


async def run():
    homes = [SimpleNamespace(data=dict(mobile=mobile, device_id=str(i), house_id=str(i),
                                       password="test")) for i, mobile in enumerate(["a", "a", "b"])]
    hass = SimpleNamespace(data={}, config_entries=SimpleNamespace(
        async_entries=lambda _: homes, async_update_entry=lambda entry, data: setattr(entry, "data", data)))
    a,b,c = [account_client(hass, entry.data) for entry in homes]
    assert a is b and b is not c
    logins = []

    async def request(path, data, **kwargs):
        await asyncio.sleep(0)
        if path.endswith("getConfig"):
            return {"rsa": {"publicKey": ["sample"]}}
        if path.endswith("/token"):
            logins.append(data["clientId"])
            if data["password"] == "wrong":
                raise AuthenticationError("rejected")
            return {"accessToken": str(len(logins)), "expires": 1200}
        if path.endswith("/list"):
            return [{"devCode": data["houseId"]}]
        raise AssertionError(path)

    a._request = request
    first, second = await asyncio.gather(a.devices("1"), b.devices("2"))
    assert list(first) == ["1"] and list(second) == ["2"]
    await b.authenticate("test")
    assert logins == ["0"]
    a.expires_at = 0
    await asyncio.gather(a.ensure_session(), b.ensure_session())
    assert logins == ["0","0"]
    try:
        await b.authenticate("wrong")
    except AuthenticationError:
        pass
    else:
        raise AssertionError("Bad password accepted")
    assert a.token == "2" and a.password == "test"
    await b.authenticate("changed", force=True)
    sync_credentials(hass, b)
    assert homes[0].data["password"] == homes[1].data["password"] == "changed"
    assert homes[1].data["device_id"] == "0" and homes[1].data["house_id"] == "1"
    assert homes[2].data["password"] == "test" and c.token is None
    print("Concurrent setup, household isolation, renewal and reauth passed")


asyncio.run(run())
