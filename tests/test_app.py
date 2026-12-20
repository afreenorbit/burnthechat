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
    for tier, label in ((1, "Women's Super League"), (2, "Women's Championship")):
        league = client.get(f"/api/women/english?tier={tier}").json()
        assert league["division"] == label and league["license"] == "CC BY-SA 4.0"
        assert league["standings"] and league["matches"]
        assert all(row["played"] == row["wins"] + row["draws"] + row["losses"] for row in league["standings"])
        assert all(league["standings"][i]["points"] >= league["standings"][i + 1]["points"] for i in range(len(league["standings"]) - 1))


def test_squad_assessment_identifies_lowest_scoring_role():
    client = TestClient(service.app)
    defenders = client.post("/api/rankings", json={"position": "DEF", "min_minutes": 450, "limit": 100}).json()["results"]
    strongest, weakest = defenders[0], defenders[-1]
    slots = [{"slot": 0, "position": "DEF", "player": strongest["name"]},
             {"slot": 1, "position": "DEF", "player": weakest["name"]}]
    assessed = client.post("/api/squad-assessment", json={"slots": slots})
    assert assessed.status_code == 200
    positions = assessed.json()["positions"]
    assert positions[0]["player"] == weakest["name"]
    assert positions[0]["score"] <= positions[1]["score"]
    assert all(candidate["name"] not in {strongest["name"], weakest["name"]} for candidate in positions[0]["alternatives"])
    covering = client.post("/api/squad-assessment", json={"slots": [{"slot": 0, "position": "FWD", "player": strongest["name"]}]})
    assert covering.status_code == 200 and covering.json()["positions"][0]["position"] == "DEF"
    assert client.post("/api/squad-assessment", json={"slots": [{"slot": 0, "position": "FWD", "player": "Nobody"}]}).status_code == 422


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


def test_development_history_and_context(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "DB", tmp_path / "development.db")
    client = TestClient(service.app)
    entry = {"player": "Test Player", "position": "MID", "played_on": "2026-12-10", "minutes": 90, "goals": 1, "assists": 0, "note": "Improved movement"}
    created = client.post("/api/development", json=entry)
    assert created.status_code == 201
    summary = client.get("/api/development-summary?player=Test%20Player").json()
    assert summary["entries"] == 1 and summary["rates"]["goals_per90"] == 1
    assert "Early sample" in summary["insight"]
    assert client.get("/api/development?player=Test%20Player").json()[0]["note"] == "Improved movement"
    assert client.delete(f"/api/development/{created.json()['id']}").status_code == 204


def test_learning_progress_persists_completed_lessons(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "DB", tmp_path / "learning.db")
    client = TestClient(service.app)
    assert client.get("/api/learning/progress").json() == {}
    assert client.post("/api/learning/progress", json={"concept": "false-nine", "score": 1}).status_code == 201
    assert client.post("/api/learning/progress", json={"concept": "false-nine", "score": 0}).json()["completed"] is True
    assert client.get("/api/learning/progress").json()["false-nine"]["score"] == 1
    assert client.post("/api/learning/progress", json={"concept": "unknown", "score": 1}).status_code == 422


def test_watchlist_snapshot_changes_stay_within_season(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "DB", tmp_path / "monitoring.db")
    client = TestClient(service.app)
    client.post("/api/watchlist", json={"player": "Ben White"})
    first = {"season": "2025/26", "label": "Week 1", "players": [{"name": "Ben White", "minutes": 90, "goals": 0, "assists": 0}]}
    second = {"season": "2025/26", "label": "Week 2", "players": [{"name": "Ben White", "minutes": 180, "goals": 1, "assists": 0}]}
    assert client.post("/api/snapshots", json=first).status_code == 201
    assert client.get("/api/monitoring?season=2025/26").json()["changes"][0]["delta"] is None
    assert client.post("/api/snapshots", json=second).status_code == 201
    monitored = client.get("/api/monitoring?season=2025/26").json()
    assert monitored["changes"][0]["delta"] == {"minutes": 90, "goals": 1, "assists": 0}
    assert monitored["alerts"][0]["name"] == "Ben White"
    alert = monitored["alerts"][0]
    assert alert["reviewed"] is False
    assert client.post(f"/api/monitoring/alerts/{alert['snapshot_id']}/Ben%20White/review").status_code == 200
    assert client.get("/api/monitoring?season=2025/26").json()["alerts"][0]["reviewed"] is True
    assert client.post("/api/monitoring/alerts/999/Unknown/review").status_code == 404
    assert "Ben White" in client.get("/monitoring/report?season=2025/26").text
    assert "Signals worth reviewing" in client.get("/monitoring/report?season=2025/26").text


def test_demo_pack_populates_empty_screens_without_duplicates(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "DB", tmp_path / "demo.db")
    client = TestClient(service.app)
    assert client.post("/api/demo/load").status_code == 200
    assert client.post("/api/demo/load").status_code == 200
    assert len(client.get("/api/watchlist").json()) == 3
    monitored = client.get("/api/monitoring?season=Demo%202024/25").json()
    assert len(monitored["snapshots"]) == 2
    assert len(monitored["changes"]) == 3
    assert "Example checkpoint" in monitored["latest"]
    assert len(client.get("/api/development?player=Demo%20Player").json()) == 3
    workspaces = client.get("/api/workspaces").json()
    assert len(workspaces) == 1 and workspaces[0]["state"]["mode"] == "demo"
    assert len(workspaces[0]["state"]["interactive"]["tactics"]["squad"]) == 11


