"""Convert review_jumps.jsonl into the batchA literature-lookup CSV for the
research swarm: one row per large jump, with the unit's +-2 surrounding fact
records as context (the v2 lesson: transcription questions with context get
answered; truth-judgment questions don't)."""
import csv
import json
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

    cases = [json.loads(l) for l in (REPO / "data/facts/review_jumps.jsonl").read_text(encoding="utf-8").splitlines()]
    rows = []
    for c in cases:
        f1 = facts.get(c["case_id"])
        if not f1:
            continue
        d0, d1 = c["前一记录"]["日期"], c["后一记录"]["日期"]
        unit_facts = by_unit[f1["unitId"]]
        idx = next((i for i, f in enumerate(unit_facts) if f["fid"] == c["case_id"]), None)
        ctx = unit_facts[max(0, (idx or 0) - 3): (idx or 0) + 3]
        ctx_lines = "\n".join(
            f" {f['date']['earliest']} [{(f.get('place') or {}).get('name') or '?'}] {f.get('claim', '')[:80]}（{cite1(f)}）"
            for f in ctx)
        src = cite1(f1)
        rows.append({
            "case_id": c["case_id"], "位移km": c["位移公里"],
            "查阅任务": f"请查阅{src}所在章节（前后各2-3页），摘录关于「{f1.get('unitRaw') or f1['unitId']}」"
                        f"在 {d0} 至 {d1} 间行动的完整叙述，列出每个机动节点：日期+地名+今属行政区划+十进制经纬度",
            "单位": f1.get("unitRaw") or f1["unitId"],
            "该单位前后记录上下文": ctx_lines,
        })
    rows.sort(key=lambda r: -r["位移km"])
    out = REPO / "data/facts/kimi_batches_v2" / f"batchA_文献查阅_机动节点_{len(rows)}案_r2.csv"
    with open(out, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=["case_id", "位移km", "查阅任务", "单位", "该单位前后记录上下文"])
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} jump cases -> {out.relative_to(REPO)}")


if __name__ == "__main__":
    main()
