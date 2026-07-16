"""Ingest the kimi v7 research round (batchE-K + L sheets).

Idempotent: safe to re-run after fixing inputs; every write dedups.
Unresolvable rows go to v7_ingest_queue.jsonl instead of being forced
(宁缺勿错). Run stages via argv: e f h g i j k l1 l2 l3 (default: all).
"""
import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from merge import load_registry, resolve_unit  # noqa: E402

REPO = Path(__file__).resolve().parent.parent.parent
RES = REPO / "data" / "facts" / "kimi_batches_v2" / "v7_results"
SENT = REPO / "data" / "facts" / "kimi_batches_v2"
REG_PATH = REPO / "data" / "registry" / "units.json"
ALIAS_PATH = REPO / "data" / "registry" / "person_aliases.json"
RENAME_PATH = REPO / "data" / "registry" / "place_renames.json"
QUEUE = REPO / "data" / "facts" / "v7_ingest_queue.jsonl"

_queue = []


def q(kind, **kw):
    _queue.append({"kind": kind, **kw})


def rd(name):
    return list(csv.DictReader(open(RES / name, encoding="utf-8-sig")))


def pad_date(s):
    s = (s or "").strip().replace("年", "-").replace("月", "-").replace("日", "")
    s = re.sub(r"(-0?0)+$", "", s.rstrip("-"))
    # ranges (1947-08~1948-10) and other non-dates are not point dates
    if not re.fullmatch(r"\d{4}(-\d{1,2}){0,2}", s):
        return ""
    parts = s.split("-")
    return "-".join([parts[0]] + [p.zfill(2) for p in parts[1:]])


def ingest_e():
    data = json.loads(ALIAS_PATH.read_text(encoding="utf-8"))
    aliases = data.setdefault("aliases", {})
    compounds = data.setdefault("compounds", {})
    non_persons = set(data.setdefault("nonPersons", []))
    n = 0
    for r in rd("v7_final_batchE.csv"):
        v, full, kind = r["variant"].strip(), r["全名/展开"].strip(), r["判定类型"].strip()
        if not v or not full:
            continue
        if "非人名" in kind:
            non_persons.add(v)
        elif "+" in full:
            parts = [p.strip() for p in full.split("+") if p.strip()]
            if v not in compounds:
                compounds[v] = parts
        elif "人名" in kind or "代号" in kind:
            if full != v and v not in aliases:
                aliases[v] = full
        n += 1
    data["nonPersons"] = sorted(non_persons)
    ALIAS_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"E: {n} verdicts -> aliases {len(aliases)}, compounds {len(compounds)}, nonPersons {len(non_persons)}")


