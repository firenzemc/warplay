"""Generate a human-research checklist for low-confidence place geocodes.

Confidence is judged in unit context (docs/DATA_ARCHITECTURE.md 位置解析层):
for every fact that references a place, the same unit's other resolved
positions within ±20 days form a context cloud; a geocode far from that
cloud's median is a suspected namesake mismatch.

Sections of the output (data/registry/geo_review.md):
  A. 疑似错配 — has coordinates, but far from unit context
  B. 无坐标   — point-like name referenced by facts, geocoding failed
  C. 多候选歧义 — candidates spread wide; current pick may be wrong
  D. 管线问题 — compound/relative/region names (pipeline fixes, not research)

Usage: python3 tools/factstore/geo_review.py
"""

import json
import math
import re
import statistics
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
OUT = REPO / "data" / "registry" / "geo_review.md"
CTX_WINDOW_DAYS = 20
MISMATCH_KM = 400
SPREAD_KM = 200

COMPOUND_RE = re.compile(r"[、，,;；/]")
RELATIVE_RE = re.compile(
    r"(以南|以北|以东|以西|附近|一带|一线|之间|沿线|两侧|外围|前线|包围圈|"
    r"城北|城南|城东|城西|地区|方向|间|段)$|铁路|公路|[路线]$|至.+段")
PROV_CHARS = set("冀鲁豫皖苏浙陕甘宁晋察绥热辽吉黑湘鄂赣粤桂闽滇黔川康青新蒙藏东西南北中满边区")
REGIONS = {
    "华北", "华东", "华中", "华南", "中原", "西北", "东北", "西南", "中南",
    "大别山", "太行", "太岳", "沂蒙山区", "长江以南", "江南", "江淮",
    "绥远", "印度洋",
}
# extraction noise: units/fleets that ended up in the place field
NOISE = {"en route", "Japanese carriers", "Japanese fleet",
         "Japanese carrier force", "TF-16", "Yorktown", "West of Midway"}

# research aids for known hard cases (historical names, namesake conflicts)
HINTS = {
    "高桥": "同名两地混用：上海战役指浦东高桥[31.36,121.58]，辽沈战役指锦西高桥[40.83,120.95]——扁平辞典存不下，需按事实拆分或等地理实体注册表",
    "曹八集": "淮海战役，碾庄以西铁路线上，疑为今邳州市八义集镇一带 [34.3,117.7]，待确认",
    "青驼寺": "鲁南，疑为今沂南县青驼镇 [35.4,118.3]，待确认",
    "白马关": "孟良崮外围山地隘口（泗水以南），确切位置待查",
    "帮村": "淮海战役徐东阻击战方向，碾庄以西小村，待查",
    "津武七区里郎城": "冀中津武县（今属天津武清）第七区村庄，县志/地道战材料可查",
    "扶眉": "扶风、眉县合称（战役名），应拆分或取中点 [34.3,107.8]",
    "睢杞": "睢县、杞县合称，中点约 [34.4,115.0]",
    "平津": "北平、天津合称，应拆分",
    "衡宝": "衡阳、宝庆（今邵阳）合称",
    "三边": "定边、安边、靖边合称（陕北）",
    "宛东": "南阳（宛）以东地区",
    "渭北": "渭河以北的关中北部地区",
    "黄龙": "疑为陕西黄龙县/黄龙山区 [35.58,109.84]，待确认",
    "胡家窝棚": "辽西黑山以东，廖耀湘兵团指挥所遭袭处，约 [41.7,122.2]，待确认",
    "瓦子街": "宜川西南，宜瓦战役主战场，约 [35.9,110.0]，待确认",
}


def geo_km(a, b):
    dlat = (a[0] - b[0]) * 111
    dlng = (a[1] - b[1]) * 111 * math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot(dlat, dlng)


def to_ordinal(s):
    s = {4: s + "-07-01", 7: s + "-15"}.get(len(s), s)
    return date.fromisoformat(s).toordinal()


def day_mid(f):
    d = f["date"]
    return (to_ordinal(d["earliest"]) + to_ordinal(d["latest"])) // 2


