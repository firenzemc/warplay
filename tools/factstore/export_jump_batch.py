"""Convert review_jumps.jsonl into the batchA research CSV for the swarm.

Question format (user rule, 2026-07-12): Kimi has no access to our books —
never ask it to "check page N". Give it the unit name, our extracted
original text (citations attached as provenance only), and a precise
statement of the information needed; it researches from its own sources."""
import csv
import json
import re
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
DOCNAMES = {"jfzs1": "全国解放战争史·卷1", "jfzs2": "全国解放战争史·卷2", "jfzs3": "全国解放战争史·卷3",
            "jfzs4": "全国解放战争史·卷4", "jfzs5": "全国解放战争史·卷5", "dashiji": "东北解放战争大事记",
            "juezhan-huadong": "刘统《决战：华东解放战争》", "erye-zhanshi-1": "二野战史(一)",
            "erye-zhanshi-2": "二野战史(二)", "junshi-4": "解放军军史·卷4", "kimi-waypoints": "考证行军节点(v2)"}


def cite1(f):
    s = (f.get("sources") or [{}])[0]
    return f"{DOCNAMES.get(s.get('doc', ''), s.get('doc', '?'))}第{s.get('page', '?')}页"


def main():
    facts, by_unit = {}, defaultdict(list)
    for line in (REPO / "data/facts/facts.jsonl").read_text(encoding="utf-8").splitlines():
        f = json.loads(line)
        facts[f["fid"]] = f
        by_unit[f["unitId"]].append(f)
    for fs in by_unit.values():
        fs.sort(key=lambda f: f["date"]["earliest"])

    skipped_researched = skipped_transport = 0
    cases = [json.loads(l) for l in (REPO / "data/facts/review_jumps.jsonl").read_text(encoding="utf-8").splitlines()]
    rows = []
    for c in cases:
        f1 = facts.get(c["case_id"])
        if not f1:
            continue
        d0, d1 = c["前一记录"]["日期"], c["后一记录"]["日期"]
        d0_, d1_ = c["前一记录"]["日期"], c["后一记录"]["日期"]
        # already researched: kimi waypoints inside the window mean the swarm
        # subdivided this hop as far as sources allow — don't re-ask forever
        if any(f["date"]["earliest"] > d0_ and f["date"]["earliest"] < d1_
               and any(src.get("doc", "").startswith("kimi") for src in f.get("sources", []))
               for f in by_unit[f1["unitId"]]):
            skipped_researched += 1
            continue
        # explained transport: a sea/air lift IS one long leg, nothing to subdivide
        TRANSPORT = r"海运|船运|登船|登陆|航渡|起渡|乘船|空运|海路"
        if re.search(TRANSPORT, (c["前一记录"].get("陈述") or "") + (c["后一记录"].get("陈述") or "")):
            skipped_transport += 1
            continue
        unit_facts = by_unit[f1["unitId"]]
        idx = next((i for i, f in enumerate(unit_facts) if f["fid"] == c["case_id"]), None)
        ctx = unit_facts[max(0, (idx or 0) - 3): (idx or 0) + 3]
        ctx_lines = "\n".join(
            f" {f['date']['earliest']} [{(f.get('place') or {}).get('name') or '?'}] {f.get('claim', '')[:80]}（{cite1(f)}）"
            for f in ctx)
        unit = f1.get("unitRaw") or f1["unitId"]
        def rec_line(rec):
            src = (rec.get("出处") or ["?"])[0]
            return f"{rec['日期']}：{(rec.get('陈述') or '?')[:90]}（{src}）"
        rows.append({
            "case_id": c["case_id"], "位移km": c["位移公里"],
            "研究任务": f"部队：「{unit}」。我方已掌握的相邻两条记录原文（出处仅作溯源）："
                        f"① {rec_line(c['前一记录'])} ② {rec_line(c['后一记录'])}。"
                        f"两记录间位移约{c['位移公里']}公里。需要查明：该部队在 {d0} 至 {d1} 间的实际行动路线，"
                        f"列出每个机动节点：日期+地名+今属行政区划+十进制经纬度；"
                        f"若某条记录的地名系同名异地之误，请给出正确定位与依据。",
            "单位": unit,
            "该单位前后记录上下文": ctx_lines,
        })
    rows.sort(key=lambda r: -r["位移km"])
    out = REPO / "data/facts/kimi_batches_v2" / f"batchA_机动节点考_{len(rows)}案.csv"
    with open(out, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=["case_id", "位移km", "研究任务", "单位", "该单位前后记录上下文"])
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} jump cases -> {out.relative_to(REPO)} "
          f"(skipped: {skipped_researched} already-researched, {skipped_transport} explained-transport)")


if __name__ == "__main__":
    main()