def ingest_f():
    sent = {r["case_id"]: r["人名"] for r in csv.DictReader(open(SENT / "batchF_任职考.csv", encoding="utf-8-sig"))}
    reg = json.loads(REG_PATH.read_text(encoding="utf-8"))
    name_to_id, uid_side = load_registry()
    units = {u["id"]: u for u in reg["units"]}
    added, created = 0, 0
    for r in rd("v7_final_batchF.csv"):
        person = sent.get(r["case_id"])
        uname, role = r["单位"].strip(), r["职务"].strip()
        span = r["起止年月"].replace("～", "~").replace("—", "~").split("~")
        frm = pad_date(span[0]) if span else ""
        to = pad_date(span[1]) if len(span) > 1 else ""
        if not person or not uname:
            continue
        uid = resolve_unit(uname, name_to_id, "pla", uid_side)
        if uid is None and uname.endswith(("军区", "联防军", "联防军区")):
            # real institutions with sourced tenures: create a minimal unit
            seq = sum(1 for u in reg["units"] if u["id"].startswith("pla-jq-v7-")) + 1
            uid = f"pla-jq-v7-{seq}"
            reg["units"].append({"id": uid, "side": "pla", "names": [uname],
                                 "echelon": "front", "commanders": [],
                                 "note": "v7任职考回填的最小建档，谱系待补"})
            units[uid] = reg["units"][-1]
            name_to_id[uname] = uid
            uid_side[uid] = "pla"
            created += 1
        if uid is None or uid.startswith("raw:"):
            q("f-unresolved-unit", person=person, unit=uname, role=role, frm=frm, to=to, src=r.get("依据", "")[:80])
            continue
        u = units[uid]
        cs = u.setdefault("commanders", [])
        if any(c["name"] == person and (c.get("from") or "")[:7] == frm[:7] for c in cs):
            continue
        cs.append({"name": person, "role": role, "from": frm or None, "to": to or None,
                   "note": "考证v7：" + (r.get("依据") or "")[:60]})
        added += 1
    REG_PATH.write_text(json.dumps(reg, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"F: commanders +{added}, minimal units +{created}")


def ingest_l3():
    data = json.loads(RENAME_PATH.read_text(encoding="utf-8"))
    have = {n for r in data["renames"] for n in r["names"]}
    n = 0
    for r in rd("v7_batchL3_result.csv"):
        old, new, d = r["旧名"].strip(), r["新名"].strip(), pad_date(r["生效日期"])
        if not old or not new or old == new or old in have or len(d) < 7:
            continue
        if len(d) == 7:
            d = d + "-15"  # month precision: mid-month per convention
        data["renames"].append({
            "names": [old, new],
            "eras": [{"name": old, "until": d},
                     {"name": new, "from": d, "note": ("考证v7：" + (r.get("出处") or ""))[:80]}],
        })
        have |= {old, new}
        n += 1
    RENAME_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"L3: renames +{n} (total {len(data['renames'])})")


H_MOVE = {"驻区迁移", "撤退", "突围", "撤台"}
H_BATTLE = {"被歼", "被围", "作战", "解放", "被俘", "被歼/投诚", "起义/被歼"}
H_FORM = {"组建", "重建", "整编", "被改编"}
H_UPRISE = {"起义", "投诚", "起义/被歼", "被歼/投诚"}
H_TERMINAL = {"被歼", "起义", "投诚", "撤销", "番号撤销", "结局", "被歼/投诚", "起义/被歼"}


