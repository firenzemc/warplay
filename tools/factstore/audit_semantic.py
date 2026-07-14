"""Semantic position audit — the 川南剿匪@上海 error class.

Two mechanical detectors over the generated scenario + fact table:

A. claim/position mismatch: a keyframe whose own note mentions only
   toponyms far (>300km) from where the dot is drawn — the text says the
   unit is in region X, the map draws it in region Y.
B. stale tail: a unit that survives to the war's end but whose last
   positioned keyframe is months old; the dot lingers at the last known
   place while (often position-less or unresolved) later records continue
   elsewhere.

Output: data/facts/semantic_review.jsonl — one case per line, carrying
enough context (unit era name, dates, claims, sources) to be exported as
swarm questions in the batchA format.
"""
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

REPO = Path(__file__).resolve().parent.parent.parent
SCENARIO = REPO / "data" / "scenarios" / "quanguo-1945.json"
FACTS = REPO / "data" / "facts" / "facts.jsonl"
OUT = REPO / "data" / "facts" / "semantic_review.jsonl"

MISMATCH_KM = 300
STALE_DAYS = 180


def geo_km(a, b):
    dlat = (a[0] - b[0]) * 111
    dlng = (a[1] - b[1]) * 111 * math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot(dlat, dlng)


def main():
    from scenario_gen import GENERIC_PLACES
    sc = json.loads(SCENARIO.read_text(encoding="utf-8"))
    facts_by_unit = {}
    toponym_pos = {}
    fid_type = {}
    for line in FACTS.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        f = json.loads(line)
        facts_by_unit.setdefault(f.get("unitId"), []).append(f)
        fid_type[f["fid"]] = f.get("type")
        pl = f.get("place") or {}
        name, pos = (pl.get("name") or "").strip(), pl.get("pos")
        PROVINCES = {"青海", "四川", "云南", "贵州", "广东", "广西", "湖南", "湖北",
                     "江西", "福建", "浙江", "江苏", "安徽", "甘肃", "宁夏", "新疆",
                     "西藏", "台湾", "吉林", "辽宁", "察哈尔", "绥远", "海南"}
        if (pos and 2 <= len(name) <= 6 and "、" not in name and "→" not in name
                and name not in GENERIC_PLACES and name not in PROVINCES):
            toponym_pos.setdefault(name, pos)

    from datetime import date as _d
    end = sc["period"]["end"]
    cases = []

    for u in sc["units"]:
        uid = u.get("registryId")
        # A: keyframe note names only-faraway places
        for k in u["track"]:
            note = k.get("note") or ""
            refs = k.get("factRefs") or []
            # commands legitimately reference distant objectives — only
            # movement/battle/control frames must sit near their own text
            if refs and fid_type.get(refs[0]) not in ("movement", "battle", "control"):
                continue
            mentioned = [(t, p) for t, p in toponym_pos.items() if t in note]
            if not mentioned:
                continue
            dmin, tmin = min(((geo_km(k["pos"], p), t) for t, p in mentioned))
            if dmin > MISMATCH_KM:
                d = k["date"] if isinstance(k["date"], str) else k["date"]["earliest"]
                cases.append({
                    "class": "claim-pos-mismatch", "unitId": uid, "unit": u["name"],
                    "date": d, "drawnPos": k["pos"], "claimPlace": tmin,
                    "kmOff": round(dmin), "note": note[:90],
                    "factRefs": k.get("factRefs") or [],
                })
        # B: stale tail — alive at war end, last frame months old
        if u.get("fate"):
            continue
        last = u["track"][-1]
        d = last["date"] if isinstance(last["date"], str) else last["date"]["earliest"]
        try:
            gap = _d.fromisoformat(end).toordinal() - _d.fromisoformat(d).toordinal()
        except ValueError:
            continue
        if gap > STALE_DAYS:
            later = [f for f in facts_by_unit.get(uid, [])
                     if f["date"]["earliest"] > d]
            cases.append({
                "class": "stale-tail", "unitId": uid, "unit": u["name"],
                "lastDate": d, "lastPos": last["pos"], "lastNote": (last.get("note") or "")[:60],
                "gapDays": gap,
                "laterUnpositionedFacts": [
                    {"date": f["date"]["earliest"],
                     "place": (f.get("place") or {}).get("name"),
                     "claim": (f.get("claim") or "")[:60]} for f in later[:5]],
            })

    OUT.write_text("\n".join(json.dumps(c, ensure_ascii=False) for c in cases) + "\n",
                   encoding="utf-8")
    from collections import Counter
    print(Counter(c["class"] for c in cases))
    for c in cases[:6]:
        print(json.dumps(c, ensure_ascii=False)[:200])


if __name__ == "__main__":
    main()
