"""Lifecycle audit: units with no head/tail, zombie facts, isolated control points.

无尾: a unit whose track ends long before the scenario does, with no fate —
the map would otherwise pin it at its last position for years (整编25师
haunting 帝丘店 in 1950). 无头: appears mid-war with no origin. 僵尸事实:
facts dated after the registry's terminal event for that unit. 孤点: a
control point surrounded by opposite-side points — regional physics says
verify it (陕北 rule).

Exports literature-lookup CSV batches for the Kimi research swarm.
"""
import csv
import json
import math
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
OUT_DIR = REPO / "data" / "facts" / "kimi_batches_v2"
SILENCE_DAYS = 120
DOCNAMES = {"jfzs1": "全国解放战争史·卷1", "jfzs2": "全国解放战争史·卷2", "jfzs3": "全国解放战争史·卷3",
            "jfzs4": "全国解放战争史·卷4", "jfzs5": "全国解放战争史·卷5", "dashiji": "东北解放战争大事记",
            "juezhan-huadong": "刘统《决战：华东解放战争》", "erye-zhanshi-1": "二野战史(一)",
            "erye-zhanshi-2": "二野战史(二)", "junshi-4": "解放军军史·卷4",
            "kimi-waypoints": "考证行军节点(v2)"}
TERMINAL = {"destroyed": "被歼", "disbanded": "撤销", "merged-into": "并编", "side-changed": "起义/投诚"}


def geo_km(a, b):
    dlat = (a[0] - b[0]) * 111
    dlng = (a[1] - b[1]) * 111 * math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot(dlat, dlng)


def kday(k):
    d = k["date"]
    return d if isinstance(d, str) else d["earliest"]


def cite(f):
    srcs = [f"{DOCNAMES.get(x['doc'], x['doc'])}第{x.get('page', '?')}页" for x in (f.get("sources") or [])[:3]]
    return "；".join(srcs) or "?"


def frame_line(k, facts):
    f = facts.get((k.get("factRefs") or [None])[0], {})
    return f"{kday(k)}：{f.get('claim', k.get('note', ''))[:90]}（{cite(f)}）"