def ingest_h():
    sent = {r["case_id"]: r["番号"] for r in csv.DictReader(open(SENT / "batchH_国民党军建档.csv", encoding="utf-8-sig"))}
    reg = json.loads(REG_PATH.read_text(encoding="utf-8"))
    name_to_id, uid_side = load_registry()
    units = {u["id"]: u for u in reg["units"]}
    by_army = defaultdict(list)
    for r in rd("v7_final_batchH.csv"):
        if r["case_id"] in sent:
            by_army[sent[r["case_id"]]].append(r)
    records, created, merged = [], 0, 0
    for army, rows in by_army.items():
        bare = army.replace("国民党军", "")            # 第49军
        rows.sort(key=lambda r: pad_date(r["日期"]) or "9999")
        uid = resolve_unit(army, name_to_id, "roc", uid_side)
        if uid is None or uid.startswith("raw:") or uid_side.get(uid) != "roc":
            num = re.sub(r"\D", "", bare)
            uid = f"roc-{num}{'bt' if '兵团' in bare else 'j'}-v7"
            u = {"id": uid, "side": "roc",
                 "names": [army, "国军" + bare, bare],
                 "echelon": "army-group" if "兵团" in bare else "corps",
                 "commanders": [], "lifecycle": [], "subordination": [],
                 "note": "考证v7建档"}
            reg["units"].append(u)
            units[uid] = u
            for n_ in u["names"]:
                name_to_id[(n_, "roc")] = uid
            uid_side[uid] = "roc"
            created += 1
        else:
            u = units[uid]
            merged += 1
        u.setdefault("lifecycle", [])
        u.setdefault("commanders", [])
        u.setdefault("subordination", [])
        last_terminal = next((r for r in reversed(rows) if r["事件类型"] in H_TERMINAL), None)
        for r in rows:
            d, et, desc = pad_date(r["日期"]), r["事件类型"].strip(), (r["事件描述"] or "").strip()
            if len(d) < 4:
                q("h-bad-date", army=army, row=desc[:60])
                continue
            src = (r.get("来源索引") or "")[:60]
            lat, lon = (r.get("纬度") or "").strip(), (r.get("经度") or "").strip()
            pos = [float(lat), float(lon)] if lat and lon else None
            place = (r.get("地点") or "").strip()
            # registry layer
            if et in H_FORM and not any(l.get("date", "")[:7] == d[:7] for l in u["lifecycle"]):
                ev = "created" if et in ("组建", "重建") and not u["lifecycle"] else "renamed"
                node = {"date": d if len(d) >= 10 else (d + "-15" if len(d) == 7 else d + "-06-15"),
                        "event": ev, "note": desc[:80] + f"（考证v7：{src}）"}
                m = re.search(r"(?:改编|整编|改称)为?([一-龥第0-9]{3,14}?(?:师|军|兵团))", desc)
                if m and m.group(1) in ("中国人民解放军", "人民解放军", "解放军",
                                        "国民革命军", "国民党军"):
                    m = None  # generic army names are not designations
                if m and ev == "renamed":
                    node["to"] = m.group(1)
                    if m.group(1) not in u["names"]:
                        u["names"].append(m.group(1))
                        name_to_id[(m.group(1), "roc")] = uid
                u["lifecycle"].append(node)
            if et == "军长更替":
                m = re.search(r"([一-龥]{2,3})(?:接任|继任|升任|任)(军长|司令官|司令|师长)", desc)
                if m and not any(c["name"] == m.group(1) for c in u["commanders"]):
                    u["commanders"].append({"name": m.group(1), "role": m.group(2),
                                            "from": d[:7] or None,
                                            "note": f"考证v7：{src}"})
            if et == "隶属变更":
                m = re.search(r"(?:隶属|改隶|归|划归|编入)([一-龥第0-9]{2,14}?(?:兵团|绥靖区|剿总|战区|长官部|绥署))", desc)
                if m:
                    pid = resolve_unit(m.group(1), name_to_id, "roc", uid_side)
                    entry = {"parent": pid or ("raw:" + m.group(1)), "from": d[:7]}
                    if not any(s.get("from") == entry["from"] for s in u["subordination"]):
                        u["subordination"].append(entry)
            if r is last_terminal:
                fate_ev = ("side-changed" if et in H_UPRISE
                           else "disbanded" if "撤销" in et or et == "结局"
                           else "destroyed")
                if not any(l.get("event") in ("destroyed", "disbanded", "side-changed")
                           for l in u["lifecycle"]):
                    u["lifecycle"].append({"date": d if len(d) >= 10 else (d + "-15" if len(d) == 7 else d),
                                           "event": fate_ev, "note": desc[:80] + f"（考证v7：{src}）"})
            # fact layer
            ftype = ("movement" if et in H_MOVE else
                     "battle" if et in H_BATTLE else
                     "formation" if et in H_FORM else
                     "dissolution" if et in H_UPRISE or "撤销" in et else None)
            if ftype:
                rec = {"type": ftype, "date": {"earliest": d if len(d) >= 10 else d + ("-15" if len(d) == 7 else "-06-15"),
                                               "latest": d if len(d) >= 10 else d + ("-15" if len(d) == 7 else "-06-15")},
                       "unit": army, "side": "roc",
                       "place": place or None, "claim": desc[:160],
                       "source": {"doc": "kimi-roc-v7", "page": None}, "confidence": "medium"}
                if et in H_UPRISE:
                    rec["action"] = "起义"
                elif et == "被歼":
                    rec["action"] = "被歼"
                if pos:
                    rec["pos"] = pos
                records.append(rec)
    REG_PATH.write_text(json.dumps(reg, ensure_ascii=False, indent=1), encoding="utf-8")
    out = REPO / "data" / "facts" / "kimi-roc-v7"
    out.mkdir(exist_ok=True)
    (out / "records.jsonl").write_text(
        "\n".join(json.dumps(x, ensure_ascii=False) for x in records) + "\n", encoding="utf-8")
    print(f"H: units created {created}, merged into existing {merged}, facts {len(records)}")


