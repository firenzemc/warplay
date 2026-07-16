"""Generate a v2 scenario from the fact layer.

Selection: facts inside a time window + bbox → units (tracks with factRefs,
date windows, origins/fates) + commands (motivation layer). Events and phases
are seeded from a curated donor scenario when given — narrative curation
stays human; everything positional/temporal comes from facts.

Usage: python3 scenario_gen.py huaihai   (configs are declared below)
"""

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent

CONFIGS = {
    "huaihai": {
        "id": "huaihai-1948-v2",
        "title": "淮海战役",
        "titleEn": "Huaihai Campaign",
        "period": ("1948-10-25", "1949-01-10"),
        "bbox": (32.5, 35.6, 114.5, 119.5),
        "map": {"center": [33.95, 117.1], "zoom": 8},
        "donor_events": "huaihai-1948",
        "cmd_keywords": ["淮海", "徐州", "碾庄", "双堆集", "陈官庄", "黄百韬", "黄维",
                          "杜聿明", "宿县", "蚌埠", "徐蚌", "华东野战军", "中原野战军"],
        "summary": "由事实库自动生成的淮海战役势态：每个关键帧回链到史料页码（factRefs），"
                   "附作战命令动机层。与手工版《淮海战役》可对照观看。",
    },
    "liaoshen": {
        "id": "liaoshen-1948-v2",
        "title": "辽沈战役",
        "titleEn": "Liaoshen Campaign",
        "period": ("1948-09-01", "1948-11-02"),
        "bbox": (38.5, 46.5, 119.0, 127.5),
        "map": {"center": [41.5, 122.2], "zoom": 7},
        "donor_events": "liaoshen-1948",
        "cmd_keywords": ["辽沈", "锦州", "塔山", "黑山", "长春", "沈阳", "营口", "义县",
                          "廖耀湘", "范汉杰", "卫立煌", "东北野战军", "北宁", "锦西", "葫芦岛"],
        "summary": "由事实库自动生成的辽沈战役势态：关键帧回链史料页码（factRefs），"
                   "附作战命令动机层（含林彪文电）。与手工版《辽沈战役》可对照观看。",
    },
    "pingjin": {
        "id": "pingjin-1948-v2",
        "title": "平津战役",
        "titleEn": "Pingjin Campaign",
        "period": ("1948-11-23", "1949-01-31"),
        "bbox": (37.5, 42.0, 113.5, 119.5),
        "map": {"center": [40.0, 116.4], "zoom": 7},
        "donor_events": "pingjin-1948",
        "cmd_keywords": ["平津", "北平", "天津", "张家口", "新保安", "塘沽", "傅作义",
                          "陈长捷", "入关", "35军", "华北剿总"],
        "summary": "由事实库自动生成的平津战役势态：关键帧回链史料页码（factRefs），"
                   "附作战命令动机层。与手工版《平津战役》可对照观看。",
    },
    "quanguo": {
        "id": "quanguo-1945",
        "title": "全国解放战争",
        "titleEn": "Chinese Civil War 1945-1950",
        "period": ("1945-08-09", "1950-05-01"),
        "bbox": (18.0, 53.5, 97.0, 135.0),
        "map": {"center": [35.5, 114.0], "zoom": 5},
        # 战役手工版事件（含叙述与重要度）全部注入战争视图，战斗索引补余
        "donor_events": ["liaoshen-1948", "huaihai-1948", "pingjin-1948", "dongbei-1945"],
        "events_from_battles": True,
        "registry_only": True,
        "campaign_lenses": ["liaoshen", "huaihai", "pingjin"],
        "unit_min_facts": 5,
        "cmd_keywords": None,  # all commands
        "phases": [
            {"name": "接收与争夺（重庆谈判至全面内战）", "start": "1945-08-09", "end": "1946-06-25"},
            {"name": "战略防御", "start": "1946-06-26", "end": "1947-06-29"},
            {"name": "战略进攻（跃进中原、三军配合）", "start": "1947-06-30", "end": "1948-09-11"},
            {"name": "战略决战（辽沈、淮海、平津）", "start": "1948-09-12", "end": "1949-01-31"},
            {"name": "渡江与战略追歼", "start": "1949-02-01", "end": "1950-05-01"},
        ],
        "summary": "全国五大战场的解放战争全程势态，由事实库生成：野战军/纵队级部队调动、"
                   "非作战期部署（编制/整训/控制区），以及全国战斗索引。数据横跨上党战役至海南岛战役。",
    },
    "midway": {
        "id": "midway-1942",
        "title": "ミッドウェー海戦 / Battle of Midway",
        "titleEn": "Battle of Midway",
        "period": ("1942-05-20", "1942-06-15"),
        "bbox": (0.0, 60.0, 125.0, 215.0),
        "map": {"center": [30.0, 180.0], "zoom": 4},
        "donor_events": None,
        "registry_only": True,
        "unit_min_facts": 2,
        "track_min": 2,
        "cmd_keywords": None,
        "sides": [
            {"id": "ijn", "name": "大日本帝国海軍（日本海军）", "color": "#C8362B"},
            {"id": "usn", "name": "United States Navy（美国海军）", "color": "#2B5DA8"},
        ],
        "phases": [
            {"name": "出撃・展開", "start": "1942-05-20", "end": "1942-06-03"},
            {"name": "海戦（6月4-7日）", "start": "1942-06-04", "end": "1942-06-07"},
            {"name": "撤退・追撃", "start": "1942-06-08", "end": "1942-06-15"},
        ],
        "summary": "中途岛海战：由 combinedfleet TROM 逐日记录与战役 OOB 生成的双方舰队运动与交战。"
                   "图注为原始语言舰名（日文汉字/英文），点击查看中文译名、舰级与指挥官。",
    },
}

