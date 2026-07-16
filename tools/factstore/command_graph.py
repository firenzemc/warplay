"""Derive the command graph from the fact table.

Data-level representation of 指令链: who issued which order to which unit,
which actions those units took pursuant to the order, and how commanders
relayed orders down the chain. Every inferred link carries its signal so
the UI can mark it honestly (宁缺勿错: weak time-only links are reported
in the gaps file, not emitted as graph edges).

Output:
  data/facts/command_graph.json  — nodes / orders / pursuant / relays
  data/facts/graph_gaps.json     — verification queue for the next
                                   large-scale research round
"""
import json
import sys
from collections import Counter
from datetime import date as _date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from merge import load_registry, resolve_unit  # noqa: E402

REPO = Path(__file__).resolve().parent.parent.parent
FACTS = REPO / "data" / "facts" / "facts.jsonl"
OUT_GRAPH = REPO / "data" / "facts" / "command_graph.json"
OUT_GAPS = REPO / "data" / "facts" / "graph_gaps.json"

ORG_ISSUERS = {"中央", "军委", "中央军委", "中共中央", "中共中央军委", "国防部",
               "边府", "联司", "西野", "新华社", "冀中导报", "西北局", "晋绥分局",
               "西北军区", "中央工委", "军委总政", "总政治部", "中共代表",
               "统帅部", "国民政府", "东北局", "华东局", "总前委"}

# recipients that are audiences, not commandable units — excluded from edges
BROADCAST = {"各地", "全国同胞", "全党", "全军", "各级党委", "各中央局", "全体指战员"}

# 合称 aliases used in telegram headers
_ALIAS_DATA = json.loads((Path(__file__).resolve().parent.parent.parent /
                          "data" / "registry" / "person_aliases.json").read_text(encoding="utf-8"))
ALIASES = _ALIAS_DATA["aliases"]

COMPOUND = {"刘邓": ["刘伯承", "邓小平"], "陈粟": ["陈毅", "粟裕"],
            "林罗": ["林彪", "罗荣桓"], "林罗刘": ["林彪", "罗荣桓", "刘亚楼"],
            "刘陈邓": ["刘伯承", "陈毅", "邓小平"], "彭习": ["彭德怀", "习仲勋"],
            "粟张": ["粟裕", "张震"], "谭王": ["谭震林", "王建安"],
            "陈谢": ["陈赓", "谢富治"], "贺李": ["贺龙", "李井泉"],
            "贺习": ["贺龙", "习仲勋"], "杨罗": ["杨得志", "罗瑞卿"],
            "杨罗耿": ["杨得志", "罗瑞卿", "耿飚"],
            # unambiguous single-surname telegram shorthand in this corpus
            "彭": ["彭德怀"], "粟": ["粟裕"], "习": ["习仲勋"], "贺": ["贺龙"],
            "聂": ["聂荣臻"], "林": ["林彪"]}
COMPOUND.update(_ALIAS_DATA.get("compounds", {}))  # kimi-verified expansions

PURSUANT_WINDOW = 15   # days an action may lag its order
RELAY_WINDOW = 15      # days a commander may relay an order down


# routing words inside recipient strings: 中央转林彪同志并告陈赓 = 3 parts
import re as _re
ROUTE_SPLIT = _re.compile(r"并请转陈|并请转|转陈|并转|并告|并|转|及|，|,")

PERSON_STOPWORDS = {"同志", "主席", "司令", "首长", "诸位", "先生"}
PERSON_STOPWORDS |= set(_ALIAS_DATA.get("nonPersons", []))  # kimi-verified


def canonical_person(name, fullname_pool):
    """毛主席/德怀同志/少奇 -> canonical full name; None if not person-like."""
    n = _re.sub(r"(同志|先生)$", "", name.strip()).strip()
    if n in PERSON_STOPWORDS or not n:
        return None
    n = ALIASES.get(n, n)
    if n in fullname_pool:
        return n
    if len(n) == 2:  # given-name-only telegram style: unique match wins
        hits = [f for f in fullname_pool if len(f) == 3 and f[1:] == n]
        if len(hits) == 1:
            return hits[0]
    return n if 2 <= len(n) <= 4 and not n.isascii() else None


def day(d):
    return _date.fromisoformat(d).toordinal()


def issuer_kind(name):
    if name in ORG_ISSUERS or len(name) > 4:
        return "org"
    return "person" if not name.isascii() else "org"


