"""Geocode place names from extract_*.json via Nominatim, NE-China bounded.

Usage: python3 geocode.py            # geocodes all places, writes places.json
Reads existing places.json as cache; only queries missing names.
"""

import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

SCRATCH = Path(__file__).parent
CACHE = SCRATCH / "places.json"
# NE China + adjacent (Hebei/Rehe corridor): lon 113..135, lat 38..54
VIEWBOX = "113.0,54.0,135.0,38.0"

places = {}
if CACHE.exists():
    places = json.loads(CACHE.read_text(encoding="utf-8"))

names = set()
for f in sorted(SCRATCH.glob("extract_*.json")):
    data = json.loads(f.read_text(encoding="utf-8"))
    for r in data.get("records", []):
        if r.get("place"):
            names.add(r["place"].strip())
    for b in data.get("battles", []):
        if b.get("place"):
            names.add(b["place"].strip())

todo = sorted(n for n in names if n and n not in places)
print(f"{len(names)} unique places, {len(todo)} to geocode")

for i, name in enumerate(todo):
    q = urllib.parse.urlencode(
        {"q": name, "format": "json", "limit": 1, "countrycodes": "cn",
         "viewbox": VIEWBOX, "bounded": 1}
    )
    url = f"https://nominatim.openstreetmap.org/search?{q}"
    req = urllib.request.Request(url, headers={"User-Agent": "warplay-geocoder/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            hits = json.load(resp)
        if hits:
            places[name] = {
                "pos": [round(float(hits[0]["lat"]), 3), round(float(hits[0]["lon"]), 3)],
                "matched": hits[0].get("display_name", "")[:60],
            }
        else:
            places[name] = None  # not found; resolve by hand later
    except Exception as e:
        print(f"  ! {name}: {e}")
    if (i + 1) % 20 == 0:
        print(f"{i + 1}/{len(todo)}")
        CACHE.write_text(json.dumps(places, ensure_ascii=False, indent=1), encoding="utf-8")
    time.sleep(1.1)

CACHE.write_text(json.dumps(places, ensure_ascii=False, indent=1), encoding="utf-8")
missing = [n for n, v in places.items() if v is None]
print(f"done; {len(missing)} unresolved: {missing[:40]}")
