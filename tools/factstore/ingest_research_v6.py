"""Ingest 解放战争考证_v6_最终汇总.csv (swarm answers to batchA r3 + batchD r3 + batchE 控制终局).

Row streams by case_id prefix:
  f-*      movement waypoints  -> kimi-waypoints-v6 records + fid overrides + gazetteer
  tail-*   post-track lineage  -> kimi-lifecycle-v6 records + registry terminal events
  head-*   pre-track lineage   -> kimi-lifecycle-v6 records (formation rows -> origin)
  zombie-* rebuild verdicts    -> registry rebirth (created) events
  isle-*   control verification-> control flips from explicit 控制/解放 statements
All rows: 易手记录 chains in 索引来源 merge into control_timelines.jsonl.
"""
import calendar
import csv
import json
import re
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
FACTS = REPO / "data" / "facts"
CSV = FACTS / "kimi_batches_v2" / "解放战争考证_v6_最终汇总.csv"
UNIT_TOKEN = re.compile(r"^[^ ，。]{2,20}(军|师|兵团|纵队|旅|总队|长官部|司令部)$")
PLACE_SUFFIX = re.compile(r"(登陆|地区|附近|一线|集结|方向)$")

TERM_PATTERNS = [  # order matters: annihilation beats reorganization wording
    (re.compile(r"被歼|全歼|覆没"), "destroyed"),
    (re.compile(r"起义|投诚"), "side-changed"),
    (re.compile(r"番号撤销|撤销番号"), "disbanded"),
    (re.compile(r"改编为|合编为|归建|并入|编入"), "merged-into"),
]
REBIRTH = re.compile(r"重建|重新成立|恢复成立|恢复.{0,4}番号")
CTRL_CHAIN = re.compile(r"(\d{4}-\d{2}-\d{2})→(pla|roc)")
ISLE_PLA = re.compile(r"解放军入城|宣告?和平解放|收复|攻克|由(人民)?解放军控制|稳固由解放军控制|解放$|解放[，。]")
ISLE_ROC = re.compile(r"由国民党军?控制|国民党军?[^，。]{0,8}(抢占|占领|驻守|重占)|阎锡山部[^，。]{0,8}抢占")
GENERIC = {"华东", "华北", "华中", "华南", "东北", "西北", "西南", "中原地区", "中原",
           "山东", "河南", "河北", "苏北", "胶东", "平津", "东北全境"}


def add_days(iso, n):
    from datetime import date, timedelta
    return (date.fromisoformat(iso) + timedelta(days=n)).isoformat()


def abs_days(a, b):
    from datetime import date
    aa = date.fromisoformat(a[:10] if len(a) >= 10 else a + "-15")
    bb = date.fromisoformat(b[:10] if len(b) >= 10 else b + "-15")
    return abs((aa - bb).days)


def pad_date(s):
    s = s.strip()
    s = re.sub(r"(-0?0)+$", "", s)  # v5 writes unknown day/month as -00
    if re.fullmatch(r"\d{4}", s):
        return {"earliest": f"{s}-01-01", "latest": f"{s}-12-31"}
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m:
        d = f"{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}"
        return {"earliest": d, "latest": d}
    m = re.fullmatch(r"(\d{4})-(\d{1,2})", s)
    if m:
        y, mo = int(m[1]), int(m[2])
        return {"earliest": f"{y}-{mo:02d}-01", "latest": f"{y}-{mo:02d}-{calendar.monthrange(y, mo)[1]}"}
    return None


def county_level(admin):
    return bool(re.search(r"[市县区旗盟]", admin))


def clean_toponym(name):
    name = name.strip()
    return (2 <= len(name) <= 8 and name not in GENERIC
            and not name.endswith(("解放区", "地区"))
            and not re.search(r"[0-9a-zA-Z，。、/ ]", name))


def parse_pos(r):
    try:
        return [round(float(r["纬度"]), 3), round(float(r["经度"]), 3)]
    except ValueError:
        return None  # multi-leg cells like "40.0→41.1→41.8" carry no single point


