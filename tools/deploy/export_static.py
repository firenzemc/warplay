"""Pre-render the whole read-only API to static files for edge hosting.

Every warplay endpoint is a pure function of the data files in the repo, so
the site can ship as static assets plus a thin router. This exporter calls the
FastAPI handlers directly — the Python code stays the single source of truth;
nothing re-implements the query logic elsewhere.

Query-string endpoints become path-addressed files, which the Worker maps back:
  /api/chronicle/oob?date=1948-11-10  ->  /api/chronicle/oob/1948-11-10.json
  /api/search?q=<free text>           ->  served from search-index.json in the Worker

Usage: python3 tools/deploy/export_static.py [outdir]   (default: dist/)
"""

import json
import shutil
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from app.main import (  # noqa: E402
    chronicle_graph,
    chronicle_oob,
    chronicle_orders,
    chronicle_people,
    chronicle_person,
    chronicle_unit,
    chronicle_units,
    get_scenario,
    health,
    list_scenarios,
    load_scenarios,
)

ROOT = Path(__file__).resolve().parent.parent.parent
STATIC_DIR = ROOT / "static"


def write(out: Path, rel: str, payload) -> int:
    path = out / rel.lstrip("/")
    path.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    path.write_text(body, encoding="utf-8")
    return len(body.encode("utf-8"))


def daterange(start: str, end: str):
    d, last = date.fromisoformat(start), date.fromisoformat(end)
    while d <= last:
        yield d.isoformat()
        d += timedelta(days=1)


def build_search_index(scenarios: dict) -> list:
    """The search endpoint is a substring scan; ship only the scanned fields."""
    index = []
    for s in scenarios.values():
        for ev in s["events"]:
            index.append({
                "scenario": s["id"], "scenarioTitle": s["title"], "kind": "event",
                "id": ev["id"], "name": ev["name"], "date": ev["start"],
                "hay": " ".join([ev["name"], ev.get("description", ""),
                                 ev.get("result", "")]).lower(),
            })
        for u in s["units"]:
            index.append({
                "scenario": s["id"], "scenarioTitle": s["title"], "kind": "unit",
                "id": u["id"], "name": u["name"], "date": u["track"][0]["date"],
                "hay": " ".join([u["name"], u.get("shortName", ""),
                                 u.get("commander", "")]).lower(),
            })
    return index


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "dist")
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    total = files = 0

    # frontend: static assets plus the three page routes served as bare paths
    shutil.copytree(STATIC_DIR, out / "static")
    files += sum(1 for _ in (out / "static").rglob("*") if _.is_file())
    # flat .html files, so /chronicle serves directly — a redirect to
    # /chronicle/ would rebase the frontend's relative api/ URLs and break them
    for page in ("index.html", "chronicle.html", "credits.html"):
        src = STATIC_DIR / page
        if src.exists():
            shutil.copyfile(src, out / page)
            files += 1

    scenarios = load_scenarios()
    total += write(out, "health.json", health()); files += 1
    total += write(out, "api/scenarios.json", list_scenarios()); files += 1
    for sid in scenarios:
        total += write(out, f"api/scenarios/{sid}.json", get_scenario(sid)); files += 1

    units = chronicle_units()
    total += write(out, "api/chronicle/units.json", units); files += 1
    total += write(out, "api/chronicle/graph.json", chronicle_graph()); files += 1
    total += write(out, "api/chronicle/orders.json", chronicle_orders()); files += 1

    unit_ids = [u["id"] for u in (units.get("units") if isinstance(units, dict) else units)]
    for uid in unit_ids:
        total += write(out, f"api/chronicle/units/{uid}.json", chronicle_unit(uid)); files += 1

    people = chronicle_people()
    total += write(out, "api/chronicle/people.json", people); files += 1
    person_names = [p["name"] for p in (people.get("people") if isinstance(people, dict) else people)]
    for name in person_names:
        total += write(out, f"api/chronicle/people/{name}.json", chronicle_person(name)); files += 1

    # order of battle: one file per day of the war (the timeline scrubs daily)
    periods = [s["period"] for s in scenarios.values()]
    lo = min(p["start"] for p in periods)
    hi = max(p["end"] for p in periods)
    days = 0
    for d in daterange(lo, hi):
        total += write(out, f"api/chronicle/oob/{d}.json", chronicle_oob(d))
        files += 1
        days += 1

    total += write(out, "api/search-index.json", build_search_index(scenarios)); files += 1

    print(f"exported {files} files, {total / 1e6:.1f} MB of JSON")
    print(f"  scenarios={len(scenarios)} units={len(unit_ids)} people={len(person_names)} oob_days={days}")


if __name__ == "__main__":
    main()
