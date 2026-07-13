"""Fetch multi-candidate geocodes for place names implicated in track
physics violations, storing them as `candidates` on the place registry so
the scenario generator can choose contextually (docs/DATA_ARCHITECTURE.md
位置解析层).

Suspect set = every place name referenced by a fact whose unit track (in any
generated scenario) contains a >120km/day jump or a sandwich outlier.
"""

import json
import math
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
MARCH_KMPD = 120


def geo_km(a, b):
    dlat = (a[0] - b[0]) * 111
    dlng = (a[1] - b[1]) * 111 * math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot(dlat, dlng)


def kf_day_range(k):
    d = k["date"]
    if isinstance(d, str):
        return d, d
    return d["earliest"], d["latest"]


def main():
    places_path = REPO / "data" / "registry" / "places.json"
    reg = json.loads(places_path.read_text(encoding="utf-8"))
    facts = {}
    for line in (REPO / "data" / "facts" / "facts.jsonl").read_text(encoding="utf-8").splitlines():
        f = json.loads(line)
        facts[f["fid"]] = f

    suspects = set()
    for sf in (REPO / "data" / "scenarios").glob("*.json"):
        s = json.loads(sf.read_text(encoding="utf-8"))
        for u in s["units"]:
            tr = u["track"]
            for i in range(1, len(tr)):
                e0, _ = kf_day_range(tr[i - 1])
                _, l1 = kf_day_range(tr[i])
                days = max(1, date.fromisoformat(l1).toordinal() - date.fromisoformat(e0).toordinal())
                if geo_km(tr[i - 1]["pos"], tr[i]["pos"]) / days > MARCH_KMPD:
                    for j in (i - 1, i):
                        for fid in tr[j].get("factRefs", []):
                            name = (facts.get(fid, {}).get("place") or {}).get("name")
                            if name and len(name) <= 25:
                                suspects.add(name)
    todo = [n for n in sorted(suspects)
            if not (reg["places"].get(n) or {}).get("candidates")]
    print(f"{len(suspects)} suspect names, {len(todo)} need candidates")

    for i, name in enumerate(todo):
        q = urllib.parse.urlencode({"q": name, "format": "json", "limit": 5, "countrycodes": "cn"})
        req = urllib.request.Request(
            f"https://nominatim.openstreetmap.org/search?{q}",
            headers={"User-Agent": "warplay-candidates/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                hits = json.load(resp)
            cands = [[round(float(h["lat"]), 3), round(float(h["lon"]), 3)] for h in hits]
            entry = reg["places"].get(name) or {}
            if entry is None:
                entry = {}
            if cands:
                entry.setdefault("pos", cands[0])
                entry["candidates"] = cands
                entry.setdefault("source", "nominatim-multi")
                reg["places"][name] = entry
        except Exception as e:
            print(f"  ! {name}: {e}")
        if (i + 1) % 50 == 0:
            print(f"{i + 1}/{len(todo)}", flush=True)
            places_path.write_text(json.dumps(reg, ensure_ascii=False, indent=1), encoding="utf-8")
        time.sleep(1.05)
    places_path.write_text(json.dumps(reg, ensure_ascii=False, indent=1), encoding="utf-8")
    print("done")


if __name__ == "__main__":
    main()
