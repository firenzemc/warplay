"""Assemble the dongbei-1945 warplay scenario from extracted chronicle records.

records (extract_*.json) --map--> per-unit keyframes --geocode--> tracks
battles                  --dedupe/map--> events
Roster (unit metadata, lineage) is hand-curated below; everything else is data.
Diagnostics for every dropped record go to assemble_report.txt.
"""

import json
import re
from collections import defaultdict
from pathlib import Path

SCRATCH = Path(__file__).parent
OUT = Path(__file__).resolve().parents[2] / "data" / "scenarios" / "dongbei-1945.json"
PERIOD = ("1945-08-09", "1948-11-02")

# ---------------- roster ----------------
# (id, name, shortName, echelon, kind, commander, strength or None)
PLA = [
    ("pla-hq", "东北野战军总部", "东野总部", "front", "hq", "林彪（司令员）、罗荣桓（政委）", None),
    ("pla-1bt", "东野第1兵团部", "1兵团", "army-group", "hq", "萧劲光", None),
    ("pla-2bt", "东野第2兵团部", "2兵团", "army-group", "hq", "程子华", None),
    ("pla-1z", "第1纵队", "1纵", "corps", "infantry", "李天佑（前身：山东1、2师及万毅滨海支队）", 45000),
    ("pla-2z", "第2纵队", "2纵", "corps", "infantry", "刘震（前身：新四军第3师主力）", 45000),
    ("pla-3z", "第3纵队", "3纵", "corps", "infantry", "韩先楚（前身：山东3师及曾克林部）", 40000),
    ("pla-4z", "第4纵队", "4纵", "corps", "infantry", "吴克华（前身：胶东军区渡海部队）", 40000),
    ("pla-5z", "第5纵队", "5纵", "corps", "infantry", "万毅", 35000),
    ("pla-6z", "第6纵队", "6纵", "corps", "infantry", "洪学智（前身：新四军3师7旅、山东7师）", 40000),
    ("pla-7z", "第7纵队", "7纵", "corps", "infantry", "邓华", 35000),
    ("pla-8z", "第8纵队", "8纵", "corps", "infantry", "段苏权（出自冀察热辽部队）", 35000),
    ("pla-9z", "第9纵队", "9纵", "corps", "infantry", "詹才芳（出自冀察热辽部队）", 35000),
    ("pla-10z", "第10纵队", "10纵", "corps", "infantry", "梁兴初（前身含第359旅）", 35000),
    ("pla-11z", "第11纵队", "11纵", "corps", "infantry", "贺晋年", 30000),
    ("pla-12z", "第12纵队", "12纵", "corps", "infantry", "钟伟", 30000),
    ("pla-pz", "炮兵纵队", "炮纵", "corps", "artillery", "朱瑞（1948年10月牺牲）、苏进", 20000),
    ("pla-jrl", "冀察热辽军区部队", "冀察热辽", "army-group", "infantry", "李运昌、程子华", 80000),
    ("pla-liaodong", "辽东（南满）军区部队", "辽东军区", "army-group", "infantry", "肖华，后陈云、萧劲光", 60000),
]
ROC = [
    ("roc-hq", "东北保安司令长官部／东北剿总", "剿总", "front", "hq", "杜聿明 → 陈诚 → 卫立煌", None),
    ("roc-x1j", "新编第1军", "新1军", "corps", "infantry", "孙立人 → 潘裕昆", 30000),
    ("roc-x3j", "新编第3军", "新3军", "corps", "infantry", "龙天武", 25000),
    ("roc-x5j", "新编第5军", "新5军", "corps", "infantry", "陈林达", 20000),
    ("roc-x6j", "新编第6军", "新6军", "corps", "infantry", "廖耀湘 → 李涛", 30000),
    ("roc-x7j", "新编第7军", "新7军", "corps", "infantry", "李鸿", 30000),
    ("roc-13j", "第13军", "13军", "corps", "infantry", "石觉", 30000),
    ("roc-49j", "第49军", "49军", "corps", "infantry", "王铁汉", 25000),
    ("roc-52j", "第52军", "52军", "corps", "infantry", "赵公武 → 刘玉章", 30000),
    ("roc-53j", "第53军（沈阳守备）", "53军", "corps", "infantry", "周福成（后兼第8兵团司令）", 30000),
    ("roc-60j", "第60军", "60军", "corps", "infantry", "曾泽生", 30000),
    ("roc-71j", "第71军", "71军", "corps", "infantry", "陈明仁 → 向凤武", 30000),
    ("roc-93j", "第93军", "93军", "corps", "infantry", "卢浚泉（后兼第6兵团司令）", 30000),
    ("roc-fhj", "锦州指挥所（范汉杰集团）", "范汉杰集团", "army-group", "infantry", "范汉杰", 100000),
    ("roc-eastbt", "锦葫东进兵团", "东进兵团", "army-group", "infantry", "侯镜如（第17兵团）", 90000),
]
ROSTER = {u[0]: u for u in PLA + ROC}
SIDE = {u[0]: ("pla" if u[0].startswith("pla") else "roc") for u in PLA + ROC}

