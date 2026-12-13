"""Discovery must not depend on a household or device display name."""
import asyncio
import ast
from pathlib import Path

root = Path(__file__).resolve().parents[1] / "custom_components" / "yunlin_ehome"
exec((root / "mapping.py").read_text())
tree = ast.parse((root / "switch.py").read_text())
tree.body = [node for node in tree.body if isinstance(node, ast.Assign) or getattr(node, "name", "") == "control_channels"]
exec(compile(tree, "switch.py", "exec"))
for model in SINGLE_CHANNEL_MODELS:
    assert control_channels(dict(td=True, identifier="sample", modelId=model, devName="Renamed")) == (1,)
for model in PANEL_MODELS:
    device = dict(td=True, identifier="sample", modelId=model,
                  switches=[dict(type="scene",endpoint=1),dict(type="light",endpoint=2)])
    assert control_channels(device) == (2,)
    assert not control_channels(dict(device, td=False))
    assert not control_channels(dict(device, modelId="unknown"))
tree = ast.parse((root / "api.py").read_text())
tree.body = [node for cls in tree.body if isinstance(cls, ast.ClassDef)
             for node in cls.body if getattr(node, "name", "") == "households"]
exec(compile(tree, "api.py", "exec"))


class Client:
    async def _request(self, path, payload):
        return {"houses": [{"houseId": 1, "houseName": "Home"},
                           {"houseId": "2", "houseName": "Home"}, None]}


assert asyncio.run(households(Client())) == {"1":"Home", "2":"Home"}
print("Generic discovery checks passed")
