from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_returns_ok():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_scenario_list_includes_huaihai():
    r = client.get("/api/scenarios")
    assert r.status_code == 200
    ids = [s["id"] for s in r.json()]
    assert "huaihai-1948-v2" in ids


def test_get_scenario_returns_full_document():
    r = client.get("/api/scenarios/huaihai-1948-v2")
    assert r.status_code == 200
    data = r.json()
    assert data["format"] == "warplay-scenario"
    assert data["units"] and data["events"] and data["sides"]


def test_get_unknown_scenario_is_404():
    assert client.get("/api/scenarios/nope").status_code == 404


def test_search_finds_battle_by_name():
    r = client.get("/api/search", params={"q": "碾庄"})
    assert r.status_code == 200
    results = r.json()["results"]
    assert any(h["kind"] == "event" and h["id"] == "nianzhuang" for h in results)


def test_search_finds_unit_by_commander():
    r = client.get("/api/search", params={"q": "刘伯承"})
    results = r.json()["results"]
    assert any(h["kind"] == "unit" for h in results)


def test_index_serves_frontend():
    r = client.get("/")
    assert r.status_code == 200
    assert "Warplay" in r.text


def test_chronicle_units_index():
    r = client.get("/api/chronicle/units")
    assert r.status_code == 200
    units = r.json()["units"]
    assert units
    u = units[0]
    assert {"id", "name", "side", "echelon", "factCount"} <= set(u)
    assert any(x["factCount"] > 0 for x in units)


def test_chronicle_unit_detail_has_timeline_material():
    r = client.get("/api/chronicle/units/roc-zb25s")
    assert r.status_code == 200
    u = r.json()
    assert u["commanders"] and u["lifecycle"]
    dates = [f["date"]["earliest"] for f in u["facts"]]
    assert dates == sorted(dates)
    for s in u["subordination"]:
        assert s["parentName"]


def test_chronicle_unknown_unit_is_404():
    assert client.get("/api/chronicle/units/nope").status_code == 404