# fates the records may not state cleanly (roster overrides win)
FATES = {
    "roc-x5j": {"date": "1948-01-07", "type": "destroyed", "note": "冬季攻势中于公主屯被全歼，军长陈林达被俘"},
    "roc-fhj": {"date": "1948-10-15", "type": "destroyed", "note": "锦州失守，约10万守军被歼，范汉杰被俘"},
    "roc-93j": {"date": "1948-10-15", "type": "destroyed", "note": "随锦州陷落被歼，卢浚泉被俘"},
    "roc-60j": {"date": "1948-10-17", "type": "defected", "note": "曾泽生率部于长春起义"},
    "roc-x7j": {"date": "1948-10-19", "type": "surrendered", "note": "于长春放下武器，郑洞国投诚"},
    "roc-x1j": {"date": "1948-10-28", "type": "destroyed", "note": "随廖耀湘兵团覆灭于辽西"},
    "roc-x3j": {"date": "1948-10-28", "type": "destroyed", "note": "随廖耀湘兵团覆灭于辽西"},
    "roc-x6j": {"date": "1948-10-28", "type": "destroyed", "note": "随廖耀湘兵团覆灭于辽西"},
    "roc-71j": {"date": "1948-10-28", "type": "destroyed", "note": "随廖耀湘兵团覆灭于辽西"},
    "roc-49j": {"date": "1948-10-28", "type": "destroyed", "note": "随廖耀湘兵团覆灭于辽西"},
    "roc-53j": {"date": "1948-11-02", "type": "surrendered", "note": "沈阳解放，周福成部放下武器"},
    "roc-hq": {"date": "1948-11-02", "type": "destroyed", "note": "沈阳解放，剿总机构覆灭，卫立煌先期飞离"},
    "roc-52j": {"date": "1948-11-02", "type": "withdrawn", "note": "军部及一个师自营口海运撤逃，余部被歼"},
}

