"""Systematic geo-QA for the fact layer.

Namesake places are endemic in China-wide geocoding (a village called 海南岛
in Henan hijacks the real island). Three passes:

1. sandwich outliers — a track keyframe far (>OUTLIER_KM) from BOTH temporal
   neighbors while the neighbors agree with each other → the place resolved
   to the wrong namesake.
2. anchor check — events whose place/name contains a macro toponym must lie
   within ANCHOR_KM of that region's anchor.
3. contextual re-geocode — flagged names are re-queried with limit=5 and the
   candidate nearest the context anchor wins; the fix is written into
   data/registry/places.json with source "disambiguated".

Usage: python3 qa_geo.py [--fix]   (without --fix: report only)
"""

import json
import math
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
OUTLIER_KM = 500
NEIGHBOR_AGREE_KM = 250
ANCHOR_KM = 500
# 八路军历史极限约120公里/日（且非直线）。超过即存疑；铁路/海运豁免。
MARCH_KMPD = 120
TRANSPORT = ("海运", "船运", "空运", "铁运", "车运", "输送", "乘车", "乘船", "入关", "登陆", "空投")

ANCHORS = {
    "海南": [19.7, 109.8], "台湾": [23.7, 121.0], "新疆": [42.0, 87.0],
    "西藏": [30.5, 91.0], "内蒙": [42.5, 112.0], "东北": [43.5, 124.5],
    "山东": [36.3, 118.0], "山西": [37.5, 112.3], "陕西": [35.5, 108.5],
    "陕北": [37.5, 109.5], "甘肃": [36.0, 104.0], "青海": [36.5, 96.0],
    "四川": [30.5, 103.0], "云南": [25.0, 102.0], "贵州": [26.5, 106.7],
    "广东": [23.3, 113.5], "广西": [23.5, 108.5], "福建": [26.0, 118.0],
    "浙江": [29.2, 120.5], "江西": [27.5, 115.5], "湖南": [27.7, 111.7],
    "湖北": [31.0, 112.3], "河南": [34.0, 113.5], "河北": [38.5, 115.5],
    "苏北": [33.8, 119.3], "苏中": [32.5, 120.2], "皖北": [33.0, 116.8],
    "大别山": [31.2, 115.5], "热河": [41.5, 118.5], "绥远": [40.8, 111.5],
}


def geo_km(a, b):
    dlat = (a[0] - b[0]) * 111
    dlng = (a[1] - b[1]) * 111 * math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot(dlat, dlng)


def kf_pos(k):
    return k["pos"]


def anchor_for(place, name=""):
    """Match macro toponyms conservatively: the place field, or the event name
    only when the anchor is a standalone region reference (海南岛战役 yes,
    东北庄战斗 no — 庄 shows it's a village name containing the anchor)."""
    for a, pos in ANCHORS.items():
        if a in place:
            i = place.find(a) + len(a)
            nxt = place[i:i + 1]
            if nxt in ("", "省", "岛", "地", "境", "南", "北", "西", "东", "（", "("):
                return a, pos
    for a, pos in ANCHORS.items():
        if name.startswith(a) and name[len(a):len(a) + 1] in ("岛", "省", "地", "战", "境", "剿"):
            return a, pos
    return None, None