def main():
    facts = {}
    for line in (REPO / "data/facts/facts.jsonl").read_text(encoding="utf-8").splitlines():
        f = json.loads(line)
        facts[f["fid"]] = f
    import sys
    sys.path.insert(0, str(Path(__file__).parent))
    from scenario_gen import incarnation_segments
    reg = json.loads((REPO / "data/registry/units.json").read_text(encoding="utf-8"))
    terminal, segments = {}, {}
    for u in reg["units"]:
        for lc in u.get("lifecycle") or []:
            if lc.get("event") in TERMINAL:
                terminal[u["id"]] = lc
        segments[u["id"]] = incarnation_segments(u)

    scen = json.loads((REPO / "data/scenarios/quanguo-1945.json").read_text(encoding="utf-8"))
    p_start = date.fromisoformat(scen["period"]["start"]).toordinal()
    p_end = date.fromisoformat(scen["period"]["end"]).toordinal()

    cases = []
    for u in scen["units"]:
        tr = u["track"]
        last_d = date.fromisoformat(kday(tr[-1])).toordinal()
        first_d = date.fromisoformat(kday(tr[0])).toordinal()
        if not u.get("fate") and p_end - last_d > SILENCE_DAYS:
            known = " / ".join(frame_line(k, facts) for k in tr[-2:])
            cases.append({
                "case_id": f"tail-{u['id']}", "类型": "无尾·去向待考", "部队/地名": u["name"],
                "关键时段": f"{kday(tr[-1])} 之后",
                "研究任务": f"部队：「{u['name']}」。我方掌握的该部队最后记录原文（出处仅作溯源）：{known}。"
                            f"此后无任何记录。需要查明：该部队在 {kday(tr[-1])} 之后的沿革与去向，"
                            f"列出每个节点：日期+事件（改编/改称/合编/被歼/起义/驻防/参战）+地点（今属行政区划）。"
                            f"若该部队在此之前已改称或被歼，请给出确切日期与依据。",
                "已知记录与出处": known,
            })
        if not u.get("origin") and first_d - p_start > SILENCE_DAYS:
            known = " / ".join(frame_line(k, facts) for k in tr[:2])
            cases.append({
                "case_id": f"head-{u['id']}", "类型": "无头·来历待考", "部队/地名": u["name"],
                "关键时段": f"{kday(tr[0])} 之前",
                "研究任务": f"部队：「{u['name']}」。我方掌握的该部队最早记录原文（出处仅作溯源）：{known}。"
                            f"此前无任何记录。需要查明：该部队的组建时间、前身部队、组建地点，"
                            f"及 {kday(tr[0])} 之前的主要驻防/行动节点（日期+地点+今属行政区划）。",
                "已知记录与出处": known,
            })

    # 僵尸事实：记录日期落在"死区"——终点事件之后、下一次重建(created)之前
    # （同名/继承部队或日期抽取错误；已考证的重建段不再误报）
    for f in facts.values():
        term = terminal.get(f.get("unitId", ""))
        if not term:
            continue
        segs = segments.get(f["unitId"], [])
        fd = f["date"]["earliest"]
        if any((s[0] is None or fd >= s[0]) and (s[1] is None or fd <= s[1]) for s in segs):
            continue  # inside a known incarnation
        t_ord = date.fromisoformat(term["date"]).toordinal()
        f_ord = date.fromisoformat(fd).toordinal()
        if f_ord - t_ord > 30:
            cases.append({
                "case_id": f"zombie-{f['fid']}", "类型": "僵尸事实·日期或同名待考", "部队/地名": f.get("unitRaw") or f["unitId"],
                "关键时段": f["date"]["earliest"],
                "研究任务": f"「{f.get('unitRaw') or f['unitId']}」已于 {term['date']} {TERMINAL[term['event']]}"
                            f"（{term.get('note', '')[:40]}）。但另有记录标注日期 {f['date']['earliest']}："
                            f"{f.get('claim', '')[:80]}（{cite(f)}）。"
                            f"请查证：该记录的真实日期？或所指为同名/重建/继承部队？给出依据。",
                "已知记录与出处": f.get("claim", "")[:100],
            })

    # 孤点控制矛盾：被 ≥3 个对方控制点近距包围、无己方邻点，且持续数月
    places = scen.get("places", [])
    def side_at(pl, day):
        cur = None
        for c in pl["control"]:
            cd = date.fromisoformat(kday(c)).toordinal()
            if cd <= day:
                cur = (c["side"], cd)
        if not cur or day - cur[1] > 365:
            return None
        return cur[0]

    flagged = {}
    for m_ord in range(p_start, p_end, 30):
        sides = [(pl, side_at(pl, m_ord)) for pl in places]
        known = [(pl, s) for pl, s in sides if s]
        for pl, s in known:
            foes = sum(1 for q, qs in known if q is not pl and qs != s and geo_km(pl["pos"], q["pos"]) < 60)
            friends = sum(1 for q, qs in known if q is not pl and qs == s and geo_km(pl["pos"], q["pos"]) < 60)
            if foes >= 3 and friends == 0:
                flagged.setdefault(pl["name"], []).append((date.fromordinal(m_ord).isoformat(), s))
    for name, months in flagged.items():
        if len(months) < 3:
            continue
        pl = next(p for p in places if p["name"] == name)
        hist = "；".join(f"{kday(c)}起{'解放军' if c['side'] == 'pla' else '国民党军'}" for c in pl["control"][-4:])
        cases.append({
            "case_id": f"isle-{name}", "类型": "孤点控制矛盾", "部队/地名": name,
            "关键时段": f"{months[0][0]} ~ {months[-1][0]}",
            "研究任务": f"「{name}」（坐标 {pl['pos'][0]:.2f},{pl['pos'][1]:.2f}）在上述时段的控制记录为"
                        f"{'解放军' if months[0][1] == 'pla' else '国民党军'}，但周边60公里内至少3个城镇均为对方控制且无己方城镇。"
                        f"请查阅当地地方志、战史，核实该城镇在此时段的实际控制方与历次易手日期（现有记录：{hist}）。",
            "已知记录与出处": hist,
        })

    order = {"无尾·去向待考": 0, "无头·来历待考": 1, "僵尸事实·日期或同名待考": 2, "孤点控制矛盾": 3}
    cases.sort(key=lambda c: (order[c["类型"]], c["case_id"]))
    out = OUT_DIR / "batchD_单位存亡与控制矛盾考.csv"
    with open(out, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=["case_id", "类型", "部队/地名", "关键时段", "研究任务", "已知记录与出处"])
        w.writeheader()
        w.writerows(cases)
    by_type = {}
    for c in cases:
        by_type[c["类型"]] = by_type.get(c["类型"], 0) + 1
    print(f"{len(cases)} cases -> {out.relative_to(REPO)}  {by_type}")


if __name__ == "__main__":
    main()