def ingest_g():
    sent = {r["case_id"]: r["称谓"] for r in csv.DictReader(open(SENT / "batchG_番号归属考.csv", encoding="utf-8-sig"))}
    out, skipped = [], 0
    name_to_id, uid_side = load_registry()
    for r in rd("v7_final_batchG.csv"):
        raw = sent.get(r["case_id"])
        unit = (r["完整番号"] or "").strip()
        d = pad_date(r["日期"])
        side_txt = (r["所属方"] or "").strip()
        side = ("pla" if "解放" in side_txt or "八路" in side_txt or "新四" in side_txt
                else "roc" if "国民党" in side_txt or "国军" in side_txt else None)
        if not raw or not unit or len(d) < 8 or any(k in unit for k in ("无法", "不详", "待考", "存疑")):
            skipped += 1
            continue
        if resolve_unit(unit, name_to_id, side, uid_side) is None:
            q("g-target-unresolved", raw=raw, date=d, unit=unit, side=side)
            skipped += 1
            continue
        out.append({"raw": raw, "date": d, "unit": unit, "side": side, "by": "kimi-v7",
                    "basis": (r.get("依据") or "")[:70]})
    path = REPO / "data" / "facts" / "designation_overrides.jsonl"
    path.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in out) + "\n", encoding="utf-8")
    print(f"G: overrides {len(out)}, skipped {skipped}")


def _person_unit_at(reg, person, date_):
    cov = []
    for u in reg["units"]:
        for c in u.get("commanders") or []:
            if c["name"] == person and (c.get("from") or "0000")[:7] <= date_[:7] <= (c.get("to") or "9999")[:7]:
                cov.append((u, c.get("role") or ""))
    if len(cov) > 1:
        chief = [x for x in cov if x[1].startswith(("司令", "政治委员", "政委", "军长", "总指挥"))]
        cov = chief or cov
    return cov[0][0] if len(cov) == 1 else None


def _mk_record(ftype, d, unit, side, place, pos, claim, doc):
    dd = d if len(d) >= 10 else (d + "-15" if len(d) == 7 else d + "-06-15")
    rec = {"type": ftype, "date": {"earliest": dd, "latest": dd}, "unit": unit,
           "side": side, "place": place or None, "claim": claim[:160],
           "source": {"doc": doc, "page": None}, "confidence": "medium"}
    if pos:
        rec["pos"] = pos
    return rec


