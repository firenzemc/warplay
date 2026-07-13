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
               "统帅部", "国民政府", "东北局", "华东局", "总前委"}


def load_chronicle():
    key = (REGISTRY_PATH.stat().st_mtime_ns, FACTS_PATH.stat().st_mtime_ns)
    if _chronicle_cache["key"] != key:
        registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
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
            p = people.setdefault(name, {"name": name, "sides": set(), "tenures": []})
            if side:
                p["sides"].add(side)
            return p

        for u in units.values():
            for c in u.get("commanders") or []:
                p = person(c["name"], u.get("side"))
                p["tenures"].append({
                    "unitId": u["id"],
                    "unitName": u.get("nameZh") or (u["names"] or [u["id"]])[0],
                    "role": c.get("role"), "from": c.get("from"), "to": c.get("to"),
                    "note": c.get("note"),
                })
        for fact in all_facts:
            for part in (fact.get("issuer") or "").replace("/", "、").split("、"):
                part = part.strip()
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
            p["sides"] = sorted(p["sides"])
            p["tenures"].sort(key=lambda t: t.get("from") or "")

        _chronicle_cache.update(key=key, units=units, facts=facts_by_unit,
                                people=people, person_fids=person_fids)
    return _chronicle_cache


@app.get("/api/chronicle/units")
def chronicle_units():
    ch = load_chronicle()
    units, facts_by_unit = ch["units"], ch["facts"]
    out = []
    for u in units.values():
        facts = facts_by_unit.get(u["id"], [])
        if not facts and not u.get("lifecycle"):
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


@app.get("/api/chronicle/people")
def chronicle_people():
    ch = load_chronicle()
    out = []
    for name, p in ch["people"].items():
        fact_count = len(ch["person_fids"].get(name) or [])
        if not p["tenures"] and fact_count < 2:
            continue  # an issuer fragment seen once is noise, not a person
        out.append({
            "name": name,
            "sides": p["sides"],
            "tenureCount": len(p["tenures"]),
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


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