def test_current_championship_data_has_provenance_and_age_filter():
    client = TestClient(service.app)
    result = client.get("/api/championship?max_age=23&min_minutes=450").json()
    assert result["source"] == "11footy" and result["license"] == "CC BY-NC 4.0"
    assert result["population"] > 0
    assert all(row["age"] <= 23 and row["minutes"] >= 450 for row in result["results"])
    assert all(result["results"][i]["contributions_per90"] >= result["results"][i + 1]["contributions_per90"] for i in range(len(result["results"]) - 1))
    pulse = client.get("/api/league-pulse").json()
    assert pulse["matches"] and pulse["built_at"] == result["built_at"]


def test_shared_workspace_comments_use_private_link(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "DB", tmp_path / "shared.db")
    client = TestClient(service.app)
    workspace_id = client.post("/api/workspaces", json={"title": "Scouting room", "kind": "generated", "state": {"objective": "Find a midfielder"}}).json()["id"]
    token = client.post(f"/api/workspaces/{workspace_id}/share").json()["token"]
    assert token == client.post(f"/api/workspaces/{workspace_id}/share").json()["token"]
    assert client.get("/api/shared/unknown").status_code == 404
    assert client.post(f"/api/shared/{token}/comments", json={"author": "Alex", "body": "Watch the passing range"}).status_code == 201
    shared = client.get(f"/api/shared/{token}").json()
    assert shared["workspace"]["title"] == "Scouting room"
    assert shared["comments"][0]["body"] == "Watch the passing range"
    assert client.delete(f"/api/workspaces/{workspace_id}").status_code == 204
    assert client.get(f"/api/shared/{token}").status_code == 404


def test_latest_release_check_uses_bounded_cache(monkeypatch):
    client = TestClient(service.app)
    calls = []
    saved = service.championship_data()
    monkeypatch.setattr(service, "fetch_compact", lambda: (calls.append(1), saved)[1])
    service.SOURCE_CACHE.update({"data": None, "expires": 0.0})
    assert client.get("/api/championship?fresh=true").json()["checked_latest"] is True
    assert client.get("/api/league-pulse?fresh=true").status_code == 200
    assert len(calls) == 1
    service.SOURCE_CACHE.update({"data": None, "expires": 0.0})


def test_weekly_brief_labels_season_rates_and_source_window():
    client = TestClient(service.app)
    result = client.get("/api/weekly-brief").json()
    assert result["matches"] and result["talents"]
    assert all(result["start"] <= match["date"] <= result["end"] for match in result["matches"])
    assert "season-to-date" in result["method"]
    report = client.get("/weekly-brief")
    assert report.status_code == 200 and "11footy" in report.text and "Print / save PDF" in report.text


def test_weekly_brief_can_check_latest_and_build_artifact(tmp_path, monkeypatch):
    from scripts.build_weekly_brief import build

    saved = service.championship_data()
    monkeypatch.setattr(service, "fetch_compact", lambda: saved)
    service.SOURCE_CACHE.update({"data": None, "expires": 0.0})
    client = TestClient(service.app)
    current = client.get("/api/weekly-brief?fresh=true").json()
    assert current["checked_latest"] is True and current["built_at"] == saved[2]["built_at"]
    assert client.get("/weekly-brief?fresh=true").status_code == 200
    result = build(tmp_path / "brief", fresh=False)
    assert result["source_release"] == saved[2]["built_at"]
    assert (tmp_path / "brief" / "weekly-brief.html").exists()
    assert (tmp_path / "brief" / "weekly-brief.json").exists()
    service.SOURCE_CACHE.update({"data": None, "expires": 0.0})


def test_question_brief_grounds_named_players_and_clubs():
    assert service.mentioned_players("Salah or Palmer: who should we build around?") == ["Mohamed Salah", "Cole Palmer"]
    assert service.mentioned_players("Best young centre-back under 21") == []
    brief = service.question_brief("Where is Man United's 4-3-3 weakest?")
    assert "Manchester United most-used 4-3-3 XI" in brief and "club=Manchester United" in brief


def test_club_eleven_and_age_filtered_rankings():
    client = TestClient(service.app)
    eleven = client.get("/api/clubs/Arsenal/eleven?formation=4-3-3").json()
    assert eleven["club"] == "Arsenal" and eleven["squad"] and eleven["positions"]
    assert all(row["position"] in ("GKP", "DEF", "MID", "FWD") for row in eleven["positions"])
    assert client.get("/api/clubs/Nowhere FC/eleven").status_code == 404
    young = client.post("/api/rankings", json={"position": "DEF", "min_minutes": 900, "limit": 5, "max_age": 21}).json()["results"]
    assert young and all(row["age"] is not None and row["age"] <= 21 for row in young)


def test_generate_stream_without_model_key(monkeypatch):
    monkeypatch.setenv("THESYS_API_KEY", "")
    response = TestClient(service.app).post("/api/generate/stream", json={"objective": "Build a 4-3-3 squad"})
    assert response.status_code == 200 and response.headers["x-dugout-mode"] == "local" and "Tactics(" in response.text


def test_edit_and_repair_requests_send_the_current_program_as_a_patch_task():
    program = 'root = Answer("x", "y", [], [])'
    edit = service.model_task(service.GenerationRequest(objective="Only players under 23", mode="edit", current=program))
    assert program in edit and "Only players under 23" in edit and "ONLY the statements" in edit
    repair = service.model_task(service.GenerationRequest(objective="Tell me about Cole Palmer", mode="repair", current=program, errors="- chart: Unknown component"))
    assert "Unknown component" in repair and program in repair
    assert service.model_task(service.GenerationRequest(objective="Best defenders")) == "Best defenders"
    assert "NOT in this dataset" in service.question_brief("Plan Man United's summer window with a budget")