def issuer_persons(issuer, pool=frozenset()):
    """Component person names inside a possibly compound issuer string."""
    out = []
    for part in issuer.replace("/", "、").split("、"):
        part = part.strip()
        if part in COMPOUND:
            out.extend(COMPOUND[part])
        elif part not in ORG_ISSUERS and 2 <= len(part) <= 6:
            c = canonical_person(part, pool)
            if c and 2 <= len(c) <= 4:
                out.append(c)
    return out


def main():
    name_to_id, uid_side = load_registry()
    reg = json.loads((REPO / "data" / "registry" / "units.json").read_text(encoding="utf-8"))
    units = {u["id"]: u for u in reg["units"]}

    facts, by_unit = [], {}
    with open(FACTS, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                fact = json.loads(line)
                facts.append(fact)
                by_unit.setdefault(fact.get("unitId"), []).append(fact)
    for fs in by_unit.values():
        fs.sort(key=lambda x: x["date"]["earliest"])

    # commander tenure index: person -> [(unitId, from, to)]
    tenures = {}
    for u in units.values():
        for c in u.get("commanders") or []:
            tenures.setdefault(c["name"], []).append(
                (u["id"], c.get("from") or "0000", c.get("to") or "9999"))

    # tenure index rebuilt with roles for 主官 preference
    tenures_r = {}
    for u in units.values():
        for c in u.get("commanders") or []:
            tenures_r.setdefault(c["name"], []).append(
                (u["id"], c.get("from") or "0000", c.get("to") or "9999",
                 c.get("role") or ""))

    def unit_of_person(p, date_):
        """Unit a person commands at a date; None when zero or ambiguous."""
        covering = [(u_, role) for u_, frm, to, role in tenures_r.get(p, [])
                    if frm[:7] <= date_[:7] <= to[:7]]
        if not covering:
            return None
        if len(covering) > 1:
            # a leader holding 军委 seats + a field command: field unit wins
            field = [c for c in covering if not c[0].startswith("org")]
            covering = field or covering
        if len(covering) > 1:
            # concurrent posts (西野副司令 + 1纵司令): the 主官 seat is the
            # one orders are addressed to
            chief = [c for c in covering
                     if c[1].startswith(("司令", "政治委员", "政委", "军长", "师长", "总指挥"))]
            covering = chief or covering
        return covering[0][0] if len(covering) == 1 else None

    # full-name pool for alias/given-name resolution: registry tenures,
    # compound components, head-figure registry, frequent issuer full names
    pool = set(tenures_r) | {p for ps in COMPOUND.values() for p in ps}
    ppl_reg = REPO / "data" / "registry" / "people.json"
    if ppl_reg.exists():
        pool |= set(json.loads(ppl_reg.read_text(encoding="utf-8"))["people"])
    iss_freq = Counter()
    for f in facts:
        if f.get("type") == "command":
            for part in (f.get("issuer") or "").replace("/", "、").split("、"):
                part = part.strip()
                if len(part) == 3 and not part.isascii() and part not in ORG_ISSUERS:
                    iss_freq[part] += 1
    pool |= {n for n, c in iss_freq.items() if c >= 2}
    # recipient-side full names recur too (邓子恢 as addressee only)
    rec_freq = Counter()
    for f in facts:
        if f.get("type") == "command":
            for rr in f.get("recipients") or []:
                for part in ROUTE_SPLIT.split(rr):
                    for p in part.split("、"):
                        p = p.strip()
                        if len(p) == 3 and not p.isascii():
                            rec_freq[p] += 1
    pool |= {n for n, c in rec_freq.items() if c >= 2}

    orders, gaps_unresolved = [], Counter()
    for f in facts:
        if f.get("type") != "command" or not f.get("issuer"):
            continue
        recips = []
        raw_recips = []
        for rr in f.get("recipients") or []:
            raw_recips.extend(p.strip() for p in ROUTE_SPLIT.split(rr) if p.strip())
        expanded = []
        for r in raw_recips:
            # 子恢（邓子恢）: the parenthetical is the canonical name
            m = _re.match(r"^(.+?)（(.{2,4})）$", r)
            if m and not m.group(2).isascii():
                r = m.group(2) if m.group(2) in pool or len(m.group(1)) <= 3 else m.group(1)
            if "、" in r and r.replace("、", "") in COMPOUND:
                expanded.append(r.replace("、", ""))  # 彭、习 == 彭习
            elif "、" in r:
                expanded.extend(p.strip() for p in r.split("、") if p.strip())
            else:
                expanded.append(r)
        for r in expanded:
            if not r or r in BROADCAST or r in PERSON_STOPWORDS or r.startswith("各"):
                continue
            r = canonical_person(r, pool) or r  # 毛主席/德怀同志 -> 全名
            uid = resolve_unit(r, name_to_id, f.get("side"), uid_side)
            if uid:
                recips.append({"name": r, "kind": "unit", "unitId": uid})
                continue
            if r in ORG_ISSUERS or r.endswith(("局", "分局", "党委", "工委", "前委")):
                recips.append({"name": r, "kind": "org", "unitId": None})
                continue
            if r in COMPOUND:
                uids = {unit_of_person(p, f["date"]["earliest"]) for p in COMPOUND[r]}
                uids.discard(None)
                recips.append({"name": r, "kind": "person",
                               "persons": COMPOUND[r],
                               "unitId": uids.pop() if len(uids) == 1 else None})
                continue
            if len(r) == 1:
                gaps_unresolved[r] += 1
                recips.append({"name": r, "kind": "unknown", "unitId": None})
                continue
            # orders are mostly addressed to commanders — map person to the
            # unit they command at the order date
            if 2 <= len(r) <= 4 and not r.isascii() and "、" not in r:
                uid = unit_of_person(r, f["date"]["earliest"])
                recips.append({"name": r, "kind": "person", "unitId": uid})
                if uid is None:
                    gaps_unresolved[r] += 1
                continue
            gaps_unresolved[r] += 1
            recips.append({"name": r, "kind": "unknown", "unitId": None})
        orders.append({
            "fid": f["fid"], "issuer": f["issuer"].strip(),
            "persons": issuer_persons(f["issuer"], pool),
            "recipients": recips, "side": f.get("side"),
            "date": f["date"]["earliest"],
            "title": f.get("docTitle"), "claim": f.get("claim") or "",
            "sources": [{"doc": s.get("doc"), "page": s.get("page")}
                        for s in {(s2.get("doc"), s2.get("page")): s2
                                  for s2 in f.get("sources") or []}.values()][:4],
        })

    # pursuant links: action of the recipient unit within the window whose
    # place is literally named in the order text (place-match = strong signal)
    pursuant, weak_only = [], 0
    for o in orders:
        d0 = day(o["date"])
        for r in o["recipients"]:
            uid = r["unitId"]
            if not uid or uid.startswith("raw:"):
                continue
            matched = False
            for a in by_unit.get(uid, []):
                if a.get("type") not in ("movement", "battle"):
                    continue
                lag = day(a["date"]["earliest"]) - d0
                if not 0 <= lag <= PURSUANT_WINDOW:
                    continue
                place = ((a.get("place") or {}).get("name") or "").strip()
                if len(place) >= 2 and place in (o["claim"] or ""):
                    pursuant.append({
                        "orderFid": o["fid"], "actionFid": a["fid"], "unitId": uid,
                        "lagDays": lag, "signal": "place-match", "place": place,
                        "action": (a.get("claim") or "")[:80],
                        "date": a["date"]["earliest"],
                    })
                    matched = True
            if not matched:
                weak_only += 1

    # place lexicon (from every fact's place field): the topical anchor that
    # keeps time-window inference from linking unrelated telegrams
    lexicon = set()
    for f in facts:
        for tok in ((f.get("place") or {}).get("name") or "").replace("、", "|").replace("→", "|").split("|"):
            tok = tok.strip()
            if 2 <= len(tok) <= 6 and not tok.isascii():
                lexicon.add(tok)

    def shared_places(a, b):
        return [t for t in lexicon if t in a and t in b][:4]

    # relay links: an order reaches person P (named recipient, or commander
    # of the recipient unit); P issues an order about the SAME place shortly
    # after. Time-window + place inference — every relay is marked inferred.
    by_person_orders = {}
    for o in orders:
        for p in o["persons"]:
            by_person_orders.setdefault(p, []).append(o)
    relays, seen_relay = [], {}
    for o in orders:
        d0 = day(o["date"])
        reached = set()
        for r in o["recipients"]:
            if r["kind"] == "person":
                reached.update(r.get("persons") or [r["name"]])
            elif r["unitId"] and not r["unitId"].startswith("raw:"):
                for p, spans in tenures.items():
                    if any(u_ == r["unitId"] and frm[:7] <= o["date"][:7] <= to[:7]
                           for u_, frm, to in spans):
                        reached.add(p)
        for p in reached:
            for o2 in by_person_orders.get(p, []):
                if o2["fid"] == o["fid"] or p in o["persons"]:
                    continue  # self-relay of one's own order is not a chain
                lag = day(o2["date"]) - d0
                key = (o["fid"], o2["fid"])
                if not (0 <= lag <= RELAY_WINDOW):
                    continue
                if key in seen_relay:
                    seen_relay[key]["via"] = "、".join(
                        sorted(set(seen_relay[key]["via"].split("、")) | {p}))
                    continue
                places = shared_places(o["claim"] or "", o2["claim"] or "")
                if not places:
                    continue
                rel = {"upFid": o["fid"], "downFid": o2["fid"],
                       "via": p, "lagDays": lag, "places": places,
                       "inferred": True}
                seen_relay[key] = rel
                relays.append(rel)

    # nodes: persons unify across roles (毛泽东 as issuer == 毛泽东 as recipient)
    nodes = {}

    def node_for(nid, kind, name, extra=None):
        n = nodes.setdefault(nid, {"id": nid, "kind": kind, "name": name,
                                   "sides": set(), "out": 0, "in": 0, **(extra or {})})
        return n

    for o in orders:
        iss, persons = o["issuer"], o["persons"]
        # compound issuers (彭德怀、习仲勋) decompose into individual person
        # nodes — a collective telegram counts for each signer
        if persons:
            targets = [node_for("p:" + p, "person", p) for p in persons]
        else:
            targets = [node_for("o:" + iss, issuer_kind(iss), iss)]
        for n in targets:
            n["out"] += 1
            if o.get("side"):
                n["sides"].add(o["side"])
        o["issuerNodes"] = [n["id"] for n in targets]
        for r in o["recipients"]:
            r_nodes = []
            if r["kind"] == "person":
                r_nodes.append(node_for("p:" + r["name"], "person", r["name"]))
            if r["unitId"] and not r["unitId"].startswith("raw:"):
                u = units.get(r["unitId"]) or {}
                r_nodes.append(node_for("u:" + r["unitId"], "unit",
                                        u.get("nameZh") or (u.get("names") or [r["name"]])[0],
                                        {"unitId": r["unitId"]}))
                r_nodes[-1]["sides"].add(u.get("side"))
            for n_ in r_nodes:
                n_["in"] += 1
            r["nodes"] = [n_["id"] for n_ in r_nodes]
    for n in nodes.values():
        n["sides"] = sorted(s for s in n["sides"] if s)

    graph = {"format": "warplay-command-graph", "version": 1,
             "nodes": sorted(nodes.values(), key=lambda n: -(n.get("out", 0) + n.get("in", 0))),
             "orders": orders, "pursuant": pursuant, "relays": relays}
    OUT_GRAPH.write_text(json.dumps(graph, ensure_ascii=False, indent=1), encoding="utf-8")

    linked_orders = {p["orderFid"] for p in pursuant}
    gaps = {
        "note": "verification queue for the next large-scale research round, graph-system view",
        "unresolvedRecipients": [{"name": k, "count": v} for k, v in gaps_unresolved.most_common()],
        "ordersWithoutPursuantAction": [
            {"fid": o["fid"], "date": o["date"], "issuer": o["issuer"],
             "recipients": [r["name"] for r in o["recipients"]], "claim": o["claim"][:60]}
            for o in orders
            if o["recipients"] and any(r["unitId"] and not r["unitId"].startswith("raw:")
                                       for r in o["recipients"])
            and o["fid"] not in linked_orders],
        "stats": {
            "orders": len(orders),
            "ordersWithResolvedRecipient": sum(1 for o in orders if any(
                r["unitId"] and not r["unitId"].startswith("raw:") for r in o["recipients"])),
            "pursuantLinks": len(pursuant),
            "relayLinks": len(relays),
            "recipientsUnresolvedDistinct": len(gaps_unresolved),
            "recipientPairsWithoutPlaceMatch": weak_only,
        },
    }
    OUT_GAPS.write_text(json.dumps(gaps, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(gaps["stats"], ensure_ascii=False, indent=1))
    print("top unresolved recipients:",
          [f"{k}×{v}" for k, v in gaps_unresolved.most_common(10)])


if __name__ == "__main__":
    main()