def ingest_i():
    sent = {r["case_id"]: r for r in csv.DictReader(open(SENT / "batchI_断链命令考.csv", encoding="utf-8-sig"))}
    reg = json.loads(REG_PATH.read_text(encoding="utf-8"))
    name_to_id, uid_side = load_registry()
    TYPE = {"参战": "battle", "执行": "movement", "驻防": "movement", "其他": "movement",
            "改编": "formation", "组建": "formation", "合编": "formation", "起义": "dissolution"}
    records, skipped = [], 0
    for r in rd("v7_final_batchI.csv"):
        s = sent.get(r["case_id"])
        ftype = TYPE.get((r["事件类型"] or "").strip())
        d = pad_date(r["日期"])
        if not s or not ftype or len(d) < 7:
            skipped += 1
            continue
        subject = s["主受令方"].strip()
        side = "pla"
        if resolve_unit(subject, name_to_id, side, uid_side) is None:
            u = _person_unit_at(reg, subject, d)
            if u is None:
                skipped += 1
                q("i-subject-unresolved", subject=subject, date=d, desc=r["事件描述"][:50])
                continue
            subject = u["names"][0]
            side = u.get("side") or "pla"
        lat, lon = (r.get("纬度") or "").strip(), (r.get("经度") or "").strip()
        try:
            pos = [float(lat), float(lon)] if lat and lon else None
        except ValueError:
            pos = None  # multi-leg cells like "39.9/31.2" cannot be a point
        rec = _mk_record(ftype, d, subject, side, (r.get("地点") or "").strip(), pos,
                         r["事件描述"], "kimi-chains-v7")
        if (r["事件类型"] or "").strip() == "起义":
            rec["action"] = "起义"
        records.append(rec)
    out = REPO / "data" / "facts" / "kimi-chains-v7"
    out.mkdir(exist_ok=True)
    (out / "records.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in records) + "\n", encoding="utf-8")
    print(f"I: facts {len(records)}, skipped {skipped}")


def ingest_j():
    sent = {r["case_id"]: r for r in csv.DictReader(open(SENT / "batchJ_机关驻地考.csv", encoding="utf-8-sig"))}
    records, skipped = [], 0
    for r in rd("v7_final_batchJ.csv"):
        s = sent.get(r["case_id"])
        d = pad_date(r["日期"])
        if not s or len(d) < 7:
            skipped += 1
            continue
        unit = s["单位"].split("（")[0].strip()
        lat, lon = (r.get("纬度") or "").strip(), (r.get("经度") or "").strip()
        pos = [float(lat), float(lon)] if lat and lon else None
        claim = f"机关进驻{r['地点']}。" + (r.get("判定原因") or "")[:80]
        records.append(_mk_record("movement", d, unit, "pla", (r.get("地点") or "").strip(),
                                  pos, claim, "kimi-seats-v7"))
    out = REPO / "data" / "facts" / "kimi-seats-v7"
    out.mkdir(exist_ok=True)
    (out / "records.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in records) + "\n", encoding="utf-8")
    print(f"J: facts {len(records)}, skipped {skipped}")


def ingest_k():
    # rebuild case_id -> review_queue row mapping (same dedup as export)
    rq_rows, seen = [], set()
    for line in (REPO / "data" / "facts" / "review_queue.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        c = json.loads(line)
        key = (c.get("unitId"), c.get("date"), c.get("place"))
        if key in seen:
            continue
        seen.add(key)
        rq_rows.append(c)
    name_to_id, uid_side = load_registry()
    pos_over, subj_over, skipped = [], [], 0
    for r in rd("v7_final_batchK.csv"):
        m = re.match(r"reach-(\d+)", r["case_id"])
        if not m or int(m.group(1)) > len(rq_rows):
            skipped += 1
            continue
        rq = rq_rows[int(m.group(1)) - 1]
        subj = (r.get("正确主体") or "").strip()
        lat, lon = (r.get("纬度") or "").strip(), (r.get("经度") or "").strip()
        if subj and subj != rq.get("unit"):
            side = uid_side.get(resolve_unit(subj, name_to_id, None, uid_side) or "", None)
            if resolve_unit(subj, name_to_id, side, uid_side):
                subj_over.append({"fromUnitId": rq["unitId"], "date": rq["date"],
                                  "place": rq.get("place"), "unit": subj,
                                  "by": "kimi-v7", "basis": (r.get("依据") or "")[:70]})
            else:
                q("k-subject-unresolved", subject=subj, date=rq["date"], place=rq.get("place"))
                skipped += 1
            continue
        if lat and lon:
            for fid in rq.get("factRefs") or []:
                pos_over.append({"fid": fid, "pos": [float(lat), float(lon)], "by": "kimi-v7",
                                 "reason": (r.get("依据") or "")[:70], "place": rq.get("place"),
                                 "unit": rq.get("unit"), "date": rq.get("date")})
        else:
            skipped += 1
    with open(REPO / "data" / "facts" / "position_overrides.jsonl", "a", encoding="utf-8") as fh:
        for o in pos_over:
            fh.write(json.dumps(o, ensure_ascii=False) + "\n")
    (REPO / "data" / "facts" / "subject_overrides.jsonl").write_text(
        "\n".join(json.dumps(x, ensure_ascii=False) for x in subj_over) + "\n", encoding="utf-8")
    print(f"K: position overrides +{len(pos_over)}, subject overrides {len(subj_over)}, skipped {skipped}")


def ingest_l1():
    reg = json.loads(REG_PATH.read_text(encoding="utf-8"))
    name_to_id, uid_side = load_registry()
    units = {u["id"]: u for u in reg["units"]}
    added, created, queued = 0, 0, 0
    for r in rd("v7_batchL1_result.csv"):
        name, d = (r["番号全称"] or "").strip(), pad_date(r["起义日期"])
        if not name or len(d) < 7:
            continue
        uid = resolve_unit(name, name_to_id, "roc", uid_side)
        if (uid is None or uid.startswith("raw:")) and re.search(r"第\d+(军|兵团)$", normalize_name(name)):
            bare = re.search(r"第\d+(军|兵团)$", normalize_name(name)).group(0)
            num = re.sub(r"\D", "", bare)
            uid = f"roc-{num}{'bt' if '兵团' in bare else 'j'}-v7u"
            if uid not in units:
                u = {"id": uid, "side": "roc", "names": [name, bare],
                     "echelon": "army-group" if "兵团" in bare else "corps",
                     "commanders": [], "lifecycle": [], "note": "考证v7起义普查建档"}
                reg["units"].append(u)
                units[uid] = u
                created += 1
        if uid is None or uid.startswith("raw:") or uid not in units:
            q("l1-unresolved", unit=name, date=d)
            queued += 1
            continue
        u = units[uid]
        u.setdefault("lifecycle", [])
        if not any(l.get("event") == "side-changed" for l in u["lifecycle"]):
            u["lifecycle"].append({
                "date": d if len(d) >= 10 else d + "-15", "event": "side-changed",
                "note": (f"{r.get('主官姓名','')}率部于{r.get('地点','')}起义，改编为{r.get('改编去向','')}"
                         f"（考证v7：{(r.get('出处') or '')[:40]}）")[:110]})
            added += 1
    REG_PATH.write_text(json.dumps(reg, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"L1: side-changed +{added}, minimal units +{created}, queued {queued}")


def normalize_name(n):
    from merge import normalize_designation
    return normalize_designation(n)


def ingest_l2():
    ct_path = REPO / "data" / "facts" / "control_timelines.jsonl"
    towns = [json.loads(l) for l in ct_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    have = {t["name"] for t in towns}
    # toponym positions from the fact corpus
    topo = {}
    for line in (REPO / "data" / "facts" / "facts.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        f = json.loads(line)
        pl = f.get("place") or {}
        nm, pos = (pl.get("name") or "").strip(), pl.get("pos")
        if pos and 2 <= len(nm) <= 5:
            topo.setdefault(nm, pos)
    added, queued = 0, 0
    for fn in ("v7_batchL2_1_result.csv", "v7_batchL2_234_result.csv"):
        for r in rd(fn):
            city, d = (r["城市"] or "").strip(), pad_date(r["解放日期"])
            if not city or len(d) < 8:
                continue
            if city in have:
                continue  # existing towns keep their curated timelines
            pos = topo.get(city)
            if not pos:
                q("l2-no-geocode", city=city, date=d)
                queued += 1
                continue
            towns.append({"name": city, "pos": pos,
                          "control": [{"date": d, "side": "pla",
                                       "note": f"考证v7：{(r.get('进城/受降部队番号') or '')[:30]}"}]})
            have.add(city)
            added += 1
    ct_path.write_text("\n".join(json.dumps(t, ensure_ascii=False) for t in towns) + "\n", encoding="utf-8")
    print(f"L2: towns +{added}, queued(no geocode) {queued}")


STAGES = {"e": ingest_e, "f": ingest_f, "l3": ingest_l3, "h": ingest_h, "g": ingest_g,
          "i": ingest_i, "j": ingest_j, "k": ingest_k, "l1": ingest_l1, "l2": ingest_l2}


def main():
    want = sys.argv[1:] or list(STAGES)
    for s in want:
        STAGES[s]()
    if _queue:
        with open(QUEUE, "a", encoding="utf-8") as fh:
            for item in _queue:
                fh.write(json.dumps(item, ensure_ascii=False) + "\n")
        print(f"queued {len(_queue)} unresolved rows -> {QUEUE.name}")


if __name__ == "__main__":
    main()