def main():
    import sys
    rows = list(csv.DictReader(open(CSV, encoding="utf-8-sig")))
    # case_ids in the CSV reference the fact table the batch was EXPORTED from
    # — pass that snapshot when facts.jsonl has since been re-merged
    facts_path = Path(sys.argv[1]) if len(sys.argv) > 1 else FACTS / "facts.jsonl"
    facts = {}
    for line in facts_path.read_text(encoding="utf-8").splitlines():
        f = json.loads(line)
        facts[f["fid"]] = f
    last_fact_day = defaultdict(str)
    for f in facts.values():
        if f["date"]["earliest"] > last_fact_day[f["unitId"]]:
            last_fact_day[f["unitId"]] = f["date"]["earliest"]

    reg_path = REPO / "data" / "registry" / "units.json"
    reg = json.loads(reg_path.read_text(encoding="utf-8"))
    reg_by_id = {u["id"]: u for u in reg["units"]}

    places_path = REPO / "data" / "registry" / "places.json"
    places = json.loads(places_path.read_text(encoding="utf-8"))
    PROTECTED = {"user-ruled", "manual", "manual-naval"}

    records, overrides, gaz_new, gaz_upd = [], [], 0, 0
    seen_rec = set()

    def add_gazetteer(name, pos, admin):
        nonlocal gaz_new, gaz_upd
        if not clean_toponym(name) or not county_level(admin):
            return
        cur = places["places"].get(name)
        if cur and cur.get("source") in PROTECTED:
            return
        entry = {"pos": pos, "source": "kimi-researched", "admin": admin}
        if cur is None or cur is False or not isinstance(cur, dict):
            places["places"][name] = entry
            gaz_new += 1
        elif cur.get("source") != "user-ruled":
            if [round(x, 2) for x in (cur.get("pos") or [0, 0])] != [round(x, 2) for x in pos]:
                gaz_upd += 1
            cur.update(entry)

    # current fact table for override fid translation (batch case_ids are era fids)
    cur_by_claim = defaultdict(list)
    for line in (FACTS / "facts.jsonl").read_text(encoding="utf-8").splitlines():
        f = json.loads(line)
        if f.get("claim"):
            cur_by_claim[(f.get("unitId") or "", f["claim"][:30])].append(f)

    def current_fid(orig):
        hits = cur_by_claim.get((orig.get("unitId") or "", (orig.get("claim") or "")[:30]), [])
        if len(hits) == 1:
            return hits[0]["fid"]
        best = [h for h in hits if h["date"]["earliest"] == orig["date"]["earliest"]]
        return best[0]["fid"] if len(best) == 1 else None

    # ---- f-* waypoints ----
    for r in rows:
        cid = r["case_id"].strip()
        if not cid.startswith("f-"):
            continue
        orig = facts.get(cid)
        if not orig:
            continue
        d = pad_date(r["节点日期"])
        if not d:
            continue
        pos = parse_pos(r)
        place = r["地名或事件"].strip()
        claim = r["简介"].strip()
        # 拆解版 rows may name their own subject: "第13军第4师 @ 秦皇岛登陆"
        # in the place column, or a unit designation prefixing the 简介
        unit = (orig.get("unitRaw") or "").strip()
        if "@" in place:
            u_part, p_part = (x.strip() for x in place.split("@", 1))
            if u_part:
                unit = u_part
            place = PLACE_SUFFIX.sub("", p_part).strip()
        else:
            prefix = claim.split(" ", 1)[0] if " " in claim else ""
            if UNIT_TOKEN.match(prefix):
                unit = prefix
        if claim.startswith(unit):
            claim = claim[len(unit):].strip(" ，,")
        claim = re.sub(r"（考证行军节点[^）]*）?$", "", claim).strip()
        key = (cid, d["earliest"], unit, place)
        if key in seen_rec:
            continue
        seen_rec.add(key)
        rec = {"type": "movement", "date": d, "unit": unit,
               "side": orig.get("side"), "place": place, "claim": claim[:160],
               "source": {"doc": "kimi-waypoints-v6", "page": None}, "confidence": "high"}
        if pos:
            rec["pos"] = pos
        records.append(rec)
        if pos:
            add_gazetteer(place, pos, r["今属行政区划"].strip())
            # a node about a DIFFERENT unit must not reposition the case fact
            if (unit == (orig.get("unitRaw") or "").strip()
                    and d["earliest"] == d["latest"]
                    and orig["date"]["earliest"] <= d["earliest"] <= orig["date"]["latest"]):
                nfid = current_fid(orig)
                if nfid:
                    overrides.append({"fid": nfid, "pos": pos, "by": "kimi-v6",
                                      "place": place, "reason": r["今属行政区划"].strip()[:40]})

    # ---- tail-* / head-* lineage ----
    term_patch, rebirth_patch = {}, {}
    for r in rows:
        cid = r["case_id"].strip()
        if not (cid.startswith("tail-") or cid.startswith("head-")):
            continue
        uid = cid.split("-", 1)[1]
        regu = reg_by_id.get(uid)
        if not regu:
            continue
        d = pad_date(r["节点日期"])
        if not d:
            continue
        claim = r["简介"].strip()
        pos = None
        if county_level(r["今属行政区划"]) and r["地名或事件"].strip() not in GENERIC:
            pos = parse_pos(r)
        typ = "formation" if (cid.startswith("head-") and re.search(r"成立|组建|编成|扩编", claim)) else "movement"
        rec = {"type": typ, "date": d, "unit": regu["names"][0], "side": regu.get("side"),
               "place": r["地名或事件"].strip(), "claim": claim[:160],
               "source": {"doc": "kimi-lifecycle-v6", "page": None}, "confidence": "high"}
        if pos:
            rec["pos"] = pos
            add_gazetteer(r["地名或事件"].strip(), pos, r["今属行政区划"].strip())
        records.append(rec)
        # terminal candidate: the earliest post-track row that ends this unit
        if cid.startswith("tail-"):
            for pat, ev in TERM_PATTERNS:
                if pat.search(claim):
                    day = d["earliest"]
                    # the ask was "去向" — a terminal-sounding row dated well
                    # before the unit's last known activity is about something else
                    last = last_fact_day.get(uid, "")
                    if last and day < add_days(last, -90):
                        break
                    # subject check: the row must be about THIS unit, not a
                    # subordinate or another force mentioned in passing
                    if not any(n in claim for n in regu["names"] if len(n) >= 4):
                        break
                    # 军区 spin-offs: "X军区部队改编为Y纵队" ends the detachment,
                    # not the district — only district-level mergers terminate it
                    if regu["names"][0].endswith("军区") and ev == "merged-into" \
                            and not re.search(r"军区(番号)?(并入|撤销|与.+合编为|改称)", claim):
                        break
                    # a renamed event near the same date means continuation via
                    # alias (纵队→军), not termination — don't cut the lineage
                    renames = [l["date"] for l in (regu.get("lifecycle") or [])
                               if l.get("event") == "renamed" and l.get("date")]
                    if ev == "merged-into" and any(abs_days(day, rd) <= 180 for rd in renames):
                        break
                    cur = term_patch.get(uid)
                    if not cur or day < cur[0]:
                        term_patch[uid] = (day, ev, claim[:80], r["索引来源"][:40])
                    break

    # ---- zombie-* rebirth verdicts ----
    for r in rows:
        cid = r["case_id"].strip()
        if not cid.startswith("zombie-"):
            continue
        orig = facts.get(cid[len("zombie-"):])
        if not orig:
            continue
        uid = orig["unitId"]
        claim = r["简介"]
        # "此非X番号恢复" is a negative verdict — the successor took a NEW
        # designation; only same-designation rebuilds open a segment
        regu_z = reg_by_id.get(uid)
        subj_ok = regu_z and any(n in claim for n in regu_z["names"] if len(n) >= 3)
        if REBIRTH.search(claim) and subj_ok and not re.search(r"[此并]非.{0,10}恢复", claim):
            d = pad_date(r["节点日期"])
            if d:
                cur = rebirth_patch.get(uid)
                if not cur or d["earliest"] < cur[0]:
                    rebirth_patch[uid] = (d["earliest"], r["简介"][:80], r["索引来源"][:40])

    n_term, n_rebirth = 0, 0
    for uid, (day, ev, note, src) in term_patch.items():
        regu = reg_by_id[uid]
        lcs = regu.setdefault("lifecycle", []) or []
        if any(l.get("event") in ("destroyed", "disbanded", "side-changed", "merged-into") for l in lcs):
            continue
        lcs.append({"date": day, "event": ev, "note": f"{note}（考证v6：{src}）"})
        regu["lifecycle"] = lcs
        n_term += 1
        print(f"  [terminal] {regu['names'][0]}: {day} {ev} — {note[:40]}")
    for uid, (day, note, src) in rebirth_patch.items():
        regu = reg_by_id.get(uid)
        if not regu:
            continue
        lcs = regu.setdefault("lifecycle", []) or []
        terms = [l["date"] for l in lcs if l.get("event") in ("destroyed", "disbanded", "side-changed", "merged-into")]
        if not terms or day <= min(terms):
            continue  # rebirth only makes sense after a terminal
        if any(l.get("event") == "created" and l["date"] > min(terms) for l in lcs):
            continue
        lcs.append({"date": day, "event": "created", "note": f"{note}（考证v6：{src}）"})
        regu["lifecycle"] = lcs
        n_rebirth += 1
        print(f"  [rebirth]  {regu['names'][0]}: {day} — {note[:40]}")

    # ---- control flips: 易手记录 chains + isle verdicts ----
    ctrl_path = FACTS / "control_timelines.jsonl"
    ctrl = {}
    for line in ctrl_path.read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        ctrl[rec["name"]] = rec
    n_chain_towns, n_flips = 0, 0

    def add_flips(town, pos, flips):
        nonlocal n_chain_towns, n_flips
        if not flips or not clean_toponym(town):
            return
        rec = ctrl.get(town)
        if not rec:
            if not pos:
                return  # a control dot needs a map position
            rec = {"name": town, "pos": pos, "control": [], "by": "kimi-control-research"}
            ctrl[town] = rec
            n_chain_towns += 1
        known = {(c["date"], c["side"]) for c in rec["control"]}
        added = False
        for day, side in flips:
            if (day, side) not in known:
                rec["control"].append({"date": day, "side": side})
                known.add((day, side))
                n_flips += 1
                added = True
        if added:
            rec["control"].sort(key=lambda c: c["date"])
            dedup = []
            for c in rec["control"]:
                if not dedup or dedup[-1]["side"] != c["side"]:
                    dedup.append(c)
            rec["control"] = dedup

    for r in rows:
        chain = CTRL_CHAIN.findall(r["索引来源"])
        if chain:
            pos = parse_pos(r)
            add_flips(r["地名或事件"].strip(), pos, chain)
    for r in rows:
        cid = r["case_id"].strip()
        if not cid.startswith("ctrlend-"):
            continue
        town = cid[len("ctrlend-"):]
        d = pad_date(r["节点日期"])
        if not d:
            continue
        intro = r["简介"].strip()
        side = "pla" if intro.startswith("[PLA]") else "roc" if intro.startswith("[ROC]") else None
        if not side:
            continue
        pos = parse_pos(r)
        add_flips(town, pos, [(d["earliest"], side)])
        print(f"  [ctrlend]  {town}: {d['earliest']} → {side}  ({intro[6:40]})")
    for r in rows:
        cid = r["case_id"].strip()
        if not cid.startswith("isle-"):
            continue
        town = cid[len("isle-"):]
        d = pad_date(r["节点日期"])
        if not d:
            continue
        side = None
        claim = r["简介"]
        # town-anchored first: "解放/攻克<town>" vs "国民党军…占领<town>"
        if re.search(rf"(解放|攻克|收复)[^，。]{{0,6}}{re.escape(town)}", claim):
            side = "pla"
        elif re.search(rf"国民党[^，。]{{0,12}}(占领|重占|抢占|进占)[^，。]{{0,6}}{re.escape(town)}", claim) \
                or re.search(rf"国民党[^，。]{{0,8}}控制{re.escape(town)}", claim):
            side = "roc"
        elif ISLE_PLA.search(claim):
            side = "pla"
        elif ISLE_ROC.search(claim):
            side = "roc"
        if side:
            pos = parse_pos(r)
            add_flips(town, pos, [(d["earliest"], side)])
            print(f"  [control]  {town}: {d['earliest']} → {side}  ({r['简介'][:36]})")

    # ---- write everything ----
    outdir = FACTS / "kimi-waypoints-v6"
    outdir.mkdir(exist_ok=True)
    with open(outdir / "records.jsonl", "w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    ov_path = FACTS / "position_overrides.jsonl"
    kept_lines = [line for line in ov_path.read_text(encoding="utf-8").splitlines()
                  if line.strip() and json.loads(line).get("by") != "kimi-v6"]
    with open(ov_path, "w", encoding="utf-8") as fh:
        for line in kept_lines:
            fh.write(line + "\n")
        for o in overrides:
            fh.write(json.dumps(o, ensure_ascii=False) + "\n")
    with open(ctrl_path, "w", encoding="utf-8") as fh:
        for rec in ctrl.values():
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    reg_path.write_text(json.dumps(reg, ensure_ascii=False, indent=1), encoding="utf-8")
    places_path.write_text(json.dumps(places, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"records: {len(records)} -> kimi-waypoints-v6 (lifecycle rows share the store)")
    print(f"overrides: +{len(overrides)}  gazetteer: +{gaz_new} new / {gaz_upd} moved")
    print(f"registry: +{n_term} terminal, +{n_rebirth} rebirth events")
    print(f"control: +{n_chain_towns} new towns, +{n_flips} flips (total {len(ctrl)})")


if __name__ == "__main__":
    main()
