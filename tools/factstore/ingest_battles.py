"""Ingest named battles from extraction outputs into data/facts/battles.jsonl.

The per-chunk extracts carry a `battles` array (name/start/end/place/units/
result/importance) that the record ingest ignored. Dedupe by normalized name;
positions resolve through the place registry.

Usage: python3 ingest_battles.py <extract-dir> ...   (dirs of *.json chunks)
"""

import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
OUT = REPO / "data" / "facts" / "battles.jsonl"


def main():
    places = json.loads((REPO / "data" / "registry" / "places.json").read_text(encoding="utf-8"))["places"]
    battles = {}
    n_in = 0
    for d in sys.argv[1:]:
        doc = Path(d).name
        for f in sorted(Path(d).glob("*.json")):
            data = json.loads(f.read_text(encoding="utf-8"))
            for b in data.get("battles", []):
                if not b.get("name") or not b.get("start"):
                    continue
                # normalize month-precision dates (1947-05 -> mid-month)
                for k in ("start", "end"):
                    v = b.get(k)
                    if v and len(v) == 7:
                        b[k] = v + "-15"
                    elif v and len(v) != 10:
                        b[k] = None
                if not b.get("start"):
                    continue
                n_in += 1
                key = re.sub(r"[\s（(].*", "", b["name"].strip())
                pos = (places.get((b.get("place") or "").strip()) or {}).get("pos")
                cur = battles.get(key)
                if cur:
                    cur["start"] = min(cur["start"], b["start"])
                    cur["end"] = max(cur["end"], b.get("end") or b["start"])
                    cur["importance"] = min(cur["importance"], int(b.get("importance", 2)))
                    if not cur.get("pos") and pos:
                        cur["pos"] = pos
                    if doc not in cur["docs"]:
                        cur["docs"].append(doc)
                    if not cur.get("result") and b.get("result"):
                        cur["result"] = b["result"]
                else:
                    battles[key] = {
                        "name": b["name"].strip(), "start": b["start"],
                        "end": b.get("end") or b["start"],
                        "place": (b.get("place") or "").strip(), "pos": pos,
                        "result": b.get("result") or "",
                        "importance": int(b.get("importance", 2)),
                        "docs": [doc],
                    }
    with open(OUT, "w", encoding="utf-8") as f:
        for b in battles.values():
            f.write(json.dumps(b, ensure_ascii=False) + "\n")
    with_pos = sum(1 for b in battles.values() if b.get("pos"))
    print(f"{n_in} raw battles -> {len(battles)} unique ({with_pos} with pos) -> {OUT.name}")


if __name__ == "__main__":
    main()
