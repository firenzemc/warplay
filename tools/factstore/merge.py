"""Cross-source fact merger: data/facts/*/records.jsonl -> data/facts/facts.jsonl.

Grouping key: registry unit + overlapping date window + same type + nearby
place. Consistent groups -> corroborated (date window intersected, sources
united). Inconsistent -> conflicted, resolved by authority ranking:
全国解放战争史 (jfzs1..jfzs5) wins unless >=2 independent other docs agree
against it (docs/DATA_ARCHITECTURE.md). No claim is deleted.
"""

import hashlib
import json
import math
from collections import defaultdict
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
FACTS_DIR = REPO / "data" / "facts"
AUTHORITY_DOCS = {"jfzs1", "jfzs2", "jfzs3", "jfzs4", "jfzs5"}
PLACE_KM = 40  # same-happening radius
# merge scope: the liberation war. Records outside are kept in per-doc
# stores (e.g. pla-zhanshi-1 turned out to be the 1927-37 volume) but
# excluded from this war's fact table.
SCOPE = ("1945-07-01", "1950-06-30")
# per-war scopes by doc prefix; default = liberation war
PACIFIC_DOCS = ("cf-trom", "wiki-midway", "janac", "navweaps", "ow-ww2", "midway")
PACIFIC_SCOPE = ("1941-11-01", "1945-09-30")
# 本版下线太平洋战场（USN 侧史料未达标准）：其记录不入事实表，midway 场景已归档。
# 恢复：置 False 并把 archive/midway-1942.json 移回 data/scenarios/。
PACIFIC_DISABLED = True


def load_registry():
    reg = json.loads((REPO / "data" / "registry" / "units.json").read_text(encoding="utf-8"))
    name_to_id, uid_side = {}, {}
    for u in reg["units"]:
        side = u.get("side", "")
        uid_side[u["id"]] = side
        for n in u["names"]:
            name_to_id[n] = u["id"]
            name_to_id[(n, side)] = u["id"]   # side-scoped: 国共同号部队安全区分
            if n.isascii():
                name_to_id[n.lower()] = u["id"]
    return name_to_id, uid_side


_ZH_DIGITS = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
              "六": 6, "七": 7, "八": 8, "九": 9}


def _zh_num_to_arabic(m):
    s = m.group(1)
    if s == "十":
        return "10"
    if "十" in s:
        tens, _, ones = s.partition("十")
        return str(_ZH_DIGITS.get(tens, 1) * 10 + (_ZH_DIGITS.get(ones, 0) if ones else 0))
    return str(_ZH_DIGITS[s])


def normalize_designation(name):
    """第十五军 -> 第15军: Chinese-numeral designations match registry aliases."""
    import re
    return re.sub(r"([一二三四五六七八九]?十[一二三四五六七八九]?|[一二三四五六七八九])(?=[军师纵旅团兵])",
                  _zh_num_to_arabic, name)


def resolve_unit(name, name_to_id: dict, side=None, uid_side=None) -> str | None:
    if not name:
        return None
    norm = normalize_designation(name)
    if norm != name:
        got = resolve_unit(norm, name_to_id, side, uid_side)
        if got:
            return got
    if side and (name, side) in name_to_id:
        return name_to_id[(name, side)]

    def side_ok(uid):
        # 国共同号部队（第1/7/39军…）：已知阵营的事实绝不落到对面单位
        return not (side and uid_side and uid_side.get(uid) and uid_side[uid] != side)

    if name in name_to_id and side_ok(name_to_id[name]):
        return name_to_id[name]
    if name.isascii() and name.lower() in name_to_id and side_ok(name_to_id[name.lower()]):
        return name_to_id[name.lower()]
    for n, uid in sorted(((k, v) for k, v in name_to_id.items() if isinstance(k, str)),
                         key=lambda x: -len(x[0])):
        if n.isascii():
            continue  # latin substrings are treacherous (ise ⊂ enterprise)
        if not side_ok(uid):
            continue  # cross-side substring is how 国民党军第13军 landed on 解放军13军
        if len(n) >= 2 and n in name:
            # "第16军" inside "第16军分区" is a different echelon, not a match
            tail = name[name.find(n) + len(n):]
            if tail.startswith(("分区", "区")):
                continue
            # institutions match by exact name only: "中共中央" inside
            # "中共中央东北局" must not drag 东北局 facts onto the 军委
            if uid.startswith("org") and n != name:
                continue
            return uid
    return None


def geo_km(a, b):
    dlat = (a[0] - b[0]) * 111
    dlng = (a[1] - b[1]) * 111 * math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot(dlat, dlng)


