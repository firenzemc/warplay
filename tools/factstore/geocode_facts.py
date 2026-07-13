"""Geocode place names found in data/facts/*/records.jsonl into the shared
place registry (data/registry/places.json). China-wide Nominatim, 1 req/s,
incremental. Compound names that fail go to the manual queue printed at end.
"""

import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
REG = REPO / "data" / "registry" / "places.json"
VIEWBOX = "97.0,46.5,127.0,20.0"  # China-wide

reg = json.loads(REG.read_text(encoding="utf-8"))
places = reg["places"]

names = set()
for f in (REPO / "data" / "facts").glob("*/records.jsonl"):
    for line in f.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        p = (json.loads(line).get("place") or "").strip()
        if p and len(p) <= 25:
            names.add(p)

todo = sorted(n for n in names if n not in places)
print(f"{len(names)} unique places, {len(todo)} to geocode")

done = 0
for name in todo:
    q = urllib.parse.urlencode({"q": name, "format": "json", "limit": 1,
                                "countrycodes": "cn", "viewbox": VIEWBOX, "bounded": 1})
    req = urllib.request.Request(
        f"https://nominatim.openstreetmap.org/search?{q}",
        headers={"User-Agent": "warplay-geocoder/2.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            hits = json.load(resp)
        places[name] = ({"pos": [round(float(hits[0]["lat"]), 3), round(float(hits[0]["lon"]), 3)],
                         "source": "nominatim"} if hits else None)
    except Exception as e:
        print(f"  ! {name}: {e}")
    done += 1
    if done % 50 == 0:
        print(f"{done}/{len(todo)}", flush=True)
        REG.write_text(json.dumps({**reg, "places": dict(sorted(places.items()))},
                                  ensure_ascii=False, indent=1), encoding="utf-8")
    time.sleep(1.05)

REG.write_text(json.dumps({**reg, "places": dict(sorted(places.items()))},
                          ensure_ascii=False, indent=1), encoding="utf-8")
missing = [n for n, v in places.items() if v is None]
print(f"done; resolved {sum(1 for v in places.values() if v)}, unresolved {len(missing)}")
