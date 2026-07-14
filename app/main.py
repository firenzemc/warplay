"""Warplay — campaign situation visualizer.

The engine is scenario-agnostic: it serves whatever valid scenario files sit
in data/scenarios/ (see docs/SCENARIO_FORMAT.md) plus the static frontend.
"""

import json
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent.parent
SCENARIO_DIR = ROOT / "data" / "scenarios"
STATIC_DIR = ROOT / "static"
REGISTRY_PATH = ROOT / "data" / "registry" / "units.json"
PEOPLE_PATH = ROOT / "data" / "registry" / "people.json"
FACTS_PATH = ROOT / "data" / "facts" / "facts.jsonl"

app = FastAPI(title="warplay", root_path=os.environ.get("BASE_PATH", ""))


def load_scenarios() -> dict[str, dict]:
    scenarios = {}
    for path in sorted(SCENARIO_DIR.glob("*.json")):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if data.get("format") != "warplay-scenario":
            continue
        scenarios[data["id"]] = data
    return scenarios


@app.get("/health")
def health():
    return {"status": "ok", "scenarios": len(load_scenarios())}


@app.get("/api/scenarios")
def list_scenarios():
    return [
        {
            "id": s["id"],
            "title": s["title"],
            "titleEn": s.get("titleEn"),
            "period": s["period"],
            "summary": s["summary"],
            "map": s.get("map"),
        }
        for s in sorted(load_scenarios().values(), key=lambda s: s["period"]["start"])
    ]


@app.get("/api/scenarios/{scenario_id}")
def get_scenario(scenario_id: str):
    scenarios = load_scenarios()
    if scenario_id not in scenarios:
        raise HTTPException(status_code=404, detail="scenario not found")
    return scenarios[scenario_id]


# chronicle view: the fact layer (registry + merged facts) as per-unit timelines.
# Read-only over whatever data files ship with the repo — still scenario-agnostic.
_chronicle_cache: dict = {"key": None, "units": None, "facts": None,
                          "people": None, "person_fids": None}

FACT_KEYS = ("fid", "type", "date", "place", "claim", "status", "action",
             "issuer", "recipients", "docTitle", "numbers", "sources", "conflict")

# issuer strings that are institutions, not people (person index skips them)
ORG_ISSUERS = {"中央", "军委", "中央军委", "中共中央", "中共中央军委", "国防部",
               "边府", "联司", "西野", "新华社", "冀中导报", "西北局", "晋绥分局",
               "西北军区", "中央工委", "军委总政", "总政治部", "中共代表",
               "统帅部", "国民政府", "东北局", "华东局", "总前委"}


