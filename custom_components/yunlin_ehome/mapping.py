"""Model-specific cloud values used by the device pages."""
import json
from datetime import datetime, timezone

LOCK = "midea.doorlock.030"
VALVE = "sinye.valve.001"
BREAKER = "hongfa.breaker.001"
ZONES = {
    "midea.magnet.101": ("门窗开合", "opening"),
    "midea.ir.001": ("人体移动", "motion"),
    "midea.env.104": ("水浸", "moisture"),
    "remac.env.104": ("水浸", "moisture"),
    "heiman.env.001": ("燃气泄漏", "gas"),
    "midea.env.102": ("烟雾", "smoke"),
}
ENV_MODEL = "remac.envir.001"
DETECTORS = frozenset(ZONES) | {ENV_MODEL}
METHODS = {
    1: "密码", 2: "指纹", 3: "门卡", 4: "机械钥匙", 5: "无线遥控",
    6: "应急电源", 7: "App", 8: "蓝牙", 9: "虹膜识别", 10: "人脸识别",
    11: "机械钥匙或门内开锁", 17: "管理员密码", 18: "管理员指纹",
    19: "管理员门卡", 33: "临时密码", 34: "临时指纹", 35: "临时门卡",
    255: "门内开锁",
}


def number(value):
    if type(value) is int:
        return value
    if isinstance(value, str) and value.isdecimal() and len(value) <= 10:
        return int(value)
    return None


def zone_code(model, status):
    # Some legacy devices expose only ZoneStatus. Explicit zero takes priority.
    return number(status.get("zoneStatus", status.get("ZoneStatus")))


def battery_alarm(model, status):
    """lowBattery is also present on healthy devices, so use alarm fields."""
    value = number(status.get("batteryAlarmState", status.get("BatteryAlarmState")))
    if value in (0, 1):
        return bool(value)
    if model in ZONES and zone_code(model, status) == 3:
        return True
    return None


def last_report(status):
    """Read cloud update time, never substitute the HA polling time."""
    raw = status.get("lastStatusUpdate", status.get("LastStatusUpdate"))
    if type(raw) not in (int, str):
        return None
    digits = str(raw).strip()
    if len(digits) not in (10, 13) or not digits.isdecimal() or digits.startswith("0"):
        return None
    seconds = int(digits) / (1000 if len(digits) == 13 else 1)
    return datetime.fromtimestamp(seconds, timezone.utc)


def triggered(model, status):
    code = zone_code(model, status)
    if code in (0, 1):
        return bool(code)
    if code == 5 and ZONES[model][1] in ("moisture", "motion", "opening"):
        return True
    return None


def opening(record):
    value = number(record)
    if value is None or not 0 < value <= 65535:
        return None
    return METHODS.get(value >> 8, "未知开锁方式")


def history(rows):
    """Keep only methods and times. Exclude identities and raw lock payloads."""
    if isinstance(rows, dict):
        rows = rows.get("list", rows.get("records", rows.get("rows")))
    events = []
    if not isinstance(rows, list):
        return None
    for row in rows:
        if not isinstance(row, dict):
            continue
        data = row.get("data")
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except ValueError:
                continue
        if not isinstance(data, dict):
            continue
        method = opening(data.get("openRecord")) or opening(data.get("OpenRecord"))
        stamp = row.get("createTime") or row.get("report_ts_str")
        if method and isinstance(stamp, str):
            events.append({"时间": stamp, "方式": method})
    return events[:10]


def new_openings(previous, records, now):
    """Ignore initial history, repeated polls and late backfills."""
    from datetime import datetime, timedelta, timezone

    if records is None:
        return None, []
    parsed = []
    for item in records:
        try:
            stamp = datetime.fromisoformat(item["时间"].replace("Z", "+00:00"))
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone(timedelta(hours=8)))
            parsed.append((stamp.timestamp(), item))
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
            continue
    parsed.sort(key=lambda pair: pair[0])
    latest = max([previous or 0] + [stamp for stamp, _ in parsed])
    if previous is None:
        return latest, []
    return latest, [
        item for stamp, item in parsed
        if stamp > previous and -10 <= now - stamp <= 90
    ]