# ---------------- unit mapping ----------------
LIAO_BT = ["roc-x1j", "roc-x3j", "roc-x6j", "roc-71j", "roc-49j"]
OVERRIDES = {
    "东进、西进兵团": ["roc-eastbt"] + LIAO_BT,
    "第1兵团部、新7军等": ["roc-x7j"],
    "新7军、第60军各一部": ["roc-x7j", "roc-60j"],
    "锦州守军（第6兵团等2个军部7个师）": ["roc-fhj"],
    "国民党第94军一部": [],
}
KEYWORD_RULES = [
    # PLA lineages / aggregates (checked in order, first hit wins)
    (r"万毅|滨海支队|山东军区第1师|山东第1师|梁兴初|山东军区第2师|山东第2师|罗华生", ["pla-1z"]),
    (r"新四军第3师7旅", ["pla-6z"]),
    (r"新四军第3师|黄克诚", ["pla-2z"]),
    (r"山东军区第3师|鲁中|罗舜初|曾克林|16军分区", ["pla-3z"]),
    (r"胶东|吴克华|彭嘉庆", ["pla-4z"]),
    (r"山东第7师|渤海军区第7师|杨国夫", ["pla-6z"]),
    (r"第1师、第2师", ["pla-1z"]),
    (r"北满部队", ["pla-1z", "pla-2z", "pla-6z"]),
    (r"西满部队", ["pla-7z"]),
    (r"新22师", ["roc-x6j"]),
    (r"新编第5军", ["roc-x5j"]),
    (r"第?359旅|刘转连", ["pla-10z"]),
    (r"罗荣桓率|肖华率|前线指挥所", ["pla-hq"]),
    (r"冀察热辽|冀热辽|冀东部队|热河我军|热河独立师", ["pla-jrl"]),
    (r"辽东军区|辽东部队|南满部队|南满独立|辽南|肖华", ["pla-liaodong"]),
    (r"炮兵纵队|炮纵", ["pla-pz"]),
    (r"第1兵团", ["pla-1bt"]),
    (r"第2兵团", ["pla-2bt"]),
    # ROC HQ / groups
    (r"廖耀湘|廖兵团|西进兵团|第9兵团", LIAO_BT),
    (r"侯镜如|东进兵团|锦葫|锦西|第17兵团|第54军|第62军|第39军|第92军|独立第95师", ["roc-eastbt"]),
    (r"范汉杰|第6兵团|卢浚泉", ["roc-fhj"]),
    (r"周福成|第8兵团|沈阳守军|沈阳地区国民党军|沈阳以西", ["roc-53j"]),
    (r"杜聿明|东北行辕|剿总|保安司令|卫立煌|陈诚", ["roc-hq"]),
    (r"承德守军", ["roc-13j"]),
    (r"207师|许万寿", ["roc-x6j"]),
]
GENERIC = re.compile(
    r"^(国民党军?|东北国民党军|人民解放军|东北人民自治军|东北民主联军|东北人民解放军|"
    r"东北野战军|东北军区、东北野战军|东北野战军/东北军区|东北人民解放军各部|东北野战军主力|"
    r"东北民主联军部队|东北人民解放军部队)$"
)
DROP = re.compile(
    r"军区$|军区（|军区部队|田松|内蒙古|伊克昭|骑兵部队|姜鹏飞|新编第27军|警备第1旅|文年生|"
    r"三江人民自治军|吉林省军区|某纵队|独立第[0-9、\s]+师$|暂编第53师|骑兵旅|第9军$|山海关驻军"
)


def map_unit(s: str, side_hint: str | None) -> list[str]:
    s = s.strip()
    if s in OVERRIDES:
        return OVERRIDES[s]
    ids: list[str] = []
    for pat, targets in KEYWORD_RULES:
        if re.search(pat, s):
            ids += targets
            break
    # enumerations like "第3、4、7、8、9、11纵队" or "第1、2纵队及6纵17师"
    for grp in re.findall(r"第?((?:\d+[、，,\s]*)+)纵", s):
        for n in re.findall(r"\d+", grp):
            if 1 <= int(n) <= 12:
                ids.append(f"pla-{int(n)}z")
    for n in re.findall(r"新编?第?(\d)军?", s):
        if f"roc-x{n}j" in ROSTER:
            ids.append(f"roc-x{n}j")
    for n in re.findall(r"(?<!\d)(13|49|52|53|60|71|93)(?=军|、|，|\s|$)", s):
        ids.append(f"roc-{n}j")
    seen, out = set(), []
    for i in ids:
        if i not in seen:
            seen.add(i)
            out.append(i)
    return out


