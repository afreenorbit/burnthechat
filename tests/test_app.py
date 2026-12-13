from fastapi.testclient import TestClient

import app as service


def test_discovery_and_comparison_data():
    client = TestClient(service.app)
    players = client.get("/api/players?max_age=23&min_minutes=900").json()
    assert players
    assert all(player["age"] is not None and player["age"] <= 23 and player["minutes"] >= 900 for player in players)
    first = players[0]["name"]
    detail = client.get(f"/api/players/{first}").json()
    assert all(0 <= item["percentile"] <= 100 for item in detail["percentiles"].values())
    similar = client.get(f"/api/players/{first}/similar?max_age=23").json()["results"]
    assert all(item["name"] != first and item["age"] <= 23 for item in similar)


def test_rankings_and_women_are_separate():
    client = TestClient(service.app)
    ranked = client.post("/api/rankings", json={"position": "FWD", "min_minutes": 900}).json()
    assert ranked["population"] > 0
    assert all(player["position"] == "FWD" and 0 <= player["score"] <= 100 for player in ranked["results"])
    women = client.get("/api/women?max_age=23&min_minutes=900").json()
    assert women["season"] == "2024 NWSL"
    assert all(player["age"] <= 23 and player["minutes"] >= 900 for player in women["results"])


def test_saved_research_and_report_escape(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "DB", tmp_path / "test.db")
    monkeypatch.setenv("THESYS_API_KEY", "")
    client = TestClient(service.app)
    generated = client.post("/api/generate", json={"objective": "Build a 4-3-3 squad"}).json()
    assert generated["mode"] == "local" and "Tactics(" in generated["program"]
    recruitment = client.post("/api/generate", json={"objective": "Rebuild my club midfield"}).json()
    assert all(component in recruitment["program"] for component in ("Ranking(", "Comparison(", "Tactics("))
    saved = client.post("/api/workspaces", json={"title": "My board", "kind": "generated", "state": generated})
    assert saved.status_code == 201
    assert client.get("/api/workspaces").json()[0]["title"] == "My board"
    client.post("/api/watchlist", json={"player": "Ben White"})
    assert client.get("/api/watchlist").json()[0]["name"] == "Ben White"
    client.put("/api/notes/Ben White", json={"body": "<script>alert(1)</script>"})
    report = client.get("/reports/Ben White")
    assert report.status_code == 200
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in report.text
    assert "<script>alert(1)</script>" not in report.text
