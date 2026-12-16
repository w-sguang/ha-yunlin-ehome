"""Test both cloud field formats without requiring an account."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "yunlin_ehome"))
from mapping import DETECTORS, ZONES, battery_alarm, last_report, triggered

for model in ZONES:
    assert triggered(model, {"ZoneStatus": "0"}) is False
    assert triggered(model, {"ZoneStatus": 1}) is True
    assert triggered(model, {"zoneStatus": 0, "ZoneStatus": 1}) is False
    assert triggered(model, {"ZoneStatus": 3}) is None
    assert battery_alarm(model, {"ZoneStatus": 3}) is True
for model in DETECTORS:
    assert battery_alarm(model, {"BatteryAlarmState": "1"}) is True
    assert battery_alarm(model, {"batteryAlarmState": 0, "BatteryAlarmState": 1}) is False
    assert battery_alarm(model, {"lowBattery": 1, "BatteryAlarmState": -1}) is None
    assert battery_alarm(model, {}) is None
for raw in (None, 0, -1, "invalid", 123456789012345):
    assert last_report({"lastStatusUpdate": raw}) is None
assert last_report({"lastStatusUpdate":"1704067200123"}).isoformat() == "2024-01-01T00:00:00.123000+00:00"
assert last_report({"LastStatusUpdate":1704067200}).isoformat() == "2024-01-01T00:00:00+00:00"
print("Detector tests passed")
