from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_returns_ok():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_scenario_list_includes_the_war():
    r = client.get("/api/scenarios")
    assert r.status_code == 200
    ids = [s["id"] for s in r.json()]
    assert "quanguo-1945" in ids


def test_get_scenario_returns_full_document():
    r = client.get("/api/scenarios/quanguo-1945")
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
    assert any(h["kind"] == "event" and "碾庄" in h["name"] for h in results)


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


def test_chronicle_people_index_and_detail():
    r = client.get("/api/chronicle/people")
    assert r.status_code == 200
    people = {p["name"]: p for p in r.json()["people"]}
    assert "粟裕" in people and people["粟裕"]["factCount"] > 0
    d = client.get("/api/chronicle/people/粟裕").json()
    assert d["tenures"] and d["facts"]
    dates = [f["date"]["earliest"] for f in d["facts"]]
    assert dates == sorted(dates)
    assert all("粟裕" in (f.get("claim", "") + (f.get("issuer") or "")) or f.get("recipients")
               for f in d["facts"][:20])


def test_chronicle_people_no_duplicates_or_orgs():
    people = {p["name"]: p for p in client.get("/api/chronicle/people").json()["people"]}
    # "习仲勋等" in an issuer field is 习仲勋, not a second person
    assert not any(n.endswith("等") for n in people)
    assert "习仲勋" in people
    # institutions are not people
    assert "西野" not in people and "新华社" not in people
    # cross-side telegrams must not put a person on both sides
    assert people["毛泽东"]["sides"] == ["pla"]
    assert people["蒋介石"]["sides"] == ["roc"]


def test_chronicle_command_graph():
    g = client.get("/api/chronicle/graph").json()
    assert g["format"] == "warplay-command-graph"
    assert g["orders"] and g["nodes"]
    fids = {o["fid"] for o in g["orders"]}
    # every derived link must reference real orders, with its signal attached
    for p in g["pursuant"]:
        assert p["orderFid"] in fids and p["signal"] == "place-match"
    for r in g["relays"]:
        assert r["upFid"] in fids and r["downFid"] in fids
        assert r["inferred"] and r["places"] and 0 <= r["lagDays"] <= 15
    # person recipients route to the unit they command at the date
    mao = next(n for n in g["nodes"] if n["id"] == "p:毛泽东")
    assert mao["out"] > 0


def test_chronicle_person_positions_from_registry():
    d = client.get("/api/chronicle/people/毛泽东").json()
    titles = {p["title"] for p in d["positions"]}
    assert "中央人民政府主席" in titles
    gov = next(p for p in d["positions"] if p["title"] == "中央人民政府主席")
    assert gov["from"] == "1949-10-01" and gov["to"] == "1954-09-27"
    # people without a registry record still work, positions just empty
    assert client.get("/api/chronicle/people/粟裕").json()["positions"] == []
    # wiki positions duplicating a corpus tenure (中央军委+主席) are dropped
    assert "中国共产党中央军事委员会主席" not in titles
    # the index counts positions too, not just unit tenures
    people = {p["name"]: p for p in client.get("/api/chronicle/people").json()["people"]}
    assert people["毛泽东"]["tenureCount"] >= 6


def test_chronicle_orders_grouped_by_issuer():
    r = client.get("/api/chronicle/orders")
    assert r.status_code == 200
    data = r.json()
    assert data["orders"] and data["issuers"]
    assert any(i["name"] == "毛泽东" for i in data["issuers"])
    dates = [o["date"] for o in data["orders"]]
    assert dates == sorted(dates)


def test_chronicle_oob_tree_is_time_scoped():
    r = client.get("/api/chronicle/oob?date=1948-11-10")
    assert r.status_code == 200
    data = r.json()
    assert data["unitCount"] > 100
    assert "pla" in data["sides"] and "roc" in data["sides"]
    assert "ijn" not in data["sides"]  # Midway fleets belong to 1942, not 1948
    # 太平洋战场本版下线：1942 树应为空（数据回归时此断言反转）
    midway = client.get("/api/chronicle/oob?date=1942-06-04").json()
    assert not midway["sides"]
    assert client.get("/api/chronicle/oob?date=nope").status_code == 422


def test_labels_carry_period_names_with_eras():
    s = client.get("/api/scenarios/quanguo-1945").json()
    labels = s.get("labels") or []
    assert 25 <= len(labels) <= 80
    beiping = next(l for l in labels if l["name"] == "北平")
    eras = beiping["eras"]
    assert eras[0]["until"] == eras[1]["from"] == "1949-09-27"
