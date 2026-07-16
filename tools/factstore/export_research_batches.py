"""Materialize the research master plan into sendable swarm batches.

Regenerable: run after any merge/scenario refresh to rebuild every batch
from current data. Output goes to data/facts/kimi_batches_v2/ as
batchF..batchK CSVs plus sweep question sheets, all following the
question-authoring rules in research_master_plan.md 附2 (no internal
jargon, era-correct designations, explicit cross-side disambiguation,
context quoted verbatim with sources, 1945-1950 war frame anchored).
"""
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

REPO = Path(__file__).resolve().parent.parent.parent
FACTS = REPO / "data" / "facts" / "facts.jsonl"
OUT = REPO / "data" / "facts" / "kimi_batches_v2"

FRAME = "（时间框：1945-1950 中国解放战争；日期用 ISO，未知位以 -00 占位；请给出处书名/页码）"


def load_facts():
    return [json.loads(line) for line in FACTS.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_csv(name, fieldnames, rows):
    path = OUT / name
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        for r in rows:
            w.writerow(r)
    print(f"{name}: {len(rows)} cases")


def batch_f_tenures():
    gaps = json.loads((REPO / "data" / "facts" / "graph_gaps.json").read_text(encoding="utf-8"))
    graph = json.loads((REPO / "data" / "facts" / "command_graph.json").read_text(encoding="utf-8"))
    orders_by_recipient = defaultdict(list)
    for o in graph["orders"]:
        for r in o["recipients"]:
            orders_by_recipient[r["name"]].append(o)
    rows = []
    for g in gaps["unresolvedRecipients"]:
        name, count = g["name"], g["count"]
        if count < 3 or not (2 <= len(name) <= 4) or name.isascii():
            continue
        occ = orders_by_recipient.get(name, [])[:3]
        ctx = " ‖ ".join(f"{o['date']} {o['issuer']}致电：{o['claim'][:80]}" for o in occ)
        rows.append({
            "case_id": f"tenure-{len(rows)+1:03d}", "人名": name, "被致电次数": count,
            "问题": f"解放战争期间（1945-1950），{name} 历任哪些军事职务？请逐条列出：单位全称+职务+起止年月。"
                    f"若其间调动/兼职请分别列出。我方部分致其电文摘录（仅作溯源）：{ctx} {FRAME}",
            "答复_任职清单": "", "答复_依据": "",
        })
    write_csv("batchF_任职考.csv", ["case_id", "人名", "被致电次数", "问题", "答复_任职清单", "答复_依据"], rows)


def batch_g_designations(facts):
    by_raw = defaultdict(list)
    for f in facts:
        uid = f.get("unitId") or ""
        if uid.startswith("raw:") and uid[4:]:
            by_raw[uid[4:]].append(f)
    rows = []
    for name, fs in sorted(by_raw.items(), key=lambda x: -len(x[1])):
        if len(fs) < 3 or len(name) > 12 or name in ("国民党军", "人民解放军", "全军"):
            continue
        if len(rows) >= 300:
            break
        fs = sorted(fs, key=lambda x: x["date"]["earliest"])[:6]
        ctx = " ‖ ".join(f"[{f['date']['earliest']}]"
                         f"{('@' + (f.get('place') or {}).get('name')) if (f.get('place') or {}).get('name') else ''}"
                         f" {(f.get('claim') or '')[:70]}" for f in fs)
        rows.append({
            "case_id": f"desig-{len(rows)+1:03d}", "称谓": name, "记载数": len(by_raw[name]),
            "问题": f"以下战史记载中的「{name}」具体指哪支部队？注意国共两军番号大量重叠（双方都有同号的军/纵队/兵团），"
                    f"请按每条记载的日期、地点、内容逐条判断其主体的完整番号与所属方（解放军/国民党军），"
                    f"若各条分属不同部队请逐条注明。记载：{ctx} {FRAME}",
            "答复_逐条判定": "", "答复_依据": "",
        })
    write_csv("batchG_番号归属考.csv", ["case_id", "称谓", "记载数", "问题", "答复_逐条判定", "答复_依据"], rows)


def batch_h_roc_armies(facts):
    # every case ships with our own records as a starting point (底稿原则:
    # a case generated from counting facts must quote those facts back)
    import re
    cand = defaultdict(list)
    for f in facts:
        uid = f.get("unitId") or ""
        if uid.startswith("raw:") and f.get("side") == "roc":
            m = re.fullmatch(r"(国民党军?|国军)?(第\d+(军|兵团))", uid[4:])
            if m:
                cand[m.group(2)].append(f)
    rows = []
    for name, fs in sorted(cand.items(), key=lambda x: -len(x[1])):
        if len(fs) < 2:
            continue
        fs_sorted = sorted(fs, key=lambda x: x["date"]["earliest"])
        picks = [fs_sorted[0], fs_sorted[len(fs_sorted) // 2], fs_sorted[-1]][:len(fs_sorted)]
        seen_c = set()
        ctx_parts = []
        for f in picks:
            c = (f.get("claim") or "")[:70]
            if c in seen_c:
                continue
            seen_c.add(c)
            src = next((s.get("doc") for s in f.get("sources") or [] if s.get("doc")), "")
            pl = (f.get("place") or {}).get("name") or ""
            ctx_parts.append(f"[{f['date']['earliest']}]{('@' + pl) if pl else ''} {c}"
                             + (f"（{src}）" if src else ""))
        ctx = " ‖ ".join(ctx_parts)
        rows.append({
            "case_id": f"roc-{len(rows)+1:03d}", "番号": f"国民党军{name}", "无主记载数": len(fs),
            "问题": f"请给出国民党军{name}（非解放军同号部队）在 1945-1950 年间的完整沿革卡：组建/整编时间与来源部队、"
                    f"历任军长/司令官（起止年月）、隶属的兵团/绥靖区/剿总（各时段）、主要驻区变迁、"
                    f"最终结局（被歼/起义/撤台，时间地点）。"
                    f"我方已掌握的零散记载（仅作起点与溯源）：{ctx} "
                    f"⚠ 方向检查：凡「攻克/解放/歼灭该部」的行动主体是解放军；「整编」需区分国民党自身整编"
                    f"（如整编师）与被解放军改编，两者性质相反。{FRAME}",
            "答复_沿革卡": "", "答复_依据": "",
        })
    write_csv("batchH_国民党军建档.csv", ["case_id", "番号", "无主记载数", "问题", "答复_沿革卡", "答复_依据"], rows)


def batch_i_broken_chains():
    graph = json.loads((REPO / "data" / "facts" / "command_graph.json").read_text(encoding="utf-8"))
    linked = {p["orderFid"] for p in graph["pursuant"]}
    rows = []
    for o in graph["orders"]:
        resolved = [r for r in o["recipients"]
                    if r.get("unitId") and not r["unitId"].startswith("raw:")]
        if not resolved or o["fid"] in linked:
            continue
        # multi-recipient telegrams: track the primary (first resolved)
        # addressee; the rest are named as 并告 context only
        primary = resolved[0]["name"]
        others = [r["name"] for r in o["recipients"] if r["name"] != primary]
        rows.append({
            "case_id": f"chain-{len(rows)+1:03d}", "日期": o["date"], "签发者": o["issuer"],
            "主受令方": primary,
            "问题": f"{o['date']}，{o['issuer']}致电{primary}"
                    f"{('（并告 ' + '、'.join(others[:5]) + '）') if others else ''}：「{o['claim']}」。"
                    f"只需追踪主受令方「{primary}」（及其所指挥部队）随后 1 个月内的实际执行情况："
                    f"执行了→给出行动（日期+地点+内容）；计划变更或命令撤销→给出变更电文；"
                    f"未执行→注明依据。{FRAME}",
            "答复_执行情况": "", "答复_依据": "",
        })
    write_csv("batchI_断链命令考.csv", ["case_id", "日期", "签发者", "主受令方", "问题", "答复_执行情况", "答复_依据"], rows)


def batch_j_hq_seats():
    sem = REPO / "data" / "facts" / "semantic_review.jsonl"
    rows = []
    seen = set()
    cases = [json.loads(line) for line in sem.read_text(encoding="utf-8").splitlines() if line.strip()]
    for c in cases:
        if c["class"] != "stale-tail":
            continue
        name = c["unit"]
        if name in seen:
            continue
        seen.add(name)
        later = "；".join(f"{x['date']} {x.get('place') or ''} {x['claim']}"
                          for x in c.get("laterUnpositionedFacts") or [])
        rows.append({
            "case_id": f"seat-{len(rows)+1:03d}", "单位": name,
            "最后已知": f"{c['lastDate']} @ {c['lastPos']}（{c['lastNote']}）",
            "问题": f"部队「{name}」我方最后一条有定位的记载是 {c['lastDate']}：「{c['lastNote']}」，"
                    f"此后至 1950-06 无定位记载{('；期间其他记载：' + later) if later else ''}。"
                    f"请查明该部（若为指挥机关，指其机关驻地）此后的驻地/机动节点序列："
                    f"日期+地名+今属行政区划+十进制经纬度；若该部其间改编/并入/撤销，给出时间与去向。{FRAME}",
            "答复_节点序列": "", "答复_依据": "",
        })
    # 华中野战军 dropped off-map entirely — add explicitly
    rows.append({
        "case_id": f"seat-{len(rows)+1:03d}", "单位": "华中野战军（指挥机关）",
        "最后已知": "（无精确驻地记载）",
        "问题": "华中野战军（1945-11 成立，粟裕任司令员，1947-01 与山东野战军合并为华东野战军）"
                "其领率机关 1945-11 至 1947-02 的驻地迁移序列：日期+地名+今属行政区划+十进制经纬度。" + FRAME,
        "答复_节点序列": "", "答复_依据": "",
    })
    write_csv("batchJ_机关驻地考.csv", ["case_id", "单位", "最后已知", "问题", "答复_节点序列", "答复_依据"], rows)


def batch_k_unreachable():
    rq = REPO / "data" / "facts" / "review_queue.jsonl"
    seen, rows = set(), []
    for line in rq.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        c = json.loads(line)
        key = (c.get("unitId"), c.get("date"), c.get("place"))
        if key in seen:
            continue
        seen.add(key)
        prev = c.get("prev")
        rows.append({
            "case_id": f"reach-{len(rows)+1:04d}", "单位": c.get("unit"), "日期": c.get("date"),
            "地名": c.get("place"),
            "问题": f"部队「{c.get('unit')}」的记载「{(c.get('claim') or '')}」（{c.get('date')}，地名「{c.get('place')}」）"
                    f"与其前一已知位置{('（约' + str(prev) + '）') if prev else ''}在行军速度上不可达，疑似同名异地之误或主体张冠李戴。"
                    f"请判断：该地名的正确定位（今属行政区划+十进制经纬度）？或该记载主体实为哪支部队？{FRAME}",
            "答复_判定": "", "答复_依据": "",
        })
    write_csv("batchK_不可达帧考.csv", ["case_id", "单位", "日期", "地名", "问题", "答复_判定", "答复_依据"], rows)


def batch_e_aliases():
    sys.path.insert(0, str(Path(__file__).parent))
    from command_graph import COMPOUND, ORG_ISSUERS
    from scenario_gen import GENERIC_PLACES
    import re
    graph = json.loads((REPO / "data" / "facts" / "command_graph.json").read_text(encoding="utf-8"))
    reg = json.loads((REPO / "data" / "registry" / "units.json").read_text(encoding="utf-8"))
    pool = {c["name"] for u in reg["units"] for c in (u.get("commanders") or [])}
    pool |= {p for ps in COMPOUND.values() for p in ps}
    pool |= set(json.loads((REPO / "data" / "registry" / "people.json").read_text(encoding="utf-8"))["people"])
    for o in graph["orders"]:
        pool |= set(o.get("persons") or [])
        for r in o["recipients"]:
            if r["kind"] == "person" and r.get("unitId"):
                pool.add(r["name"])

    # mechanical pre-filter (kimi round-0 feedback): don't spend quota on
    # deterministic non-persons
    NON_PERSON = {"全国", "第一", "记者", "地委", "党内", "所属", "区长", "党员",
                  "民兵", "同志", "首长", "军区", "前委", "分局"}
    REGIONISH = GENERIC_PLACES | {"太行", "太岳", "三边", "关中", "甘肃", "青海",
                                  "晋绥", "华中", "冀东", "冀南", "冀中", "皖西"}
    UNIT_SHORTHAND = re.compile(r"^[一二三四五六七八九十\d]{1,3}(旅|纵|纵队|军|师|团|野|兵团)$|^骑旅$|^[一二三]野$")
    SURNAMES = set("王李张刘陈杨黄赵周吴徐孙马朱胡郭何罗高林郑谢宋唐韩冯邓曹彭萧蒋贺粟聂叶习")

    ctx = defaultdict(list)
    for o in graph["orders"]:
        for r in o["recipients"]:
            n = r["name"]
            if (r.get("unitId") or r["kind"] == "org" or n in pool or n in COMPOUND
                    or n in ORG_ISSUERS or n in NON_PERSON or n in REGIONISH
                    or UNIT_SHORTHAND.match(n)
                    or n.endswith(("军区", "兵团", "纵队", "党委", "政府", "部队", "分局", "局", "前委", "委员会"))):
                continue
            titleish = any(t in n for t in ("司令", "主席", "委员长", "副", "总", "老"))
            compoundish = 2 <= len(n) <= 4 and all(c in SURNAMES for c in n)
            codename = len(n) == 2 and not any(c in SURNAMES for c in n)
            oddform = "（" in n or "同志" in n or len(n) >= 6
            if titleish or compoundish or codename or oddform:
                ctx[n].append(o)
    rows = []
    for name, occ in sorted(ctx.items(), key=lambda x: -len(x[1])):
        ctx_txt = " ‖ ".join(
            f"{o['date']} {o['issuer']}致电" + (f"《{o['title']}》" if o.get("title") else "")
            + f"：{(o['claim'] or '')[:100]}" for o in occ[:3])
        rows.append({
            "case_id": f"alias-{len(rows)+1:03d}", "variant": name, "occurrences": len(occ),
            "问题": f"下列电文的受令方称谓「{name}」指谁？请给全名；若系多人合称（如「彭张赵」=彭德怀+张宗逊+赵寿山），"
                    f"请结合电文内容逐人展开；若系代号/化名，给本名与依据；若非人名（部队/机构/泛称），注明即可。"
                    f"电文：{ctx_txt} {FRAME}",
            "答复_全名": "", "答复_依据": "",
        })
    write_csv("batchE_人名同义考.csv", ["case_id", "variant", "occurrences", "问题", "答复_全名", "答复_依据"], rows)


def sweep_sheets():
    (OUT / "batchL_清单式问卷.md").write_text("""# batchL 清单式问卷（P6-P9，非逐案）

每卷独立发问，答复按行给出，遵循 research_master_plan.md 附2 规范。

## L1 起义/投诚部队普查（P9）
1945-09 至 1950-06 国民党军**师级以上**起义、投诚部队完整清单：
番号全称、主官（姓名+职务）、起义日期、地点（今属行政区划）、当时隶属、
改编去向（解放军何部）、出处。已知样例（校准用）：1948-10 长春曾泽生第60军起义。

## L2 控制易手补盲（P6）
下列区域内**地级及以上城市**的解放（控制易手）日期清单，一行一城：
城市、日期、进城/受降部队番号、出处。
分卷：①四川/西康/云南/贵州（1949-10~1950-04）②广东/广西（1949-09~12）
③福建及沿海岛屿（1949-08~1950-05）④甘肃/宁夏/青海/新疆（1949-08~10）。
注意箭头/易手语义：日期均指共产党方获得控制之日；若曾反复易手请逐次列出。

## L3 战时地名改名普查（P7）
1945-1955 年间**改名或建制变更**的重要城镇清单：旧名、新名、生效日期
（精确到月）、出处。已知样例：北平→北京（1949-09-27）。重点关注：迪化、
归绥、安东、新京、锦县、九江专区一类省会/重镇级变化。

## L4 兵力与战果快照（P8）
按以下节点给出各方主要野战单位（兵团/纵队/军级）兵力数：1946-06 全面
内战爆发、1947-06 战略进攻前、1948-09 决战前、1949-04 渡江前。
一行一单位：番号、日期、兵力数、出处。另附三大战役+渡江战役的双方
参战兵力与伤亡/歼敌数（含俘虏/起义分项，出处）。

## L5 单位谱系卡（P9，按需分卷）
对指定部队（每卷 ≤20 支，由我方提供当前已知信息作底）给出完整编制
沿革：成立（日期+由哪些部队编成）、历次改称、拆分（分出何部）、合并、
转隶（改归谁指挥）、起义/投诚、撤销，每节点日期+出处。
""", encoding="utf-8")
    print("batchL_清单式问卷.md: 5 sweep sheets")


def main():
    facts = load_facts()
    batch_e_aliases()
    batch_f_tenures()
    batch_g_designations(facts)
    batch_h_roc_armies(facts)
    batch_i_broken_chains()
    batch_j_hq_seats()
    batch_k_unreachable()
    sweep_sheets()


if __name__ == "__main__":
    main()