STATUS = {
    "组建": "idle", "改称": "idle", "整训": "idle",
    "进至": "moving", "渡海": "moving", "撤退": "moving",
    "攻占": "attacking", "作战": "attacking",
    "防御": "defending", "被歼": "attacking", "起义": "idle",
}

# hand gazetteer for places Nominatim couldn't resolve (filled after geocode run)
MANUAL_PLACES = json.loads((SCRATCH / "manual_places.json").read_text(encoding="utf-8")) \
    if (SCRATCH / "manual_places.json").exists() else {}


def main():
    places = json.loads((SCRATCH / "places.json").read_text(encoding="utf-8"))

    def resolve(place):
        if not place:
            return None
        place = place.strip()
        if place in MANUAL_PLACES:
            return MANUAL_PLACES[place]
        v = places.get(place)
        return v["pos"] if v else None

    records, battles = [], []
    for f in sorted(SCRATCH.glob("extract_*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        records += d.get("records", [])
        battles += d.get("battles", [])

    report = defaultdict(list)
    tracks = defaultdict(list)

    for r in records:
        d, unit = r.get("d", ""), r.get("unit", "")
        if not (PERIOD[0] <= d <= PERIOD[1]):
            report["out_of_period"].append(f"{d} {unit}")
            continue
        if GENERIC.match(unit) or DROP.search(unit):
            report["generic_or_dropped"].append(f"{d} {unit}")
            continue
        ids = map_unit(unit, r.get("side"))
        if not ids:
            report["unmapped_unit"].append(f"{d} {unit}")
            continue
        pos = resolve(r.get("place"))
        if pos is None:
            report["unresolved_place"].append(f"{d} {unit} @ {r.get('place')}")
            continue
        for uid in ids:
            tracks[uid].append({
                "date": d, "pos": pos,
                "status": STATUS.get(r.get("action", ""), "idle"),
                "note": (r.get("note") or "")[:80],
                "action": r.get("action", ""),
            })

    units = []
    for uid, meta in ROSTER.items():
        kfs = sorted(tracks.get(uid, []), key=lambda k: k["date"])
        merged = []
        for k in kfs:
            if merged and merged[-1]["date"] == k["date"]:
                if k["note"] and k["note"] not in merged[-1]["note"]:
                    merged[-1]["note"] = (merged[-1]["note"] + "；" + k["note"])[:120]
                continue
            merged.append(k)
        fate = FATES.get(uid)
        if fate:
            merged = [k for k in merged if k["date"] <= fate["date"]]
        if not merged:
            report["no_keyframes_unit"].append(uid)
            continue
        u = {
            "id": uid, "side": SIDE[uid], "name": meta[1], "shortName": meta[2],
            "echelon": meta[3], "kind": meta[4], "commander": meta[5],
            "track": [
                {"date": k["date"], "pos": k["pos"], "status": k["status"],
                 **({"note": k["note"]} if k["note"] else {})}
                for k in merged
            ],
        }
        if meta[6]:
            u["strength"] = meta[6]
        if fate:
            u["fate"] = fate
        units.append(u)

    # events: dedupe battles by normalized name
    DROP_EVENTS = {"察绥战役", "平汉战役（邯郸战役）", "三下江南四保临江战役（总计）",
                   "四保临江（临江保卫战）", "秀水河子战斗（彰武、法库间作战）"}
    RENAME_EVENTS = {"冬季攻势（本册截止仍在进行）": "冬季攻势"}
    events, seen = [], {}
    for b in sorted(battles, key=lambda b: b.get("start", "")):
        b["name"] = RENAME_EVENTS.get(b.get("name", "").strip(), b.get("name", ""))
        if b["name"] in DROP_EVENTS:
            continue
        name = re.sub(r"\s", "", b.get("name", ""))
        if not name or not b.get("start"):
            continue
        start = max(b["start"], PERIOD[0])
        end = b.get("end") or start
        if end > PERIOD[1]:
            end = PERIOD[1]
        if start > PERIOD[1]:
            report["event_out_of_period"].append(name)
            continue
        pos = resolve(b.get("place"))
        if pos is None:
            report["event_unresolved_place"].append(f"{name} @ {b.get('place')}")
            continue
        if name in seen:
            ex = seen[name]
            ex["start"] = min(ex["start"], start)
            ex["end"] = max(ex["end"], end)
            ex["importance"] = min(ex["importance"], int(b.get("importance", 2)))
            for us in b.get("units", []):
                for uid in map_unit(us, None):
                    if uid not in ex["units"]:
                        ex["units"].append(uid)
            if not ex.get("result") and b.get("result"):
                ex["result"] = b["result"][:80]
            continue
        ev_units = []
        for us in b.get("units", []):
            for uid in map_unit(us, None):
                if uid not in ev_units:
                    ev_units.append(uid)
        ev = {
            "id": f"ev-{len(events) + 1:02d}", "name": b["name"].strip(),
            "type": "battle", "start": start, "end": end, "pos": pos,
            "importance": int(b.get("importance", 2)),
            "units": ev_units,
            "description": "", "result": (b.get("result") or "")[:80],
        }
        seen[name] = ev
        events.append(ev)
    for ev in events:
        if ev["end"] == ev["start"]:
            del ev["end"]
        if not ev["description"]:
            del ev["description"]

    scenario = {
        "format": "warplay-scenario", "version": 1, "id": "dongbei-1945",
        "title": "东北解放战争", "titleEn": "Northeast China Campaign 1945-48",
        "period": {"start": PERIOD[0], "end": PERIOD[1]},
        "map": {"center": [42.5, 123.5], "zoom": 6},
        "summary": "1945年8月至1948年11月，中国共产党军队进军东北，历经初期争夺、四平保卫战、三下江南四保临江、夏秋冬季攻势，至辽沈战役解放东北全境，历时三年零四个月。本场景各部队调度依据《东北解放战争大事记》逐条整理，精确到纵队/军一级。",
        "sources": [
            "《东北解放战争大事记》（中共党史资料出版社，1987）——本场景数据主要来源，经 OCR 与结构化抽取",
            "军事科学院军事历史研究部《中国人民解放军全国解放战争史》（校核）",
        ],
        "symbology": "app6-simplified",
        "sides": [
            {"id": "pla", "name": "中国共产党军队（东北人民自治军→东北民主联军→东北野战军）", "color": "#C8362B"},
            {"id": "roc", "name": "国民党军（国民革命军）", "color": "#2B5DA8"},
        ],
        "units": units,
        "events": events,
        "phases": [
            {"name": "挺进东北", "start": "1945-08-09", "end": "1945-12-31"},
            {"name": "初期争夺与四平保卫战", "start": "1946-01-01", "end": "1946-06-30"},
            {"name": "南拉北打：三下江南、四保临江", "start": "1946-07-01", "end": "1947-04-30"},
            {"name": "战略反攻：夏、秋、冬季攻势", "start": "1947-05-01", "end": "1948-03-31"},
            {"name": "休整备战，围困长春", "start": "1948-04-01", "end": "1948-09-11"},
            {"name": "辽沈决战", "start": "1948-09-12", "end": "1948-11-02"},
        ],
    }
    OUT.write_text(json.dumps(scenario, ensure_ascii=False, indent=1), encoding="utf-8")

    lines = [f"units: {len(units)}, events: {len(events)}, "
             f"keyframes: {sum(len(u['track']) for u in units)}"]
    for k, v in sorted(report.items()):
        lines.append(f"\n## {k} ({len(v)})")
        lines += [f"  {x}" for x in v]
    (SCRATCH / "assemble_report.txt").write_text("\n".join(lines), encoding="utf-8")
    print(lines[0])
    for k, v in sorted(report.items()):
        print(f"{k}: {len(v)}")


if __name__ == "__main__":
    main()
