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


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