STATUS = {"进至": "moving", "渡海": "moving", "撤退": "moving", "追击": "moving",
          "攻占": "attacking", "作战": "attacking", "围歼": "attacking",
          "阻击": "defending", "防御": "defending", "组建": "idle", "改称": "idle",
          "整训": "idle", "被歼": "attacking", "起义": "idle"}
FATE_ACTION = {"被歼": "destroyed", "起义": "defected"}

GENERIC_PLACES = {"东北", "华北", "华东", "西北", "华中", "中原", "华南", "苏北", "苏中",
                  "鲁南", "鲁中", "冀东", "冀中", "热河", "绥远", "大别山", "山东", "山西",
                  "河南", "河北", "陕北", "东北全境", "全国", "胶东", "平北", "渤海", "晋南"}


def unplottable_place(name):
    """Region-scale or directional names have no point position."""
    return name in GENERIC_PLACES or name.endswith(("解放区", "地区", "方向", "沿线"))


def load_facts():
    return [json.loads(l) for l in
            (REPO / "data" / "facts" / "facts.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]


def load_registry():
    reg = json.loads((REPO / "data" / "registry" / "units.json").read_text(encoding="utf-8"))
    return {u["id"]: u for u in reg["units"]}


def date_key(d):
    return d["earliest"]


def as_scenario_date(d, lo=None, hi=None):
    e, l = d["earliest"], d["latest"]
    if lo:
        e, l = max(e, lo), min(l, hi)
        if e > l:
            e = l
    return e if e == l else {"earliest": e, "latest": l}


REGION_PRIORS = {
    "晋冀鲁豫": [36.0, 114.0], "晋察冀": [39.5, 114.5], "陕甘宁": [36.5, 109.0],
    "冀鲁豫": [35.8, 115.3], "冀南": [36.8, 114.8], "冀中": [38.5, 115.8],
    "冀东": [39.8, 118.5], "太行": [36.5, 113.5], "太岳": [36.2, 112.2],
    "胶东": [37.0, 120.5], "渤海": [37.5, 117.5], "鲁中": [36.2, 118.0],
    "鲁南": [35.0, 117.5], "苏中": [32.5, 120.2], "苏北": [33.8, 119.5],
    "晋绥": [38.5, 111.5], "华东": [34.5, 118.0], "中原": [33.5, 113.5],
    "东北": [43.5, 124.5], "西北": [36.0, 106.0], "华北": [39.0, 115.5],
    "山东": [36.3, 118.0], "华中": [32.5, 119.0], "西安": [34.3, 108.9],
    "徐州": [34.26, 117.19], "华南": [23.5, 113.0], "琼崖": [19.5, 109.8],
}


def home_anchor(name):
    for k, v in sorted(REGION_PRIORS.items(), key=lambda x: -len(x[0])):
        if k in name:
            return v
    return None


def geo_km(a, b):
    import math
    dlat = (a[0] - b[0]) * 111
    dlng = (a[1] - b[1]) * 111 * math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot(dlat, dlng)


ERA_MARKERS = [  # (marker in name, valid-from) — pick the era-correct designation
    ("东北人民自治军", "1945-10"), ("东北民主联军", "1946-01"),
    ("东北人民解放军", "1948-01"), ("东北野战军", "1948-08"),
    ("晋冀鲁豫野战军", "1946-06"), ("中原野战军", "1948-05"), ("第二野战军", "1949-02"),
    ("华东野战军", "1947-01"), ("第三野战军", "1949-02"),
    ("西北野战", "1947-07"), ("第一野战军", "1949-02"), ("第四野战军", "1949-03"),
]


def display_name(regu, window_start):
    """Choose the designation valid at the scenario window from names[]."""
    best, best_from = regu["names"][0], ""
    for n in regu["names"]:
        for marker, frm in ERA_MARKERS:
            if marker in n and frm <= window_start[:7] and frm > best_from and len(n) >= 6:
                best, best_from = n, frm
    return best


def unit_eras(regu, lo, hi, start_name):
    """Era-correct designations across the window, from lifecycle renames.

    Long scenarios span renames (东北人民自治军→民主联军→东北野战军); the
    display name must switch with the timeline, mirroring place-label eras.
    """
    evs = sorted((l for l in (regu.get("lifecycle") or [])
                  if l.get("event") == "renamed" and l.get("date")),
                 key=lambda l: l["date"])
    eras = [{"from": lo, "name": start_name}]
    for l in evs:
        if not (lo < l["date"] <= hi):
            continue
        to = (l.get("to") or "").split("（")[0].strip()
        if not to:
            continue
        # resolve against registry aliases; keep the 总部 variant when the
        # unit is displayed as a headquarters
        wants_hq = start_name.endswith("总部")
        cand = next((n for n in ((to + "总部", to) if wants_hq else (to,))
                     if n in regu["names"]), None) \
            or next((n for n in regu["names"] if to in n), None)
        if cand and cand != eras[-1]["name"]:
            eras.append({"from": l["date"], "name": cand})
    return eras if len(eras) > 1 else None


def commander_for(regu, window):
    names = []
    for c in (regu.get("commanders") or []):
        if c.get("from") and c["from"][:7] > window[1][:7]:
            continue
        if c.get("to") and c["to"][:7] < window[0][:7]:
            continue
        names.append(c["name"] + (f"（{c.get('role','')}）" if c.get("role") else ""))
    return "、".join(names[:3]) or None


TERMINAL_EVENTS = {"destroyed", "disbanded", "side-changed", "merged-into", "left-theater"}
FATE_TYPE = {"destroyed": "destroyed", "side-changed": "defected",
             "disbanded": "disbanded", "merged-into": "disbanded",
             "left-theater": "withdrawn"}


def incarnation_segments(regu):
    """Split a designation's lifecycle into incarnations. 整74师 died at
    孟良崮 and was rebuilt four months later — post-rebuild facts belong to a
    second scenario unit, and facts in the dead zone between a terminal event
    and the next created event belong to neither (宁缺勿错)."""
    lcs = sorted((regu or {}).get("lifecycle") or [], key=lambda l: l.get("date") or "")
    segs, start, created = [], None, None
    for lc in lcs:
        if lc.get("event") == "created" and start is None:
            start, created = lc["date"], lc
        elif lc.get("event") in TERMINAL_EVENTS and not (start is None and segs):
            # first incarnation stays open-ended below: registry created dates
            # are often approximate and must not shed slightly-earlier facts
            segs.append((start if segs else None, lc["date"], created, lc, len(segs)))
            start, created = None, None
    if start is not None or not segs:
        segs.append((start if segs else None, None, created, None, len(segs)))
    return segs


def seg_contains(seg, f):
    d = f["date"]["earliest"]
    return (seg[0] is None or d >= seg[0]) and (seg[1] is None or d <= seg[1])


REVIEW_QUEUE = []


def main():
    cfg = CONFIGS[sys.argv[1]]
    lo, hi = cfg["period"]
    b = cfg["bbox"]
    facts = load_facts()
    registry = load_registry()

    def in_window(f):
        return not (f["date"]["latest"] < lo or f["date"]["earliest"] > hi)

    def in_bbox(f):
        p = f["place"].get("pos")
        return p and b[0] <= p[0] <= b[1] and b[2] <= p[1] <= b[3]

    TRACK_TYPES = {"movement", "battle", "formation", "dissolution"}
    buckets = defaultdict(list)
    for f in facts:
        if f["type"] not in TRACK_TYPES or not in_window(f) or not in_bbox(f):
            continue
        buckets[f["unitId"]].append(f)

    units, unit_names = [], {}
    min_facts = cfg.get("unit_min_facts", 3)
    seg_jobs = []
    for uid, fs in sorted(buckets.items(), key=lambda kv: -len(kv[1])):
        if uid.startswith("raw:国民党军") or uid == "raw:":
            continue
        if cfg.get("registry_only") and uid.startswith("raw:"):
            continue
        fs.sort(key=lambda f: date_key(f["date"]))
        for seg in incarnation_segments(registry.get(uid)):
            seg_fs = [f for f in fs if seg_contains(seg, f)]
            if len(seg_fs) >= min_facts:
                seg_jobs.append((uid, seg_fs, seg))
    for uid, fs, seg in seg_jobs:
        regu = registry.get(uid)
        raw = uid.startswith("raw:")
        name = (display_name(regu, lo) if regu else uid[4:])
        if seg[4] > 0:
            name = f"{name}（重建）"
        allowed = {s["id"] for s in cfg.get("sides", [])} or {"pla", "roc"}
        side = (regu["side"] if regu else (Counter(f.get("side") for f in fs).most_common(1)[0][0] or ""))
        if side not in allowed:
            continue
        ech = regu["echelon"] if regu else (
            "army-group" if "兵团" in name else
            "corps" if ("纵队" in name or "军" in name) else "other")
        sid = uid.replace("raw:", "r-")[:40].replace(":", "-")
        if seg[4] > 0:
            sid = f"{sid}-r{seg[4] + 1}"
        # 位置解析层：多候选 + 行军物理约束（120km/日，海军1400；铁运/海运豁免）
        places_reg = getattr(main, "_places", None)
        if places_reg is None:
            places_reg = json.loads((REPO / "data" / "registry" / "places.json").read_text(encoding="utf-8"))["places"]
            main._places = places_reg
        overrides = getattr(main, "_overrides", None)
        if overrides is None:
            overrides = {}
            op = REPO / "data" / "facts" / "position_overrides.jsonl"
            if op.exists():
                for line in op.read_text(encoding="utf-8").splitlines():
                    if line.strip():
                        o = json.loads(line)
                        overrides[o["fid"]] = o["pos"]
            main._overrides = overrides
        TRANSPORT_KW = ("海运", "船运", "空运", "铁运", "车运", "输送", "乘车", "乘船", "入关", "登陆", "空投", "军舰", "舰运", "渡海")
        is_naval = bool(regu and regu.get("domain") == "naval")
        # 层级定位规则：指挥机关的位置=指挥部驻地，不被下属部队的作战地点拖拽
        import re as _re2
        is_organ = (u_kind_hq := (regu and regu.get("echelon") == "front")) or                    _re2.search(r"总部|指挥部|绥靖公署|剿总|行辕|司令部", name)
        HQ_SIGNAL = _re2.compile(r"驻|进驻|移驻|指挥所|指挥部|司令部|抵达|进至|到达|移至|迁|转移|召开军事会议")
        kmpd = 1400 if is_naval else 120
        anchor = None if is_naval else home_anchor(name)
        dropped = 0

        def cands_of(f):
            out = []
            ov = overrides.get(f["fid"])
            if ov:
                out.append(ov)  # 人工/裁决核定的位置优先
            if f["place"].get("pos"):
                out.append(f["place"]["pos"])
            entry = places_reg.get((f["place"].get("name") or "").strip()) or {}
            for c in (entry.get("candidates") or []):
                if c not in out:
                    out.append(c)
            return out

        track, fate, origin = [], None, None
        used_days = set()
        prev_pos, prev_ord = None, None
        from datetime import date as _d
        for f in fs:
            sd = as_scenario_date(f["date"], lo, hi)
            day = sd if isinstance(sd, str) else sd["earliest"]
            if day in used_days:
                continue
            used_days.add(day)
            if f["type"] == "dissolution" or f.get("action") in FATE_ACTION:
                claim = f.get("claim", "")
                # a subordinate's revolt or a redesignation must not end the
                # parent: the claim has to name THIS unit, and a rename event
                # near the date means continuation under a new designation
                subj_ok = (not regu) or any(n in claim for n in regu["names"] if len(n) >= 3)
                renames = [l["date"] for l in ((regu or {}).get("lifecycle") or [])
                           if l.get("event") == "renamed" and l.get("date")]
                near_rename = any(abs(_d.fromisoformat(f["date"]["earliest"]).toordinal()
                                      - _d.fromisoformat(rd[:10] if len(rd) >= 10 else rd + "-15").toordinal()) <= 90
                                  for rd in renames)
                if subj_ok and not near_rename:
                    fate = {"date": as_scenario_date(f["date"], lo, hi),
                            "type": FATE_ACTION.get(f.get("action"), "destroyed"),
                            "note": claim[:80]}
                    break
                # otherwise fall through: the fact still informs the track
            if f["type"] == "formation" and not track:
                origin = {"date": as_scenario_date(f["date"], lo, hi), "type": "created", "note": f["claim"][:80]}
            if is_organ and not HQ_SIGNAL.search(f.get("claim", "")):
                continue  # 指挥机关：无驻地信号的（下属作战描写）不生成位置
            if unplottable_place((f["place"].get("name") or "").strip()):
                continue  # 泛地域/方位短语（"东北"、"北宁线方向"）不生成定位帧
            cands = cands_of(f)
            if not cands:
                continue
            cur_ord = _d.fromisoformat(f["date"]["latest"]).toordinal()
            slack = 5.0 if any(w in f.get("claim", "") for w in TRANSPORT_KW) else 1.5
            if prev_pos is None:
                pos = min(cands, key=lambda c: geo_km(c, anchor)) if anchor else cands[0]
                # birth-region rejection only binds 军区/地方部队 — field armies
                # redeploy (东野入关 units legitimately first appear in 华北)
                if anchor and "军区" in name and geo_km(pos, anchor) > 600:
                    dropped += 1
                    REVIEW_QUEUE.append({"reason": "anchor-mismatch", "unit": name, "unitId": uid,
                                         "date": f["date"]["earliest"], "place": f["place"].get("name"),
                                         "cands": cands[:3], "anchor": anchor,
                                         "claim": f["claim"][:60], "factRefs": [f["fid"]]})
                    continue  # 军区部队不会出生在600km外——宁缺勿错
            else:
                days = max(1, cur_ord - prev_ord)
                # 战区禁闭：长空窗不等于无限可达
                reach = min(days * kmpd, 600 if not is_naval else 5000) * slack
                reachable = [c for c in cands if geo_km(c, prev_pos) <= reach]
                if not reachable:
                    dropped += 1
                    REVIEW_QUEUE.append({"reason": "unreachable", "unit": name, "unitId": uid,
                                         "date": f["date"]["earliest"], "place": f["place"].get("name"),
                                         "cands": cands[:3], "prev": prev_pos, "days": days,
                                         "claim": f["claim"][:60], "factRefs": [f["fid"]]})
                    continue  # 物理不可达，丢弃该帧
                pos = min(reachable, key=lambda c: geo_km(c, prev_pos))
                big_jump = geo_km(pos, prev_pos) > 200 and slack < 5 and not is_naval
            kf = {"date": as_scenario_date(f["date"], lo, hi), "pos": pos,
                  "status": STATUS.get(f.get("action"), "moving"),
                  "note": f["claim"][:100], "factRefs": [f["fid"]]}
            if prev_pos is not None and locals().get("big_jump"):
                kf["inferred"] = True  # 数百公里级跳变默认存疑，待核查
            track.append(kf)
            prev_pos, prev_ord = pos, _d.fromisoformat(f["date"]["earliest"]).toordinal()
        if len(track) < cfg.get("track_min", 3):
            if uid.endswith("-v7") or uid.endswith("-v7u"):
                print(f"    [v7-debug] {uid} {name}: track={len(track)} dropped={dropped} facts={len(fs)}")
            continue
        if dropped:
            print(f"    [物理约束] {name}: 丢弃 {dropped} 帧不可达位置")
        if len(track) > 28:  # thin dense tracks, keep first/last
            step = len(track) / 28
            track = [track[int(i * step)] for i in range(27)] + [track[-1]]
        def shorten(n):
            return (n.replace("华东野战军", "华野").replace("中原野战军", "中野")
                     .replace("东北野战军", "东野")
                     .replace("中国人民解放军", "解放军"))[:14]
        short = shorten(name)
        if regu and regu.get("domain") == "naval":
            short = name.replace("USS ", "")[:14]  # 图注：原始语言舰名，译名进弹窗
        u = {"id": sid, "side": side, "name": name,
             "shortName": short,
             "echelon": ech if ech in ("front", "army-group", "corps", "division", "other") else "other",
             "kind": ("naval" if (regu and regu.get("domain") == "naval")
                      else "hq" if (regu and regu.get("echelon") == "front") else "infantry"),
             "track": track}
        if regu:
            u["registryId"] = uid
            eras = unit_eras(regu, lo, hi, name)
            if eras:
                for e in eras:
                    e["short"] = shorten(e["name"])
                u["eras"] = eras
            if regu.get("nameZh"):
                u["nameZh"] = regu["nameZh"]
            attrs = regu.get("attributes") or {}
            if attrs.get("type"):
                u["typeCode"] = attrs["type"]
            if attrs.get("hull"):
                u["hull"] = attrs["hull"]
            if attrs.get("class"):
                u["shipClass"] = attrs["class"]
            cmd = commander_for(regu, (lo, hi))
            if cmd:
                u["commander"] = cmd
            staff = [c for c in (regu.get("commanders") or [])
                     if not (c.get("from") and c["from"][:7] > hi[:7])
                     and not (c.get("to") and c["to"][:7] < lo[:7])][:8]
            if staff:
                u["commanders"] = staff
        if not origin and seg[2] and lo <= seg[2]["date"] <= hi:
            origin = {"date": seg[2]["date"], "type": "created",
                      "note": (seg[2].get("note") or "")[:80]}
        if origin:
            u["origin"] = origin
        if not fate and seg[3] and lo <= seg[3]["date"] <= hi:
            fate = {"date": seg[3]["date"], "type": FATE_TYPE[seg[3]["event"]],
                    "note": (seg[3].get("note") or "")[:80]}
        if fate:
            fd = fate["date"] if isinstance(fate["date"], str) else fate["date"]["latest"]
            # rebuilt namesakes (e.g. 胡琏1949年重建12兵团) otherwise haunt the dead unit
            u["track"] = [k for k in u["track"]
                          if (k["date"] if isinstance(k["date"], str) else k["date"]["earliest"]) <= fd]
            if len(u["track"]) < 3:
                fate = None
                u["track"] = track
            else:
                u["fate"] = fate
        units.append(u)
        unit_names[sid] = name

    # commands: motivation layer
    commands = []
    for f in facts:
        if f["type"] != "command" or not in_window(f):
            continue
        txt = f.get("claim", "") + " ".join(f.get("recipients", []) or []) + (f.get("docTitle") or "")
        if cfg.get("cmd_keywords") and not any(k in txt for k in cfg["cmd_keywords"]):
            continue
        CMD_ALIAS = {"刘邓": "晋冀鲁豫野战军指挥部", "刘伯承": "晋冀鲁豫野战军指挥部",
                     "邓小平": "晋冀鲁豫野战军指挥部", "陈邓": "晋冀鲁豫野战军指挥部",
                     "粟裕": "华东野战军总部", "粟张": "华东野战军总部", "粟陈张": "华东野战军总部",
                     "谭震林": "华东野战军总部", "陈毅": "华东野战军总部", "华野": "华东野战军总部",
                     "中野": "晋冀鲁豫野战军指挥部", "总前委": "晋冀鲁豫野战军指挥部",
                     "杜聿明": "徐州剿匪总司令部", "刘峙": "徐州剿匪总司令部"}
        recipients = []
        for r in (f.get("recipients") or []):
            hit = None
            for sid, name in unit_names.items():
                if name in r or r in name:
                    hit = sid
                    break
            if not hit:
                for alias, target in CMD_ALIAS.items():
                    if alias in r:
                        hit = next((sid for sid, nm in unit_names.items() if nm == target), None)
                        break
            if hit and hit not in recipients:
                recipients.append(hit)
        # 指令向量：从命令要旨提取目标地点 → 受令部队的行动 vector
        vector = None
        places_all = getattr(main, "_places", None)
        if places_all is None:
            places_all = json.loads((REPO / "data" / "registry" / "places.json").read_text(encoding="utf-8"))["places"]
            main._places = places_all
        BAD_TARGETS = {"和平", "中央", "人民", "建国", "民主", "团结", "全国", "联合",
                       "停战", "会师", "前线", "根据地", "解放区", "大军", "主力"}
        sid_recips = [r for r in recipients if r in unit_names]
        if sid_recips:
            best = None
            for nname, v in places_all.items():
                if (v and v.get("pos") and 2 <= len(nname) <= 6 and nname not in BAD_TARGETS
                        and nname in f.get("claim", "")):
                    if best is None or len(nname) > len(best[0]):
                        best = (nname, v["pos"])
            if best:
                vector = {"target": best[1], "targetName": best[0]}
        commands.append({**({"vector": vector} if vector else {}),
                         "date": as_scenario_date(f["date"], lo, hi),
                         "issuer": f.get("issuer") or f.get("unitRaw") or "",
                         "recipients": recipients or (f.get("recipients") or [])[:3],
                         **({"title": f["docTitle"]} if f.get("docTitle") else {}),
                         "claim": f["claim"][:120],
                         "source": f["sources"][0]})
    commands.sort(key=lambda c: c["date"] if isinstance(c["date"], str) else c["date"]["earliest"])

    # places: control-change markers from capture facts (占领点)
    import re as _re
    CAPTURE = _re.compile(r"攻占|攻克|解放|收复|占领|克复")
    control = {}
    for f in facts:
        if not in_window(f) or not in_bbox(f) or f["type"] == "command":
            continue
        name = (f["place"].get("name") or "").strip()
        if not name or len(name) > 8 or not f["place"].get("pos"):
            continue
        if unplottable_place(name):
            continue
        # 控制点只到城市/区域级：高地、村落、桥梁等战术地物的"占领"是暂态，不上图
        if _re.search(r"高地|阵地|据点|车站|渡口|机场|窝棚|桥|圩$|集$|庄$|村$|寨$|屯$|沟$|洼$|崮|坨|铺$|楼$", name):
            continue
        if len(name) >= 3 and _re.search(r"[山岭峰岗坡梁]$", name):
            continue
        if f.get("action") != "攻占" and not CAPTURE.search(f.get("claim", "")[:30]):
            continue
        side = f.get("side")
        if side not in ("pla", "roc"):
            continue
        # 事实的 side 是主语部队的阵营，控制点要的是攻占方：败方主语的
        # "X解放/放弃X" 类记载攻占方相反（语料均为解放战争史，敌=roc）
        c30 = f.get("claim", "")[:40]
        if _re.search(r"(解放军|我军|人民解放军|华野|东野|中野|西野)[^，。]{0,10}(攻占|攻克|占领|解放|收复)", c30):
            side = "pla"
        elif _re.search(r"国民党[^，。]{0,12}(占领|进占|重占|抢占)", c30):
            side = "roc"
        elif _re.search(r"和平解放|解放[，。]|解放$", c30):
            side = "pla"
        elif side == "roc" and _re.search(r"放弃|撤离|撤出|被歼|被攻占|失守|歼灭?守敌", c30):
            side = "pla"
        d = as_scenario_date(f["date"], lo, hi)
        day = d if isinstance(d, str) else d["earliest"]
        control.setdefault(name, {"pos": f["place"]["pos"], "events": []})
        control[name]["events"].append((day, d, side, f["claim"][:60], f["fid"]))
    # 考证控制真值表优先（治单侧记载偏差）
    researched = {}
    ct = REPO / "data" / "facts" / "control_timelines.jsonl"
    if ct.exists():
        for line in ct.read_text(encoding="utf-8").splitlines():
            if line.strip():
                t = json.loads(line)
                researched[t["name"]] = t
    places = []
    for name, tl in researched.items():
        seq = [{"date": c["date"], "side": c["side"], "note": "考证控制史"}
               for c in tl["control"] if lo <= c["date"] <= hi and c["side"] in {s["id"] for s in (cfg.get("sides") or [{"id":"pla"},{"id":"roc"}])}]
        dedup = []
        for c in seq:
            if not dedup or dedup[-1]["side"] != c["side"]:
                dedup.append(c)
        if dedup:
            places.append({"name": name, "pos": tl["pos"], "control": dedup})
    for name, info in control.items():
        if name in researched:
            continue
        evs = sorted(info["events"], key=lambda e: e[0])
        seq, last_side = [], None
        for day, d, side, claim, fid in evs:
            if side == last_side:
                continue
            seq.append({"date": d, "side": side, "note": claim, "factRefs": [fid]})
            last_side = side
        if seq:
            places.append({"name": name, "pos": info["pos"], "control": seq})
    places.sort(key=lambda pl: -len(pl["control"]))
    if len(places) > 400:
        places = places[:400]

    events, donor = [], None
    donors = cfg.get("donor_events") or []
    if isinstance(donors, str):
        donors = [donors]
    seen_names, seen_ids = set(), set()
    for name in donors:
        donor_path = REPO / "data" / "scenarios" / "archive" / f"{name}.json"
        if not donor_path.exists():
            donor_path = REPO / "data" / "scenarios" / f"{name}.json"
        d = json.loads(donor_path.read_text(encoding="utf-8"))
        donor = donor or d
        for e in d["events"]:
            if not (lo <= e["start"] <= hi) or e["name"] in seen_names:
                continue
            seen_names.add(e["name"])
            eid = e["id"] if e["id"] not in seen_ids else f"{name}-{e['id']}"
            seen_ids.add(eid)
            events.append({**e, "id": eid, "units": []})  # unit ids differ in this scenario
    if cfg.get("events_from_battles"):
        seen_ev = set()
        def dup_of_donor(bt_name):
            return any(dn in bt_name or bt_name in dn for dn in seen_names if len(dn) >= 3)
        for line in (REPO / "data" / "facts" / "battles.jsonl").read_text(encoding="utf-8").splitlines():
            bt = json.loads(line)
            if not bt.get("pos") or not (lo <= bt["start"] <= hi):
                continue
            if bt["importance"] > 2 and len(bt["docs"]) < 2:
                continue  # minor single-source skirmishes stay in the index only
            if not (b[0] <= bt["pos"][0] <= b[1] and b[2] <= bt["pos"][1] <= b[3]):
                continue
            key = bt["name"]
            if key in seen_ev or dup_of_donor(key):
                continue  # curated donor narration outranks the index stub
            seen_ev.add(key)
            events.append({"id": f"bt-{len(events)+1:03d}", "name": bt["name"], "type": "battle",
                           "start": bt["start"], "end": min(bt["end"], hi), "pos": bt["pos"],
                           "importance": bt["importance"], "units": [],
                           "description": "", "result": bt.get("result", "")[:80]})
        for e in events:
            if not e.get("description"):
                e.pop("description", None)
            if e.get("end") == e["start"]:
                e.pop("end", None)
        events.sort(key=lambda e: e["start"])

    # 历史地名层：史料原文怎么称呼（北平/归绥/宿县），图上就怎么标——
    # 按事实引用频次分级，底图无注记，地名全部"复刻当年"
    import re as _re3
    REGION_NAMES = {"新疆", "晋察冀", "晋冀鲁豫", "冀鲁豫", "豫皖苏", "陕甘宁", "察哈尔", "鲁西南", "豫北", "豫东", "冀南", "晋中", "晋西北",
                    "苏中", "苏北", "皖西", "豫西", "鄂豫皖", "湘鄂西", "内蒙古", "内蒙"}
    TACT3 = _re3.compile(r"高地|阵地|据点|车站|渡口|机场|窝棚|桥|圩$|集$|庄$|村$|寨$|屯$|沟$|洼$|崮|坨|铺$|楼$")
    lbl_cnt, lbl_pos = {}, {}
    for f in facts:
        if not in_window(f) or not in_bbox(f):
            continue
        nm = (f["place"].get("name") or "").strip()
        p2 = f["place"].get("pos")
        if not nm or not p2 or len(nm) > 6 or nm in REGION_NAMES or TACT3.search(nm):
            continue
        if nm in {"东北", "华北", "华东", "西北", "华中", "中原", "华南", "鲁南", "鲁中", "冀东",
                  "冀中", "热河", "绥远", "大别山", "山东", "山西", "河南", "河北", "陕北",
                  "东北全境", "全国", "胶东", "平北", "渤海", "晋南"}                 or nm.endswith(("解放区", "地区", "一线", "方向", "边区")):
            continue
        lbl_cnt[nm] = lbl_cnt.get(nm, 0) + 1
        lbl_pos[nm] = p2
    ranked = sorted(lbl_cnt.items(), key=lambda x: -x[1])
    renames_reg = json.loads((REPO / "data" / "registry" / "place_renames.json")
                             .read_text(encoding="utf-8"))["renames"]
    rename_of = {n: r for r in renames_reg for n in r["names"]}
    labels, taken = [], []
    for nm, c in ranked:
        if len(labels) >= 80:
            break  # 只放重镇——史料频次前80，其余地名留给控制点弹窗
        p2 = lbl_pos[nm]
        # 同城异名按位置去重；窗口内改名的城市带 eras，标签随时间轴换字。
        # 被去重的名字若不在 renames 注册表中，打印出来——它可能是一次
        # 尚未录入的改名（约定：未考证期显示「旧名（新名）」三段式）
        if any(geo_km(p2, t) < 10 for t in taken):
            if nm not in rename_of:
                print(f"    [rename?] {nm}（{c}次）与已收录重镇同位——若系改名请录入 place_renames.json")
            continue
        taken.append(p2)
        lbl = {"name": nm, "pos": p2, "tier": 1 if len(labels) < 25 else 2}
        if nm in rename_of:
            lbl["eras"] = rename_of[nm]["eras"]
            lbl["name"] = rename_of[nm]["eras"][0]["name"]
        labels.append(lbl)
    docs = sorted({s["doc"] for f in facts if in_window(f) and (in_bbox(f) or f["type"] == "command")
                   for s in f["sources"]})
    scenario = {
        "format": "warplay-scenario", "version": 2, "id": cfg["id"],
        "title": cfg["title"], "titleEn": cfg["titleEn"],
        "period": {"start": lo, "end": hi},
        "map": cfg["map"],
        "summary": cfg["summary"],
        "sources": [f"事实库自动生成（数据源：{', '.join(docs)}；事件叙述沿用手工版）"],
        "symbology": "app6-simplified",
        "sides": cfg.get("sides") or [
            {"id": "pla", "name": "中国人民解放军", "color": "#C8362B"},
            {"id": "roc", "name": "国民党军（国民革命军）", "color": "#2B5DA8"}],
        "units": units, "events": events, "commands": commands, "places": places,
        "labels": labels,
        "phases": cfg.get("phases") or ([p for p in donor.get("phases", []) if p["start"] >= lo] if donor else []),
    }
    # 战争优先：战役是战争数据内的聚焦镜头（period+map），不再是独立数据集
    lenses = cfg.get("campaign_lenses")
    if lenses:
        scenario["campaigns"] = [
            {"id": CONFIGS[k]["id"], "title": CONFIGS[k]["title"],
             "period": {"start": CONFIGS[k]["period"][0], "end": CONFIGS[k]["period"][1]},
             "map": CONFIGS[k]["map"]}
            for k in lenses if k in CONFIGS]
    out = REPO / "data" / "scenarios" / f"{cfg['id']}.json"
    out.write_text(json.dumps(scenario, ensure_ascii=False, indent=1), encoding="utf-8")
    if REVIEW_QUEUE:
        rq = REPO / "data" / "facts" / "review_queue.jsonl"
        with open(rq, "a", encoding="utf-8") as fh:
            for item in REVIEW_QUEUE:
                item["scenario"] = cfg["id"]
                fh.write(json.dumps(item, ensure_ascii=False) + "\n")
        print(f"    review queue +{len(REVIEW_QUEUE)}")
    print(f"{out.name}: units={len(units)} keyframes={sum(len(u['track']) for u in units)} "
          f"commands={len(commands)} events={len(events)}")
    for u in units[:20]:
        print(f"  {len(u['track']):2d}kf {u['side']} {u['name']}")


if __name__ == "__main__":
    main()