def regeocode(name, anchor_pos):
    q = urllib.parse.urlencode({"q": name, "format": "json", "limit": 5, "countrycodes": "cn"})
    req = urllib.request.Request(f"https://nominatim.openstreetmap.org/search?{q}",
                                 headers={"User-Agent": "warplay-geoqa/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            hits = json.load(resp)
    except Exception:
        return None
    cands = [[round(float(h["lat"]), 3), round(float(h["lon"]), 3)] for h in hits]
    if not cands:
        return None
    return min(cands, key=lambda c: geo_km(c, anchor_pos))


def main():
    fix = "--fix" in sys.argv
    places_path = REPO / "data" / "registry" / "places.json"
    reg = json.loads(places_path.read_text(encoding="utf-8"))
    flagged = {}  # place name -> context anchor pos

    # pass 1: sandwich outliers in generated scenarios
    for sf in (REPO / "data" / "scenarios").glob("*.json"):
        s = json.loads(sf.read_text(encoding="utf-8"))
        for u in s["units"]:
            tr = u["track"]
            # endpoints: single-neighbor + median test
            if len(tr) >= 3:
                import statistics
                med = [statistics.median(k["pos"][0] for k in tr),
                       statistics.median(k["pos"][1] for k in tr)]
                for i in (0, len(tr) - 1):
                    nb = tr[1] if i == 0 else tr[-2]
                    m = kf_pos(tr[i])
                    if geo_km(m, kf_pos(nb)) > OUTLIER_KM and geo_km(m, med) > OUTLIER_KM:
                        print(f"[endpoint] {sf.stem} {u['name']} @{tr[i]['date']} pos={m}")
                        flagged[("kf", sf.stem, u["id"], i)] = (tr[i], med)
            # march-speed check: > MARCH_KMPD km/day is physically suspect
            def kf_day(k):
                d = k["date"]
                if isinstance(d, str):
                    return d, d
                return d["earliest"], d["latest"]
            from datetime import date as _date
            def to_ord(s):
                return _date.fromisoformat(s).toordinal()
            is_aggregate = u.get("echelon") == "front" or u.get("kind") == "hq"
            for i in range(1, len(tr)):
                if is_aggregate:
                    break  # 野战军/总部是聚合实体，代表分散兵力，不适用行军速度
                p0, p1 = kf_pos(tr[i - 1]), kf_pos(tr[i])
                e0, l0 = kf_day(tr[i - 1])
                e1, l1 = kf_day(tr[i])
                # most generous elapsed time the windows allow
                days = max(1, to_ord(l1) - to_ord(e0))
                speed = geo_km(p0, p1) / days
                note = (tr[i].get("note", "") + tr[i - 1].get("note", ""))
                if speed > MARCH_KMPD and not any(w in note for w in TRANSPORT):
                    # report-only: could be wrong place OR wrong date precision —
                    # poisoning the gazetteer here would nuke names that are
                    # correct elsewhere. The generator marks these inferred.
                    print(f"[speed] {sf.stem} {u['name']} {e0}->{e1} "
                          f"{geo_km(p0, p1):.0f}km/{days}d = {speed:.0f}km/日 note={tr[i].get('note','')[:30]}")
            for i in range(1, len(tr) - 1):
                a, m, c = kf_pos(tr[i - 1]), kf_pos(tr[i]), kf_pos(tr[i + 1])
                if geo_km(a, c) < NEIGHBOR_AGREE_KM and min(geo_km(m, a), geo_km(m, c)) > OUTLIER_KM:
                    # recover the offending place name via the fact ref
                    name = tr[i].get("note", "")[:20]
                    ctx = [(a[0] + c[0]) / 2, (a[1] + c[1]) / 2]
                    print(f"[track] {sf.stem} {u['name']} @{tr[i]['date']} pos={m} "
                          f"邻帧中点={[round(x,2) for x in ctx]} note={name}")
                    flagged[("kf", sf.stem, u["id"], i)] = (tr[i], ctx)

    # pass 2: anchor check on battles + events
    battles = [json.loads(l) for l in (REPO / "data" / "facts" / "battles.jsonl")
               .read_text(encoding="utf-8").splitlines() if l.strip()]
    for bt in battles:
        if not bt.get("pos"):
            continue
        aname, apos = anchor_for(bt.get("place", ""), bt["name"])
        if apos and geo_km(bt["pos"], apos) > ANCHOR_KM:
            print(f"[battle] {bt['name']} place={bt['place']} pos={bt['pos']} 应在{aname}附近")
            flagged[("place", bt["place"])] = (bt, apos)

    # pass 4: campaign-membership consistency — a unit fighting in 淮海 has no
    # business appearing in Sichuan that same week. Far-outside-bbox facts for
    # campaign members are ATTRIBUTION suspects (namesake units), reported for
    # registry review rather than auto-fixed.
    import importlib.util as _ilu
    spec = _ilu.spec_from_file_location("sg", Path(__file__).parent / "scenario_gen.py")
    sg = _ilu.module_from_spec(spec)
    spec.loader.exec_module(sg)
    facts = [json.loads(l) for l in (REPO / "data" / "facts" / "facts.jsonl")
             .read_text(encoding="utf-8").splitlines() if l.strip()]
    n_attr = 0
    for cname, cfg in sg.CONFIGS.items():
        if cfg.get("registry_only"):  # nationwide config carries no membership meaning
            continue
        lo, hi = cfg["period"]
        cb = cfg["bbox"]
        sf = REPO / "data" / "scenarios" / f"{cfg['id']}.json"
        if not sf.exists():
            continue
        members = {u.get("registryId") or "raw:" + u["name"]
                   for u in json.loads(sf.read_text(encoding="utf-8"))["units"]}
        center = [(cb[0] + cb[1]) / 2, (cb[2] + cb[3]) / 2]
        for f in facts:
            if f["unitId"] not in members or f["type"] == "command":
                continue
            if f["date"]["latest"] < lo or f["date"]["earliest"] > hi:
                continue
            p = f["place"].get("pos")
            if not p:
                continue
            inside = cb[0] - 2 <= p[0] <= cb[1] + 2 and cb[2] - 2 <= p[1] <= cb[3] + 2
            if not inside and geo_km(p, center) > 700:
                n_attr += 1
                print(f"[attribution] {cname}成员 {f['unitId']} @{f['date']['earliest']} "
                      f"在 {f['place'].get('name')} {p} — 疑似同名部队误归并 ({f['fid']})")
    if n_attr:
        print(f"-- {n_attr} attribution suspects（需 registry 别名审查，不自动修）")

    if not fix:
        print(f"\n{len(flagged)} flags. Run with --fix to disambiguate via Nominatim.")
        return

    # pass 3: contextual re-geocode
    fixed = 0
    for key, (obj, anchor_pos) in flagged.items():
        if key[0] == "place":
            name = key[1]
        else:
            # keyframe: find the place name through its factRef claim is unavailable here;
            # re-resolve by querying registry entries near the wrong pos is ambiguous — use
            # the fact store to find the record place
            name = find_place_for_fact(obj.get("factRefs", []))
        if not name:
            continue
        better = regeocode(name, anchor_pos)
        time.sleep(1.05)
        if better and geo_km(better, anchor_pos) < ANCHOR_KM * 1.5:
            reg["places"][name] = {"pos": better, "source": "disambiguated"}
            fixed += 1
            print(f"  fixed {name} -> {better}")
        else:
            reg["places"][name] = None  # poison: better absent than wrong
            fixed += 1
            print(f"  poisoned {name} (no plausible candidate)")
    places_path.write_text(json.dumps(reg, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{fixed} place entries updated — re-run merge + scenario_gen + ingest_battles.")


def find_place_for_fact(fids):
    if not fids:
        return None
    for line in (REPO / "data" / "facts" / "facts.jsonl").read_text(encoding="utf-8").splitlines():
        f = json.loads(line)
        if f["fid"] in fids:
            return (f["place"].get("name") or "").strip() or None
    return None


if __name__ == "__main__":
    main()
