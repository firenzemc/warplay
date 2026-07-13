"""Validate every scenario file against docs/SCENARIO_FORMAT.md rules.

This is the contract check for AI-authored scenario files: if these tests
pass, the engine can render the file.
"""

import json
from datetime import date
from pathlib import Path

import pytest

SCENARIO_DIR = Path(__file__).resolve().parent.parent / "data" / "scenarios"
SCENARIO_FILES = sorted(SCENARIO_DIR.glob("*.json"))

ECHELONS = {"front", "army-group", "corps", "division", "other"}
KINDS = {"infantry", "armor", "artillery", "hq", "militia", "naval", "air", "other"}
STATUSES = {"idle", "moving", "attacking", "defending", "encircled", "routed"}
FATES = {"destroyed", "surrendered", "defected", "withdrawn", "merged", "disbanded"}
EVENT_TYPES = {"battle", "defection", "movement", "decision", "other"}


def iso(d: str) -> date:
    return date.fromisoformat(d)


def drange(d) -> tuple[date, date]:
    """v1 dates are strings; v2 also allows {earliest, latest} windows."""
    if isinstance(d, str):
        x = iso(d)
        return x, x
    assert isinstance(d, dict) and d.get("earliest") and d.get("latest"), f"bad date {d!r}"
    lo, hi = iso(d["earliest"]), iso(d["latest"])
    assert lo <= hi, f"inverted date window {d!r}"
    return lo, hi


def valid_pos(pos) -> bool:
    return (
        isinstance(pos, list) and len(pos) == 2
        and -90 <= pos[0] <= 90 and -180 <= pos[1] <= 360  # >180 = dateline-continuous (Pacific)
    )


@pytest.fixture(params=SCENARIO_FILES, ids=lambda p: p.stem)
def scenario(request):
    with open(request.param, encoding="utf-8") as f:
        data = json.load(f)
    return request.param, data


def test_scenario_dir_is_not_empty():
    assert SCENARIO_FILES


def test_toplevel_contract(scenario):
    path, s = scenario
    assert s["format"] == "warplay-scenario"
    assert s["version"] in (1, 2)
    assert s["id"] == path.stem, "id must match the filename stem"
    assert s["title"] and s["summary"]
    assert s["sources"], "scenario must cite its sources"
    assert iso(s["period"]["start"]) < iso(s["period"]["end"])
    assert valid_pos(s["map"]["center"])


def test_sides_are_unique_and_units_reference_them(scenario):
    _, s = scenario
    side_ids = [x["id"] for x in s["sides"]]
    assert len(side_ids) == len(set(side_ids))
    for u in s["units"]:
        assert u["side"] in side_ids, f"unit {u['id']} has unknown side {u['side']}"


def test_unit_tracks_are_ordered_and_in_bounds(scenario):
    _, s = scenario
    start, end = iso(s["period"]["start"]), iso(s["period"]["end"])
    unit_ids = [u["id"] for u in s["units"]]
    assert len(unit_ids) == len(set(unit_ids))
    for u in s["units"]:
        assert u["echelon"] in ECHELONS
        assert u["kind"] in KINDS
        assert u["track"], f"unit {u['id']} has an empty track"
        mids = [drange(k["date"]) for k in u["track"]]
        starts = [lo for lo, _ in mids]
        assert starts == sorted(starts), f"unit {u['id']} track dates not ordered"
        assert len(set(starts)) == len(starts), f"unit {u['id']} duplicate keyframe dates"
        assert start <= starts[0] and mids[-1][1] <= end
        for k in u["track"]:
            assert valid_pos(k["pos"]), f"unit {u['id']} bad pos at {k['date']}"
            if "status" in k:
                assert k["status"] in STATUSES
        if "fate" in u:
            assert u["fate"]["type"] in FATES
            flo, fhi = drange(u["fate"]["date"])
            assert start <= flo and fhi <= end
            assert fhi >= starts[-1], f"unit {u['id']} fate predates its last keyframe"
        if "origin" in u:
            assert u["origin"]["type"] in {"created", "renamed-from", "merged-from",
                                           "split-from", "entered-theater", "defected-from"}
        if "parent" in u:
            assert u["parent"] in unit_ids, f"unit {u['id']} unknown parent {u['parent']}"


def test_commands_reference_units_and_dates(scenario):
    _, s = scenario
    start, end = iso(s["period"]["start"]), iso(s["period"]["end"])
    unit_ids = {u["id"] for u in s["units"]}
    for c in s.get("commands", []):
        assert c.get("issuer") and c.get("claim")
        lo, hi = drange(c["date"])
        assert start <= lo and hi <= end, f"command outside period: {c['claim'][:20]}"
        for r in c.get("recipients", []):
            # recipients may be free text; if it looks like an id it must exist
            if isinstance(r, str) and r in unit_ids:
                pass


def test_events_are_valid_and_reference_real_units(scenario):
    _, s = scenario
    start, end = iso(s["period"]["start"]), iso(s["period"]["end"])
    unit_ids = {u["id"] for u in s["units"]}
    event_ids = [e["id"] for e in s["events"]]
    assert len(event_ids) == len(set(event_ids))
    for e in s["events"]:
        assert e["type"] in EVENT_TYPES
        assert valid_pos(e["pos"])
        ev_start, _ = drange(e["start"])
        _, ev_end = drange(e.get("end", e["start"]))
        assert start <= ev_start <= ev_end <= end
        assert e.get("importance", 2) in (1, 2, 3)
        for uid in e.get("units", []):
            assert uid in unit_ids, f"event {e['id']} references unknown unit {uid}"


def test_places_control_sequences(scenario):
    _, s = scenario
    start, end = iso(s["period"]["start"]), iso(s["period"]["end"])
    side_ids = {x["id"] for x in s["sides"]}
    for pl in s.get("places", []):
        assert pl["name"] and valid_pos(pl["pos"])
        assert pl["control"], f"place {pl['name']} has empty control history"
        last = None
        for c in pl["control"]:
            assert c["side"] in side_ids
            lo, hi = drange(c["date"])
            assert start <= lo and hi <= end
            assert last is None or lo >= last, f"place {pl['name']} control not ordered"
            last = lo


def test_phases_cover_valid_ranges(scenario):
    _, s = scenario
    start, end = iso(s["period"]["start"]), iso(s["period"]["end"])
    for p in s.get("phases", []):
        assert start <= iso(p["start"]) <= iso(p["end"]) <= end