def classify(name):
    if name in NOISE:
        return "noise"
    if COMPOUND_RE.search(name):
        return "compound"
    if RELATIVE_RE.search(name):
        return "relative"
    if any(name == r or name.startswith(r + "(") or name.startswith(r + "（") for r in REGIONS) \
            or re.search(r"(边区|根据地|解放区|军区|战场)$", name):
        return "region"
    if 2 <= len(name) <= 4 and all(c in PROV_CHARS for c in name):
        return "region"
    return "point"


def main():
    reg = json.loads((REPO / "data" / "registry" / "places.json").read_text(encoding="utf-8"))["places"]
    facts = [json.loads(l) for l in
             (REPO / "data" / "facts" / "facts.jsonl").read_text(encoding="utf-8").splitlines()]

    def pos_of(name):
        return (reg.get(name) or {}).get("pos")

    refs = {}
    unit_track = {}
    for f in facts:
        name = (f.get("place") or {}).get("name")
        if not name:
            continue
        refs.setdefault(name, []).append(f)
        if f.get("unitId") and pos_of(name):
            unit_track.setdefault(f["unitId"], []).append((day_mid(f), name))

    def context_cloud(name):
        cloud = []
        for f in refs[name]:
            uid = f.get("unitId")
            if not uid:
                continue
            mid = day_mid(f)
            for d, other in unit_track.get(uid, []):
                if other != name and abs(d - mid) <= CTX_WINDOW_DAYS:
                    cloud.append(pos_of(other))
        return cloud

    def context_center(name):
        cloud = context_cloud(name)
        if len(cloud) < 3:
            return None, len(cloud)
        return [statistics.median(p[0] for p in cloud),
                statistics.median(p[1] for p in cloud)], len(cloud)

    def sample_lines(name, n=3):
        out = []
        for f in sorted(refs[name], key=day_mid)[:n]:
            src = f["sources"][0]
            claim = f["claim"][:40]
            out.append(f"  - {f['date']['earliest']} {f.get('unitRaw', '')}〔{f.get('action', '')}〕"
                       f"{claim}（{src['doc']}:{src['page']}）")
        return out

    mismatch, no_pos, ambiguous = [], [], []
    pipeline = {"compound": [], "relative": [], "region": [], "noise": []}
    for name, fs in refs.items():
        entry = reg.get(name) or {}
        kind = classify(name)
        if kind != "point":
            if not entry.get("pos") or kind in ("compound", "noise"):
                pipeline[kind].append((name, len(fs)))
            continue
        pos = entry.get("pos")
        if not pos:
            if len(fs) >= 2:
                no_pos.append((name, len(fs)))
            continue
        # naval/manual/disambiguated entries are already human-vetted;
        # a wrong namesake has NO same-unit activity anywhere near it,
        # so nearest-context distance beats median (units march far).
        if entry.get("source") == "nominatim" and not name.isascii():
            cloud = context_cloud(name)
            if len(cloud) >= 3:
                near = min(geo_km(pos, p) for p in cloud)
                center = [statistics.median(p[0] for p in cloud),
                          statistics.median(p[1] for p in cloud)]
                # namesake hijacks have no unit activity nearby at all; the
                # softer OR-branch catches ones that landed near an adjacent
                # theater (武汉→洛阳郊外) without flagging mobile units.
                if near > MISMATCH_KM or (geo_km(pos, center) > MISMATCH_KM and near > 150):
                    mismatch.append((name, len(fs), pos, center, len(cloud), near))
                    continue
        cands = entry.get("candidates") or []
        if len(cands) >= 2:
            spread = max(geo_km(a, b) for a in cands for b in cands)
            if spread > SPREAD_KM:
                ambiguous.append((name, len(fs), pos, cands, spread))

    lines = ["# 地名置信度审核清单", "",
             "由 `tools/factstore/geo_review.py` 生成，数据变更后重跑即可。",
             "每条给出当前坐标、部队上下文推断的期望位置、原文摘录；",
             "在「结论」处填入判定坐标或说明，随后以 `source: \"manual\"` 写回 places.json。", ""]

    def emit(title, blurb, items, fmt):
        lines.append(f"## {title}（{len(items)} 条）")
        lines.append("")
        lines.append(blurb)
        lines.append("")
        for it in items:
            lines.extend(fmt(*it))
            lines.append("")

    mismatch.sort(key=lambda x: -x[1])

    def fmt_mismatch(name, n, pos, center, n_ctx, near):
        out = [f"### {name} — {n} 条事实",
               f"- 当前坐标 {pos}（{(reg.get(name) or {}).get('source', '?')}），"
               f"部队上下文中位点 {[round(center[0], 2), round(center[1], 2)]}"
               f"（{n_ctx} 个邻近位置），最近活动点也在 **{near:.0f} km** 外"]
        if name in HINTS:
            out.append(f"- 预判：{HINTS[name]}")
        out.extend(sample_lines(name))
        out.append("- [ ] 结论：")
        return out

    emit("A. 疑似错配（有坐标，但远离部队上下文）",
         "同名地/街道名劫持的重灾区（长沙、银川、澄迈都曾落到青岛的同名路上）。\n"
         "上下文中位点即部队前后 20 天的活动中心，可作为核对基准。",
         [m for m in mismatch if m[1] >= 2], fmt_mismatch)

    singles = [m for m in mismatch if m[1] == 1]
    if singles:
        lines.append(f"### 仅 1 条事实的疑似错配（{len(singles)} 个，影响面小）")
        lines.append("")
        for name, _, pos, center, _, near in singles:
            f = refs[name][0]
            lines.append(f"- {name} {pos} vs 上下文 {[round(center[0], 2), round(center[1], 2)]}"
                         f"（{near:.0f} km）——{f['date']['earliest']} {f['claim'][:25]}")
        lines.append("")

    no_pos.sort(key=lambda x: -x[1])

    def fmt_nopos(name, n):
        out = [f"### {name} — {n} 条事实"]
        center, n_ctx = context_center(name)
        if center:
            out.append(f"- 部队上下文推断位置约 {[round(center[0], 2), round(center[1], 2)]}（{n_ctx} 个邻近位置）")
        if name in HINTS:
            out.append(f"- 预判：{HINTS[name]}")
        out.extend(sample_lines(name))
        out.append("- [ ] 结论：")
        return out

    emit("B. 无坐标（geocode 失败，事实引用 ≥2 次）",
         "多为 1940 年代旧县名/村镇小地名，县志、战史地图集、原文上下文可定。",
         no_pos, fmt_nopos)

    ambiguous.sort(key=lambda x: -x[1])

    def fmt_ambig(name, n, pos, cands, spread):
        out = [f"### {name} — {n} 条事实",
               f"- 当前取 {pos}，{len(cands)} 个候选跨度 {spread:.0f} km：{cands}"]
        if name in HINTS:
            out.append(f"- 预判：{HINTS[name]}")
        out.extend(sample_lines(name))
        out.append("- [ ] 结论：")
        return out

    emit("C. 多候选歧义（候选点跨度 >200 km）",
         "scenario_gen 会按轨迹物理约束择优，但首帧或孤立帧无从约束，仍需人判。",
         ambiguous, fmt_ambig)

    lines.append("## D. 管线问题（不必逐条调研）")
    lines.append("")
    label = {"compound": "复合枚举名（应在合并层拆分为多个地点）",
             "relative": "相对方位/线状地名（需锚点+偏移解析，或等地理实体注册表）",
             "region": "区域级地名（按设计走控制区推导，不应点定位）",
             "noise": "抽取噪声（部队/舰队名落入地名字段，应在事实层清理）"}
    for kind in ("compound", "relative", "region", "noise"):
        items = sorted(pipeline[kind], key=lambda x: -x[1])
        top = "、".join(f"{n}({c})" for n, c in items[:8])
        lines.append(f"- **{label[kind]}**：{len(items)} 个，如 {top}")
    lines.append("")
    tail = sum(1 for n, v in reg.items()
               if not (v or {}).get("pos") and refs.get(n) and len(refs[n]) == 1
               and classify(n) == "point")
    lines.append(f"另有 {tail} 个仅被引用 1 次的无坐标点状地名，暂不列入（影响面小，按需处理）。")
    lines.append("")

    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"A疑似错配 {len(mismatch)} | B无坐标 {len(no_pos)} | C多候选 {len(ambiguous)} | "
          f"D管线 {sum(len(v) for v in pipeline.values())} → {OUT.relative_to(REPO)}")


if __name__ == "__main__":
    main()
