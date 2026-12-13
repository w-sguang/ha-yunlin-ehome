import sys
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"custom_components"/"yunlin_ehome"))
from mapping import triggered, new_openings

model = "midea.magnet.101"
for code, expected in [(0,False),("1",True),(5,True),(6,None),(3,None),(None,None)]:
    assert triggered(model, {"zoneStatus":code}) is expected
now = datetime.fromisoformat("2026-12-13T12:00:30+08:00").timestamp()
records = [{"时间":"2026-12-13 12:00:"+s,"方式":"指纹"} for s in ("25","12","00")]
last, events = new_openings(None, records[2:], now)
assert not events
last, events = new_openings(last, records, now)
assert events == [records[1],records[0]]
assert not new_openings(last, records, now)[1]
assert not new_openings(0, records, now+300)[1]
assert new_openings(last, None, now) == (None, [])
print("Door and lock tests passed")