def overlaps(d1, d2):
    return d1["earliest"] <= d2["latest"] and d2["earliest"] <= d1["latest"]


def conflict_sig(claims):
    return hashlib.sha1("|".join(sorted(set(claims))).encode()).hexdigest()[:12]


def load_resolutions():
    f = FACTS_DIR / "resolutions.jsonl"
    if not f.exists():
        return {}
    return {r["sig"]: r for line in f.read_text(encoding="utf-8").splitlines()
            if line.strip() for r in [json.loads(line)]}


def main():
    name_to_id, uid_side = load_registry()
    resolutions = load_resolutions()
    places = json.loads((REPO / "data" / "registry" / "places.json").read_text(encoding="utf-8"))["places"]

    records, out_of_scope = [], 0
    for f in sorted(FACTS_DIR.glob("*/records.jsonl")):
        for line in f.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            d = r.get("date")
            if not (isinstance(d, dict) and d.get("earliest") and d.get("latest")):
                out_of_scope += 1  # undated records can't join the timeline
                continue
            doc = (r.get("source") or {}).get("doc", "")
            if PACIFIC_DISABLED and doc.startswith(PACIFIC_DOCS):
                out_of_scope += 1
                continue
            lo_s, hi_s = (PACIFIC_SCOPE if doc.startswith(PACIFIC_DOCS) else SCOPE)
            if d["latest"] < lo_s or d["earliest"] > hi_s:
                out_of_scope += 1
                continue
            if r.get("pos") and doc.startswith(PACIFIC_DOCS) and r["pos"][1] < 0:
                r["pos"] = [r["pos"][0], r["pos"][1] + 360]  # dateline-continuous
            # month-precision dates pad to a full day so every consumer can
            # parse (earliest -> 15th, mid-month convention)
            for k in ("earliest", "latest"):
                if len(d.get(k) or "") == 7:
                    d[k] = d[k] + "-15"
            records.append(r)

    # kimi-adjudicated designation overrides: (raw designation, fact date) ->
    # concrete unit. Applied before generic resolution so ambiguous bare
    # numbers (第四纵队...) land on the adjudicated unit for that date.
    desig_overrides = {}
    ov_path = REPO / "data" / "facts" / "designation_overrides.jsonl"
    if ov_path.exists():
        for line in ov_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                o = json.loads(line)
                desig_overrides[(o["raw"], o["date"])] = (o["unit"], o.get("side"))
    # kimi-adjudicated subject corrections (主体张冠李戴): a fact that landed
    # on the wrong unit, keyed by where it landed + when + where
    subj_overrides = {}
    sp = REPO / "data" / "facts" / "subject_overrides.jsonl"
    if sp.exists():
        for line in sp.read_text(encoding="utf-8").splitlines():
            if line.strip():
                o = json.loads(line)
                subj_overrides[(o["fromUnitId"], o["date"], o.get("place"))] = o["unit"]

    # bucket by (unitId, type); then cluster by date-overlap + place proximity
    buckets = defaultdict(list)
    unmatched_units = defaultdict(int)
    for r in records:
        raw_name = r.get("unit") or r.get("issuer") or ""
        ov = desig_overrides.get((raw_name, r["date"]["earliest"]))
        if ov:
            uid = resolve_unit(ov[0], name_to_id, ov[1] or r.get("side"), uid_side)
            if uid:
                if uid_side.get(uid):
                    r["side"] = uid_side[uid]  # adjudicated subject defines the side
                r["_uid"] = uid
                r["_pos"] = r.get("pos") or (places.get(r.get("place", "")) or {}).get("pos")
                buckets[(uid, r.get("type", "movement"))].append(r)
                continue
        uid = resolve_unit(raw_name, name_to_id, r.get("side"), uid_side)
        so = subj_overrides.get((uid, r["date"]["earliest"], (r.get("place") or "").strip() or None))
        if so:
            fixed = resolve_unit(so, name_to_id, None, uid_side)
            if fixed:
                uid = fixed
                if uid_side.get(uid):
                    r["side"] = uid_side[uid]
        if uid is None:
            unmatched_units[r.get("unit", "")] += 1
        r["_uid"] = uid or f"raw:{r.get('unit', '')}"
        r["_pos"] = r.get("pos") or (places.get(r.get("place", "")) or {}).get("pos")
        buckets[(r["_uid"], r.get("type", "movement"))].append(r)

    facts, n_conflict, seen_fids = [], 0, set()
    for (uid, typ), recs in sorted(buckets.items()):
        recs.sort(key=lambda r: r["date"]["earliest"])
        clusters = []
        for r in recs:
            home = None
            for c in clusters:
                if not any(overlaps(r["date"], x["date"]) for x in c):
                    continue
                # same-doc: date overlap suffices (splits of one narrative).
                # cross-doc: demand BOTH positions known and close — bare
                # namesake units (华野10纵 vs 东野10纵) otherwise collide.
                ok = True
                for x in c:
                    same_doc = x["source"]["doc"] == r["source"]["doc"]
                    if same_doc:
                        if r["_pos"] and x["_pos"] and geo_km(r["_pos"], x["_pos"]) >= PLACE_KM:
                            ok = False
                    elif not (r["_pos"] and x["_pos"] and geo_km(r["_pos"], x["_pos"]) < PLACE_KM):
                        ok = False
                    if not ok:
                        break
                if ok:
                    home = c
                    break
            (home.append(r) if home else clusters.append([r]))

        for c in clusters:
            # kimi research rounds are one agent re-asked, not independent
            # sources — they neither corroborate nor conflict with each other
            docs = {("kimi" if x["source"]["doc"].startswith("kimi") else x["source"]["doc"])
                    for x in c}
            earliest = max(x["date"]["earliest"] for x in c)
            latest = min(x["date"]["latest"] for x in c)
            if earliest > latest:  # windows touch via chain but don't all intersect
                earliest = min(x["date"]["earliest"] for x in c)
                latest = max(x["date"]["latest"] for x in c)
            claims = sorted({x["claim"] for x in c if x.get("claim")})
            conflicted = len(claims) > 1 and len(docs) > 1
            authority = [x for x in c if x["source"]["doc"] in AUTHORITY_DOCS]
            primary = authority[0] if authority else c[0]
            # content-addressed fid: stable across re-merges, so overrides and
            # research case_ids keyed by fid survive new records being ingested
            # (sequential fids drifted 94% in one merge and rotted the overrides)
            sig = f"{uid}|{typ}|{earliest}|{primary.get('place') or ''}|{(primary.get('claim') or '')[:40]}"
            fid = "f-" + hashlib.sha1(sig.encode()).hexdigest()[:10]
            while fid in seen_fids:
                fid += "x"
            seen_fids.add(fid)
            fact = {
                "fid": fid,
                "type": typ,
                "date": {"earliest": earliest, "latest": latest},
                "unitId": uid,
                "unitRaw": primary.get("unit"),
                "side": primary.get("side"),
                "action": primary.get("action"),
                "place": {"name": primary.get("place"), "pos": primary.get("_pos")},
                "claim": primary.get("claim", ""),
                **{k: primary[k] for k in ("issuer", "recipients", "docTitle", "numbers") if primary.get(k)},
                "sources": [x["source"] for x in c],
                "status": ("resolved" if conflicted and authority
                           else "conflicted" if conflicted
                           else "corroborated" if len(docs) > 1
                           else "single-source"),
            }
            if conflicted:
                sig = conflict_sig(claims)
                res = resolutions.get(sig)
                fact["conflict"] = {
                    "sig": sig,
                    "claims": [{"doc": x["source"]["doc"], "claim": x.get("claim", "")} for x in c],
                    "note": "authority=全国解放战争史" if authority else "待人工裁决",
                }
                if res:
                    fact["status"] = "resolved"
                    fact["conflict"]["note"] = f"人工裁决：{res.get('note', res['verdict'])}"
                    if res["verdict"].startswith("pick:"):
                        want = res["verdict"][5:]
                        picked = next((x for x in c if x["source"]["doc"] == want), None)
                        if picked:
                            fact["claim"] = picked.get("claim", "")
                    # verdict "complementary": keep primary claim, all sources stand
                elif not authority:
                    n_conflict += 1
            facts.append(fact)

    out = FACTS_DIR / "facts.jsonl"
    with open(out, "w", encoding="utf-8") as f:
        for fact in facts:
            f.write(json.dumps(fact, ensure_ascii=False) + "\n")

    by_status = defaultdict(int)
    for fact in facts:
        by_status[fact["status"]] += 1
    print(f"{len(records)} records -> {len(facts)} facts  {dict(by_status)}")
    top_unmatched = sorted(unmatched_units.items(), key=lambda x: -x[1])[:15]
    if top_unmatched:
        print("top unmatched units (registry 待扩充):")
        for name, cnt in top_unmatched:
            print(f"  {cnt:3d}  {name}")


if __name__ == "__main__":
    main()