def load_chronicle():
    key = (REGISTRY_PATH.stat().st_mtime_ns, FACTS_PATH.stat().st_mtime_ns,
           PEOPLE_PATH.stat().st_mtime_ns if PEOPLE_PATH.exists() else 0)
    if _chronicle_cache["key"] != key:
        registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        people_reg = (json.loads(PEOPLE_PATH.read_text(encoding="utf-8"))
                      if PEOPLE_PATH.exists() else {"people": {}})
        units = {u["id"]: u for u in registry["units"]}
        facts_by_unit: dict[str, list] = {}
        all_facts = []
        with open(FACTS_PATH, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    fact = json.loads(line)
                    facts_by_unit.setdefault(fact["unitId"], []).append(fact)
                    all_facts.append(fact)
        for facts in facts_by_unit.values():
            facts.sort(key=lambda x: x["date"]["earliest"])

        # person universe: registry commanders + person-looking issuer names
        people: dict[str, dict] = {}

        def person(name, side=None):
            # side here is a vote (the fact's side), not ground truth — cross-side
            # telegrams attach e.g. 毛泽东 to roc facts. Resolved by majority below;
            # registry commander tenures set sides authoritatively.
            p = people.setdefault(name, {"name": name, "sides": set(),
                                         "side_votes": {}, "tenures": []})
            if side:
                p["side_votes"][side] = p["side_votes"].get(side, 0) + 1
            return p

        for u in units.values():
            for c in u.get("commanders") or []:
                p = person(c["name"])
                if u.get("side"):
                    p["sides"].add(u["side"])
                p["tenures"].append({
                    "unitId": u["id"],
                    "unitName": u.get("nameZh") or (u["names"] or [u["id"]])[0],
                    "role": c.get("role"), "from": c.get("from"), "to": c.get("to"),
                    "note": c.get("note"),
                })
        for name, rec in people_reg["people"].items():
            p = person(name)
            if rec.get("side"):
                p["sides"].add(rec["side"])
            # drop wiki positions already covered by a corpus tenure
            # (unit name or alias + role == position title, e.g. 中央军委+主席)
            covered = set()
            for t in p["tenures"]:
                u = units.get(t["unitId"]) or {}
                for alias in {t["unitName"], *(u.get("names") or [])}:
                    covered.add(alias + (t.get("role") or ""))
            p["positions"] = [pos for pos in rec.get("positions") or []
                              if pos["title"] not in covered]
        for fact in all_facts:
            for part in (fact.get("issuer") or "").replace("/", "、").split("、"):
                part = part.strip()
                if len(part) >= 3 and part.endswith("等"):
                    part = part[:-1]  # "习仲勋等" is 习仲勋, not another person
                if 2 <= len(part) <= 4 and part not in ORG_ISSUERS and not part.isascii():
                    person(part, fact.get("side"))

        # one pass: person -> related fact fids (issuer, recipients, claim mention)
        person_fids: dict[str, list] = {n: [] for n in people}
        names = list(people)
        for fact in all_facts:
            hay = f"{fact.get('issuer') or ''}|{'、'.join(fact.get('recipients') or [])}|{fact.get('claim') or ''}"
            for n in names:
                if n in hay:
                    person_fids[n].append(fact["fid"])
        for p in people.values():
            if not p["sides"] and p["side_votes"]:
                top = max(p["side_votes"].values())
                p["sides"] = {s for s, c in p["side_votes"].items() if c == top}
            del p["side_votes"]
            p["sides"] = sorted(p["sides"])
            p["tenures"].sort(key=lambda t: t.get("from") or "")

        _chronicle_cache.update(key=key, units=units, facts=facts_by_unit,
                                people=people, person_fids=person_fids)
    return _chronicle_cache


@app.get("/api/chronicle/units")
def chronicle_units():
    ch = load_chronicle()
    units, facts_by_unit = ch["units"], ch["facts"]
    # a side with zero facts anywhere has no war in this dataset — its
    # registry-only units (e.g. an archived theater) stay off the index
    live_sides = {u["side"] for u in units.values() if facts_by_unit.get(u["id"])}
    out = []
    for u in units.values():
        facts = facts_by_unit.get(u["id"], [])
        if not facts and not u.get("lifecycle"):
            continue
        if u["side"] not in live_sides:
            continue
        out.append(
            {
                "id": u["id"],
                "name": u.get("nameZh") or (u["names"] or [u["id"]])[0],
                "side": u["side"],
                "echelon": u["echelon"],
                "factCount": len(facts),
                "span": {
                    "from": facts[0]["date"]["earliest"],
                    "to": facts[-1]["date"]["earliest"],
                }
                if facts
                else None,
            }
        )
    side_rank = {"pla": 0, "roc": 1}
    out.sort(key=lambda x: (side_rank.get(x["side"], 9), x["side"], -x["factCount"]))
    return {"units": out}


@app.get("/api/chronicle/units/{unit_id}")
def chronicle_unit(unit_id: str):
    ch = load_chronicle()
    units, facts_by_unit = ch["units"], ch["facts"]
    if unit_id not in units:
        raise HTTPException(status_code=404, detail="unit not found")
    u = units[unit_id]

    def display_name(uid):
        p = units.get(uid)
        return (p.get("nameZh") or (p["names"] or [p["id"]])[0]) if p else uid

    subs = u.get("subordination") or []
    if isinstance(subs, str):
        subs = [subs]
    subordination = [
        {"parent": s, "parentName": display_name(s)}
        if isinstance(s, str)
        else {**s, "parentName": display_name(s.get("parent"))}
        for s in subs
    ]
    facts = [
        {k: f[k] for k in FACT_KEYS if f.get(k)}
        for f in facts_by_unit.get(unit_id, [])
    ]
    return {
        "id": u["id"],
        "name": u.get("nameZh") or (u["names"] or [u["id"]])[0],
        "names": u["names"],
        "side": u["side"],
        "echelon": u["echelon"],
        "commanders": u.get("commanders") or [],
        "subordination": subordination,
        "lifecycle": u.get("lifecycle") or [],
        "facts": facts,
    }


GRAPH_PATH = ROOT / "data" / "facts" / "command_graph.json"
_graph_cache: dict = {"key": None, "data": None}


@app.get("/api/chronicle/graph")
def chronicle_graph():
    """Command graph derived by tools/factstore/command_graph.py."""
    if not GRAPH_PATH.exists():
        raise HTTPException(status_code=404, detail="command graph not generated")
    key = GRAPH_PATH.stat().st_mtime_ns
    if _graph_cache["key"] != key:
        _graph_cache["key"] = key
        _graph_cache["data"] = json.loads(GRAPH_PATH.read_text(encoding="utf-8"))
    return _graph_cache["data"]


@app.get("/api/chronicle/people")
def chronicle_people():
    ch = load_chronicle()
    live_sides = {u["side"] for u in ch["units"].values() if ch["facts"].get(u["id"])}
    out = []
    for name, p in ch["people"].items():
        fact_count = len(ch["person_fids"].get(name) or [])
        if not p["tenures"] and fact_count < 2:
            continue  # an issuer fragment seen once is noise, not a person
        if fact_count == 0 and not any(s_ in live_sides for pt in p["tenures"]
                                       for s_ in [ch["units"][pt["unitId"]]["side"]]):
            continue  # commanders of a factless side (archived theater)
        out.append({
            "name": name,
            "sides": p["sides"],
            "tenureCount": len(p["tenures"]) + len(p.get("positions") or []),
            "factCount": fact_count,
        })
    out.sort(key=lambda x: -(x["factCount"] + 3 * x["tenureCount"]))
    return {"people": out}


@app.get("/api/chronicle/people/{name}")
def chronicle_person(name: str):
    ch = load_chronicle()
    p = ch["people"].get(name)
    if not p:
        raise HTTPException(status_code=404, detail="person not found")
    by_fid = {f["fid"]: f for facts in ch["facts"].values() for f in facts}
    facts = [by_fid[fid] for fid in ch["person_fids"].get(name) or [] if fid in by_fid]
    facts.sort(key=lambda f: f["date"]["earliest"])
    unit_names = {u["id"]: u.get("nameZh") or (u["names"] or [u["id"]])[0]
                  for u in ch["units"].values()}
    return {
        "name": name,
        "sides": p["sides"],
        "positions": p.get("positions") or [],
        "tenures": p["tenures"],
        "facts": [{**{k: f[k] for k in FACT_KEYS if f.get(k)},
                   "unitId": f["unitId"],
                   "unitName": unit_names.get(f["unitId"], f.get("unitRaw") or "")}
                  for f in facts],
    }


@app.get("/api/chronicle/orders")
def chronicle_orders():
    ch = load_chronicle()
    unit_names = {u["id"]: u.get("nameZh") or (u["names"] or [u["id"]])[0]
                  for u in ch["units"].values()}
    orders, issuers = [], {}
    for facts in ch["facts"].values():
        for f in facts:
            if f["type"] != "command":
                continue
            issuer = f.get("issuer") or "（不详）"
            issuers[issuer] = issuers.get(issuer, 0) + 1
            orders.append({
                "fid": f["fid"],
                "date": f["date"]["earliest"],
                "issuer": f.get("issuer"),
                "recipients": f.get("recipients") or [],
                "docTitle": f.get("docTitle"),
                "claim": (f.get("claim") or "")[:160],
                "unitId": f["unitId"],
                "unitName": unit_names.get(f["unitId"], f.get("unitRaw") or ""),
            })
    orders.sort(key=lambda o: o["date"])
    return {
        "issuers": sorted(({"name": k, "count": v} for k, v in issuers.items()),
                          key=lambda x: -x["count"]),
        "orders": orders,
    }


TERMINAL_EVENTS = {"destroyed", "disbanded", "dissolved", "merged-into", "side-changed"}


@app.get("/api/chronicle/oob")
def chronicle_oob(date: str = Query(pattern=r"^\d{4}-\d{2}-\d{2}$")):
    """Order of battle at a date: subordination windows containing it become
    parent→child edges; the tree is time-scrubbed, not static."""
    ch = load_chronicle()
    units = ch["units"]

    def alive(u):
        events = sorted((lc["date"], lc.get("event") == "created")
                        for lc in u.get("lifecycle") or []
                        if lc.get("date") and (lc.get("event") == "created"
                                               or lc.get("event") in TERMINAL_EVENTS))
        if not events:
            return True
        # before its first recorded event a unit exists only if that event is terminal
        state = not events[0][1]
        for d, is_created in events:
            if d > date:
                break
            state = is_created
        return state

    def commander_at(u):
        ym = date[:7]
        for c in u.get("commanders") or []:
            if (c.get("from") or "0000")[:7] <= ym <= (c.get("to") or "9999")[:7]:
                return {"name": c["name"], "role": c.get("role")}
        return None

    def facts_near(uid):
        fs = ch["facts"].get(uid)
        if not fs:
            return False
        lo, hi = fs[0]["date"]["earliest"], fs[-1]["date"]["earliest"]
        return f"{int(lo[:4]) - 1}{lo[4:]}" <= date <= f"{int(hi[:4]) + 2}{hi[4:]}"

    parent_at, involved = {}, set()
    for u in units.values():
        if not alive(u):
            continue
        # a unit whose entire fact record lies far from this date belongs to
        # another war's tree (Midway ships in 1946), whatever its windows say
        if ch["facts"].get(u["id"]) and not facts_near(u["id"]):
            continue
        subs = u.get("subordination") or []
        if isinstance(subs, str):
            subs = [subs]
        dated = [s for s in subs if isinstance(s, dict)]
        hit = next((s for s in dated
                    if (s.get("from") or "0000") <= date <= (s.get("to") or "9999")), None)
        if hit is None and not dated:
            hit = next(({"parent": s} for s in subs if isinstance(s, str)), None)
        if hit and hit.get("parent"):
            parent_at[u["id"]] = hit["parent"]
            involved.add(u["id"])
            involved.add(hit["parent"])

    def node(uid):
        u = units.get(uid)
        name = (u.get("nameZh") or (u["names"] or [uid])[0]) if u else uid
        return {"id": uid, "name": name,
                "echelon": u.get("echelon") if u else None,
                "side": u.get("side") if u else None,
                "commander": commander_at(u) if u else None,
                "children": []}

    nodes = {uid: node(uid) for uid in involved}
    ECH_RANK = {"front": 0, "army-group": 1, "corps": 2, "other": 3}
    roots = []
    for uid, n in nodes.items():
        pid = parent_at.get(uid)
        if pid and pid in nodes and pid != uid:
            nodes[pid]["children"].append(n)
        else:
            if units.get(uid) and not alive(units[uid]):
                continue
            roots.append(n)

    def has_evidence(n):
        return facts_near(n["id"]) or any(has_evidence(c) for c in n["children"])
    roots = [r for r in roots if has_evidence(r)]  # factless HQ skeletons drop out

    def sort_tree(ns):
        ns.sort(key=lambda n: (ECH_RANK.get(n["echelon"], 9), n["name"]))
        for n in ns:
            sort_tree(n["children"])
    sort_tree(roots)
    for n in nodes.values():  # a root with no side takes its children's
        if n["side"] is None and n["children"]:
            n["side"] = n["children"][0]["side"]

    sides: dict[str, list] = {}
    for r in roots:
        sides.setdefault(r["side"] or "other", []).append(r)
    return {"date": date, "unitCount": len(nodes), "sides": sides}


@app.get("/api/search")
def search(q: str = Query(min_length=1)):
    """Search events and units across all scenarios by name/description."""
    needle = q.lower()
    hits = []
    for s in load_scenarios().values():
        for ev in s["events"]:
            haystack = " ".join(
                [ev["name"], ev.get("description", ""), ev.get("result", "")]
            )
            if needle in haystack.lower():
                hits.append(
                    {
                        "scenario": s["id"],
                        "scenarioTitle": s["title"],
                        "kind": "event",
                        "id": ev["id"],
                        "name": ev["name"],
                        "date": ev["start"],
                    }
                )
        for u in s["units"]:
            haystack = " ".join([u["name"], u.get("shortName", ""), u.get("commander", "")])
            if needle in haystack.lower():
                hits.append(
                    {
                        "scenario": s["id"],
                        "scenarioTitle": s["title"],
                        "kind": "unit",
                        "id": u["id"],
                        "name": u["name"],
                        "date": u["track"][0]["date"],
                    }
                )
    return {"query": q, "results": hits}


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/chronicle")
def chronicle_page():
    return FileResponse(STATIC_DIR / "chronicle.html")


@app.get("/credits")
def credits_page():
    return FileResponse(STATIC_DIR / "credits.html")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
