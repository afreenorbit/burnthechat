from __future__ import annotations

import csv
import html
import json
import math
import os
import re
import secrets
import sqlite3
import time
import urllib.error
import urllib.request
import zipfile
from datetime import date, timedelta
from functools import lru_cache
from typing import Literal
from pathlib import Path
from statistics import median

import numpy as np
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from pydantic import BaseModel, Field
from dotenv import load_dotenv

from analysis import METRICS, PRESETS, profile_percentiles, rank_players
from scripts.refresh_open_data import fetch_compact

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
DATA = ROOT / "data"
DB = ROOT / "halfspace.db"
MODELS = ("standard", "siamese", "triplet")

app = FastAPI(title="Dugout")
SOURCE_CACHE: dict[str, object] = {"expires": 0.0, "data": None}


def number(value: str | None) -> float | None:
    if value is None or not value.strip():
        return None
    try:
        parsed = float(value.strip().replace(",", "").rstrip("%"))
        return parsed if math.isfinite(parsed) else None
    except ValueError:
        return None


@lru_cache(maxsize=1)
def catalogue():
    with (DATA / "player_metadata.csv").open(encoding="utf-8-sig", newline="") as file:
        metadata = list(csv.DictReader(file))
    with (DATA / "player_stats.csv").open(encoding="utf-8-sig", newline="") as file:
        stats = {row["Player Name"]: row for row in csv.DictReader(file)}
    names = [row["Player Name"] for row in metadata]
    matrices = {}
    for model in MODELS:
        vectors = np.load(DATA / f"{model}_embeddings.npy")
        if len(vectors) != len(names):
            raise RuntimeError(f"{model} player count does not match metadata")
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        vectors = vectors / np.where(norms == 0, 1, norms)
        matrices[model] = vectors @ vectors.T
    return metadata, stats, names, matrices


@lru_cache(maxsize=1)
def player_ages():
    with (DATA / "player_ages.csv").open(encoding="utf-8", newline="") as file:
        return {row["Player Name"]: int(row["Age"]) for row in csv.DictReader(file)}


@lru_cache(maxsize=1)
def women_catalogue():
    with (DATA / "nwsl_players.csv").open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


@lru_cache(maxsize=1)
def english_women_data():
    with (DATA / "women_english_matches.csv").open(encoding="utf-8", newline="") as file:
        matches = list(csv.DictReader(file))
    release = json.loads((DATA / "women_english_release.json").read_text(encoding="utf-8"))
    return matches, release


def championship_data():
    with (DATA / "championship_current.csv").open(encoding="utf-8", newline="") as file:
        players = list(csv.DictReader(file))
    with (DATA / "championship_matches.csv").open(encoding="utf-8", newline="") as file:
        matches = list(csv.DictReader(file))
    release = json.loads((DATA / "championship_release.json").read_text(encoding="utf-8"))
    return players, matches, release


def live_championship_data():
    if SOURCE_CACHE["data"] is not None and time.monotonic() < SOURCE_CACHE["expires"]:
        return SOURCE_CACHE["data"]
    try:
        players, matches, release = fetch_compact()
    except (OSError, ValueError, KeyError, urllib.error.URLError, zipfile.BadZipFile) as error:
        raise HTTPException(503, "Latest public release unavailable; saved season data is still ready") from error
    SOURCE_CACHE.update({"data": (players, matches, release), "expires": time.monotonic() + 3600})
    return SOURCE_CACHE["data"]


@app.get("/api/championship")
def championship_players(position: str = "", max_age: int = Query(0, ge=0), min_minutes: int = Query(450, ge=0), sort: str = "contributions", fresh: bool = False):
    if sort not in ("contributions", "goals", "assists", "minutes"):
        raise HTTPException(422, "Choose a supported ranking")
    players, _, release = live_championship_data() if fresh else championship_data()
    year = int(release["built_at"][:4])
    output = []
    for row in players:
        minutes = int(row["minutes"] or 0)
        if minutes < min_minutes or position and row["position"] != position:
            continue
        birth = row["birth_date"]
        age = year - int(birth[:4]) - (release["built_at"][5:10] < birth[5:10]) if len(birth) >= 10 else None
        if max_age and (age is None or age > max_age):
            continue
        goals, assists = int(row["goals"] or 0), int(row["assists"] or 0)
        output.append({"name": row["name"], "club": row["club"], "position": row["position"], "age": age,
                       "minutes": minutes, "goals": goals, "assists": assists,
                       "goals_per90": round(goals * 90 / minutes, 2), "assists_per90": round(assists * 90 / minutes, 2),
                       "contributions_per90": round((goals + assists) * 90 / minutes, 2)})
    key = {"contributions": "contributions_per90", "goals": "goals_per90", "assists": "assists_per90", "minutes": "minutes"}[sort]
    output.sort(key=lambda row: (-row[key], -row["minutes"], row["name"]))
    return {"season": release["season"], "built_at": release["built_at"], "source": release["source"], "checked_latest": fresh,
            "license": release["license"], "population": len(output), "results": output[:100]}


@app.get("/api/league-pulse")
def league_pulse(fresh: bool = False):
    _, matches, release = live_championship_data() if fresh else championship_data()
    return {"season": release["season"], "built_at": release["built_at"], "source": release["source"],
            "matches": matches[:10]}


@app.get("/api/weekly-brief")
def weekly_brief(season: str = "", fresh: bool = False):
    _, matches, release = live_championship_data() if fresh else championship_data()
    end = date.fromisoformat(release["built_at"][:10])
    start = end - timedelta(days=7)
    recent = [match for match in matches if start.isoformat() <= match["date"] <= end.isoformat()]
    talents = championship_players(position="", max_age=23, min_minutes=450, sort="contributions", fresh=fresh)["results"][:5]
    updates = monitoring(season) if season else {"alerts": [], "latest": None, "previous": None}
    return {"start": start.isoformat(), "end": end.isoformat(), "season": release["season"], "checked_latest": fresh,
            "source": release["source"], "built_at": release["built_at"], "matches": recent,
            "talents": talents, "alerts": updates["alerts"], "watchlist_latest": updates.get("latest"),
            "watchlist_previous": updates.get("previous"),
            "method": "Match results are from the seven days ending at the latest available source release. Talent rates are season-to-date, not weekly player statistics. Watchlist signals require two imported snapshots."}


@app.get("/api/women")
def women_players(q: str = "", position: str = "", club: str = "", max_age: int = Query(0, ge=0), min_minutes: int = Query(450, ge=0), sort: str = "GoalsPer90"):
    metrics = {"GoalsPer90", "AssistsPer90", "XGPer90", "XAPer90"}
    if sort not in metrics:
        raise HTTPException(422, "Unsupported sort metric")
    results = []
    for row in women_catalogue():
        age = int(number(row["Age"])) if number(row["Age"]) is not None else None
        minutes = int(number(row["Minutes"]) or 0)
        if q.casefold() not in row["Player"].casefold() or position and row["Position"] != position or club and club.casefold() not in row["Club"].casefold() or max_age and (age is None or age > max_age) or minutes < min_minutes:
            continue
        results.append({"name": row["Player"], "club": row["Club"], "position": row["Position"], "age": age, "minutes": minutes, "goals_per90": number(row["GoalsPer90"]), "assists_per90": number(row["AssistsPer90"]), "xg_per90": number(row["XGPer90"]), "xa_per90": number(row["XAPer90"]), "sort_value": number(row[sort]) or 0})
    results.sort(key=lambda item: (-item["sort_value"], -item["minutes"], item["name"]))
    return {"season": "2024 NWSL", "metric": sort, "population": len(results), "results": results[:100]}


@app.get("/api/women/english")
def english_women_league(tier: int = Query(1, ge=1, le=2)):
    matches, release = english_women_data()
    selected = [row for row in matches if row["tier"] == str(tier)]
    table: dict[str, dict[str, object]] = {}
    for match in selected:
        home, away = match["home_team_name"], match["away_team_name"]
        home_goals, away_goals = int(match["home_team_score"]), int(match["away_team_score"])
        for name, goals_for, goals_against in ((home, home_goals, away_goals), (away, away_goals, home_goals)):
            row = table.setdefault(name, {"team": name, "played": 0, "wins": 0, "draws": 0, "losses": 0, "goals_for": 0, "goals_against": 0, "points": 0})
            row["played"] += 1
            row["goals_for"] += goals_for
            row["goals_against"] += goals_against
            row["wins" if goals_for > goals_against else "losses" if goals_for < goals_against else "draws"] += 1
            row["points"] += 3 if goals_for > goals_against else 1 if goals_for == goals_against else 0
    standings = [{**row, "goal_difference": row["goals_for"] - row["goals_against"]} for row in table.values()]
    standings.sort(key=lambda row: (-row["points"], -row["goal_difference"], -row["goals_for"], row["team"]))
    meta = release["seasons"][str(tier)]
    return {"division": "Women's Super League" if tier == 1 else "Women's Championship", "season": meta["season"],
            "last_match": meta["last_match"], "checked_at": release["checked_at"], "source": release["source"],
            "license": release["license"], "standings": standings,
            "matches": [{"date": row["date"], "home": row["home_team_name"], "away": row["away_team_name"],
                         "home_goals": int(row["home_team_score"]), "away_goals": int(row["away_team_score"])}
                        for row in sorted(selected, key=lambda row: row["date"], reverse=True)[:8]],
            "method": "Match-derived points use 3 for a win and 1 for a draw; official deductions are not included."}


def database():
    connection = sqlite3.connect(DB)
    connection.row_factory = sqlite3.Row
    connection.execute("""CREATE TABLE IF NOT EXISTS workspaces (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        kind TEXT NOT NULL,
        state TEXT NOT NULL,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""")
    connection.execute("""CREATE TABLE IF NOT EXISTS notes (
        player TEXT PRIMARY KEY,
        body TEXT NOT NULL,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""")
    connection.execute("""CREATE TABLE IF NOT EXISTS watchlist (
        player TEXT PRIMARY KEY,
        added_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""")
    connection.execute("""CREATE TABLE IF NOT EXISTS development (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        player TEXT NOT NULL,
        position TEXT NOT NULL,
        played_on TEXT NOT NULL,
        minutes INTEGER NOT NULL,
        goals INTEGER NOT NULL,
        assists INTEGER NOT NULL,
        note TEXT NOT NULL DEFAULT ''
    )""")
    connection.execute("""CREATE TABLE IF NOT EXISTS snapshots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        season TEXT NOT NULL,
        label TEXT NOT NULL,
        rows TEXT NOT NULL,
        imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""")
    connection.execute("""CREATE TABLE IF NOT EXISTS alert_reads (
        snapshot_id INTEGER NOT NULL,
        player TEXT NOT NULL,
        reviewed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY(snapshot_id,player)
    )""")
    connection.execute("""CREATE TABLE IF NOT EXISTS learning_progress (
        concept TEXT PRIMARY KEY,
        score INTEGER NOT NULL,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""")
    connection.execute("""CREATE TABLE IF NOT EXISTS shares (
        token TEXT PRIMARY KEY,
        workspace_id INTEGER NOT NULL UNIQUE,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""")
    connection.execute("""CREATE TABLE IF NOT EXISTS share_comments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        token TEXT NOT NULL,
        author TEXT NOT NULL,
        body TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""")
    connection.commit()
    return connection


@app.post("/api/demo/load")
def load_demo():
    """Install an idempotent, clearly labeled example research journey."""
    examples = ("Bukayo Saka", "Cole Palmer", "Declan Rice")
    metadata, stats, names, _ = catalogue()
    if any(name not in names for name in examples):
        raise HTTPException(500, "Example players are unavailable")
    with database() as db:
        for name in examples:
            db.execute("INSERT OR IGNORE INTO watchlist(player) VALUES(?)", (name,))
        demo_season = "Demo 2024/25"
        for index, label in enumerate(("Example checkpoint A", "Example checkpoint B")):
            exists = db.execute("SELECT 1 FROM snapshots WHERE season=? AND label=?", (demo_season, label)).fetchone()
            if exists:
                continue
            fraction = (0.45, 0.70)[index]
            rows = {}
            for name in examples:
                row = stats[name]
                rows[name] = {"name": name, "minutes": round((number(row.get("Minutes")) or 0) * fraction),
                              "goals": round((number(row.get("Goals")) or 0) * fraction),
                              "assists": round((number(row.get("Assists")) or 0) * fraction)}
            db.execute("INSERT INTO snapshots(season,label,rows) VALUES(?,?,?)", (demo_season, label, json.dumps(rows)))
        demo_player = "Demo Player"
        for day, minutes, goals, assists, note in (("2026-11-02", 75, 0, 1, "Found space between the lines"),
                                                    ("2026-11-09", 90, 1, 0, "Improved finishing"),
                                                    ("2026-11-16", 85, 0, 2, "Created two clear chances")):
            exists = db.execute("SELECT 1 FROM development WHERE player=? AND played_on=?", (demo_player, day)).fetchone()
            if not exists:
                db.execute("INSERT INTO development(player,position,played_on,minutes,goals,assists,note) VALUES(?,?,?,?,?,?,?)",
                           (demo_player, "MID", day, minutes, goals, assists, note))
        objective = "Rebuild my club midfield"
        roles = ["FWD"] * 3 + ["MID"] * 3 + ["DEF"] * 4 + ["GKP"]
        ranked = {role: iter(rank_players(metadata, stats, role, 900, 0, {}, 20, number)["results"]) for role in PRESETS}
        squad = {str(index): next(ranked[role])["name"] for index, role in enumerate(roles)}
        state = {"objective": objective, "program": local_program(objective), "mode": "demo",
                 "interactive": {"comparison": ["Bukayo Saka", "Cole Palmer"],
                                 "ranking": {"position": "MID", "minutes": 900, "weights": PRESETS["MID"]},
                                 "tactics": {"formation": "4-3-3", "squad": squad}}}
        exists = db.execute("SELECT id,state FROM workspaces WHERE kind='generated' AND title='Demo · Midfield rebuild'").fetchone()
        if not exists:
            db.execute("INSERT INTO workspaces(title,kind,state) VALUES(?,?,?)", ("Demo · Midfield rebuild", "generated", json.dumps(state)))
        else:
            saved_state = json.loads(exists["state"])
            if saved_state.get("mode") == "demo" and not saved_state.get("interactive", {}).get("tactics", {}).get("squad"):
                db.execute("UPDATE workspaces SET state=? WHERE id=?", (json.dumps(state), exists["id"]))
        db.commit()
    return {"loaded": True, "watchlist": len(examples), "snapshots": 2, "matches": 3, "workspace": "Demo · Midfield rebuild"}


class Workspace(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    kind: str = Field(default="discovery", max_length=40)
    state: dict = Field(default_factory=dict)


class ShareComment(BaseModel):
    author: str = Field(min_length=1, max_length=40)
    body: str = Field(min_length=1, max_length=800)


class GenerationRequest(BaseModel):
    objective: str = Field(min_length=3, max_length=500)
    prompt: str = Field(default="", max_length=100000)
    # Edit and repair send the screen's current OpenUI Lang; the model answers with a patch of changed statements.
    mode: Literal["new", "edit", "repair"] = "new"
    current: str = Field(default="", max_length=40000)
    errors: str = Field(default="", max_length=6000)


class RankingRequest(BaseModel):
    position: str = "MID"
    min_minutes: int = Field(default=450, ge=1)
    max_minutes: int = Field(default=0, ge=0)
    weights: dict[str, float] = Field(default_factory=dict)
    limit: int = Field(default=20, ge=1, le=100)
    max_age: int = Field(default=0, ge=0)


class SquadSlot(BaseModel):
    slot: int = Field(ge=0, le=10)
    position: str
    player: str = Field(min_length=1, max_length=100)


class SquadAssessmentRequest(BaseModel):
    slots: list[SquadSlot] = Field(max_length=11)


class PlayerNote(BaseModel):
    body: str = Field(default="", max_length=10000)


class WatchItem(BaseModel):
    player: str


class DevelopmentEntry(BaseModel):
    player: str = Field(min_length=1, max_length=100)
    position: str
    played_on: date
    minutes: int = Field(ge=1, le=130)
    goals: int = Field(ge=0, le=20)
    assists: int = Field(ge=0, le=20)
    note: str = Field(default="", max_length=500)


class LearningProgress(BaseModel):
    concept: str = Field(min_length=1, max_length=40)
    score: int = Field(ge=0, le=1)


LEARNING_CONCEPTS = {"false-nine", "inverted-fullback", "expected-goals"}


@app.get("/api/learning/progress")
def learning_progress():
    with database() as db:
        rows = db.execute("SELECT concept,score,updated_at FROM learning_progress ORDER BY concept").fetchall()
    return {row["concept"]: {"score": row["score"], "updated_at": row["updated_at"]} for row in rows}


@app.post("/api/learning/progress", status_code=201)
def save_learning_progress(progress: LearningProgress):
    if progress.concept not in LEARNING_CONCEPTS:
        raise HTTPException(422, "Unknown lesson")
    with database() as db:
        db.execute("""INSERT INTO learning_progress(concept,score) VALUES(?,?)
                      ON CONFLICT(concept) DO UPDATE SET score=MAX(score,excluded.score),updated_at=CURRENT_TIMESTAMP""",
                   (progress.concept, progress.score))
        db.commit()
        saved = db.execute("SELECT score FROM learning_progress WHERE concept=?", (progress.concept,)).fetchone()["score"]
    return {"concept": progress.concept, "completed": saved == 1}


class SnapshotPlayer(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    minutes: int = Field(ge=0)
    goals: int = Field(ge=0)
    assists: int = Field(ge=0)


class Snapshot(BaseModel):
    season: str = Field(min_length=4, max_length=20)
    label: str = Field(min_length=1, max_length=100)
    players: list[SnapshotPlayer] = Field(min_length=1, max_length=1000)


@app.post("/api/snapshots", status_code=201)
def import_snapshot(snapshot: Snapshot):
    known = set(catalogue()[2])
    matched = {player.name: player.model_dump() for player in snapshot.players if player.name in known}
    if not matched:
        raise HTTPException(422, "No player names matched the current watchlist catalogue")
    with database() as db:
        cursor = db.execute("INSERT INTO snapshots(season,label,rows) VALUES(?,?,?)", (snapshot.season.strip(), snapshot.label.strip(), json.dumps(matched)))
        db.commit()
    return {"id": cursor.lastrowid, "matched": len(matched), "unmatched": len(snapshot.players) - len(matched)}


@app.get("/api/monitoring")
def monitoring(season: str = ""):
    with database() as db:
        snapshots = db.execute("SELECT * FROM snapshots WHERE (?='' OR season=?) ORDER BY id DESC", (season, season)).fetchall()
        watched = [row["player"] for row in db.execute("SELECT player FROM watchlist ORDER BY player").fetchall()]
        reviewed = {(row["snapshot_id"], row["player"]) for row in db.execute("SELECT snapshot_id,player FROM alert_reads").fetchall()}
    history = [{"id": row["id"], "season": row["season"], "label": row["label"], "imported_at": row["imported_at"], "player_count": len(json.loads(row["rows"]))} for row in snapshots]
    if not snapshots:
        return {"snapshots": history, "changes": [], "alerts": [], "message": "Import a dated player-stat snapshot to start monitoring."}
    latest = snapshots[0]
    prior = next((row for row in snapshots[1:] if row["season"] == latest["season"]), None)
    current_rows = json.loads(latest["rows"])
    prior_rows = json.loads(prior["rows"]) if prior else {}
    changes = []
    for name in watched:
        current = current_rows.get(name)
        previous = prior_rows.get(name)
        if current is None:
            continue
        changes.append({"name": name, "current": current, "previous": previous, "delta": {key: current[key] - previous[key] for key in ("minutes", "goals", "assists")} if previous else None})
    alerts = []
    for change in changes:
        delta = change["delta"]
        if delta and (delta["goals"] > 0 or delta["assists"] > 0):
            alerts.append({"name": change["name"], "message": f"{delta['goals']:+} goals · {delta['assists']:+} assists since {prior['label']}", "snapshot_id": latest["id"], "reviewed": (latest["id"], change["name"]) in reviewed})
    return {"snapshots": history, "season": latest["season"], "latest": latest["label"], "previous": prior["label"] if prior else None, "changes": changes, "alerts": alerts, "message": "Changes compare cumulative totals between the latest two snapshots in the same season." if prior else "Import another snapshot for the same season to see changes."}


@app.post("/api/monitoring/alerts/{snapshot_id}/{name}/review")
def review_monitoring_alert(snapshot_id: int, name: str):
    if not any(alert["snapshot_id"] == snapshot_id and alert["name"] == name for alert in monitoring()["alerts"]):
        raise HTTPException(404, "Alert not found in the latest snapshot")
    with database() as db:
        db.execute("INSERT OR IGNORE INTO alert_reads(snapshot_id,player) VALUES(?,?)", (snapshot_id, name))
        db.commit()
    return {"reviewed": True}


@app.get("/monitoring/report", response_class=HTMLResponse)
def monitoring_report(season: str = ""):
    result = monitoring(season)
    safe = html.escape
    lines = []
    for change in result["changes"]:
        delta = change["delta"]
        movement = "No prior snapshot" if delta is None else f"{delta['minutes']:+} minutes · {delta['goals']:+} goals · {delta['assists']:+} assists"
        lines.append(f"<tr><td>{safe(change['name'])}</td><td>{safe(movement)}</td></tr>")
    rows = "".join(lines) or "<tr><td colspan='2'>No watchlisted players appear in this snapshot.</td></tr>"
    alerts = "".join(f"<li><strong>{safe(item['name'])}</strong> · {safe(item['message'])}</li>" for item in result["alerts"])
    alerts_html = f"<section><h2>Signals worth reviewing</h2><ul>{alerts}</ul></section>" if alerts else ""
    return f"""<!doctype html><html lang='en'><head><meta charset='utf-8'><title>Dugout watchlist brief</title><style>body{{font-family:Arial,sans-serif;background:#f2f1e9;color:#171d1b}}main{{max-width:780px;background:white;border:3px solid #171d1b;box-shadow:8px 8px #171d1b;margin:40px auto;padding:36px}}h1{{font-size:42px;text-transform:uppercase}}.tag{{font-size:11px;letter-spacing:2px;font-weight:900;color:#47704c}}table{{width:100%;border-collapse:collapse}}th,td{{text-align:left;padding:14px;border-bottom:1px solid #ccd7c8}}button{{background:#c6fc63;border:2px solid #171d1b;padding:10px;font-weight:900}}li{{margin:8px 0}}@media print{{body{{background:white}}main{{border:0;box-shadow:none;margin:0}}button{{display:none}}}}</style></head><body><main><div class='tag'>HALFSPACE · WATCHLIST INTELLIGENCE</div><h1>Player update brief</h1><p>{safe(result.get('season','No season'))} · Latest: {safe(result.get('latest','No snapshot'))} · Prior: {safe(result.get('previous') or 'None')}</p><p>{safe(result['message'])}</p>{alerts_html}<table><thead><tr><th>Player</th><th>Change</th></tr></thead><tbody>{rows}</tbody></table><p><button onclick='window.print()'>Print / save PDF</button></p></main></body></html>"""


@app.get("/weekly-brief", response_class=HTMLResponse)
def weekly_brief_report(season: str = "", fresh: bool = False):
    result = weekly_brief(season, fresh)
    safe = html.escape
    matches = "".join(f"<tr><td>{safe(row['date'])}</td><td>{safe(row['home'])} {safe(row['home_goals'])}–{safe(row['away_goals'])} {safe(row['away'])}</td></tr>" for row in result["matches"])
    talents = "".join(f"<tr><td>{safe(row['name'])}</td><td>{safe(row['club'])}</td><td>{row['contributions_per90']} G+A / 90</td></tr>" for row in result["talents"])
    alerts = "".join(f"<li>{safe(row['name'])}: {safe(row['message'])}</li>" for row in result["alerts"])
    return f"""<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>Dugout weekly brief</title><style>body{{font-family:Arial,sans-serif;background:#f2f1e9;color:#171d1b;margin:0}}main{{max-width:840px;margin:35px auto;background:#fff;border:3px solid #171d1b;box-shadow:8px 8px #171d1b;padding:35px}}h1{{font-size:44px;text-transform:uppercase;line-height:1}}h2{{font-size:20px;text-transform:uppercase;margin-top:30px}}.tag{{font-size:11px;font-weight:900;letter-spacing:2px;color:#47704c}}table{{width:100%;border-collapse:collapse}}th,td{{text-align:left;padding:10px;border-bottom:1px solid #d6dfd3;font-size:13px}}th{{font-size:10px;text-transform:uppercase}}.note{{font-size:11px;line-height:1.5;color:#607066}}button{{background:#c6fc63;border:2px solid #171d1b;padding:10px 16px;font-weight:900}}@media print{{body{{background:white}}main{{margin:0;border:0;box-shadow:none;padding:8px}}button{{display:none}}}}</style></head><body><main><div class='tag'>HALFSPACE · INTELLIGENCE BRIEF</div><h1>Week in focus</h1><p>{safe(result['start'])} to {safe(result['end'])} · {safe(result['season'])} Championship · Source: 11footy</p><h2>Results in this source week</h2><table><thead><tr><th>Date</th><th>Match</th></tr></thead><tbody>{matches or '<tr><td colspan="2">No matches in this source week.</td></tr>'}</tbody></table><h2>U23 season leaders</h2><table><thead><tr><th>Player</th><th>Club</th><th>Season rate</th></tr></thead><tbody>{talents}</tbody></table><h2>Watchlist signals</h2>{'<ul>'+alerts+'</ul>' if alerts else '<p>No watchlist signals in the selected snapshot pair.</p>'}<p class='note'>{safe(result['method'])} Source release: {safe(result['built_at'])}. 11footy data is CC BY-NC 4.0.</p><button onclick='window.print()'>Print / save PDF</button></main></body></html>"""


@app.get("/api/development")
def development_entries(player: str = ""):
    with database() as db:
        if player:
            rows = db.execute("SELECT * FROM development WHERE player=? ORDER BY played_on,id", (player,)).fetchall()
        else:
            rows = db.execute("SELECT * FROM development ORDER BY played_on,id").fetchall()
    return [dict(row) for row in rows]


@app.post("/api/development", status_code=201)
def add_development_entry(entry: DevelopmentEntry):
    if entry.position not in PRESETS:
        raise HTTPException(422, "Choose GKP, DEF, MID or FWD")
    with database() as db:
        cursor = db.execute("INSERT INTO development(player,position,played_on,minutes,goals,assists,note) VALUES(?,?,?,?,?,?,?)", (entry.player.strip(), entry.position, entry.played_on.isoformat(), entry.minutes, entry.goals, entry.assists, entry.note))
        db.commit()
    return {"id": cursor.lastrowid}


@app.delete("/api/development/{identifier}", status_code=204)
def delete_development_entry(identifier: int):
    with database() as db:
        cursor = db.execute("DELETE FROM development WHERE id=?", (identifier,))
        db.commit()
        if not cursor.rowcount:
            raise HTTPException(404, "Entry not found")


@app.get("/api/development-summary")
def development_summary(player: str):
    entries = development_entries(player)
    if not entries:
        return {"player": player, "entries": 0, "minutes": 0, "rates": {}, "reference": {}, "insight": "Add match data to begin tracking."}
    minutes = sum(entry["minutes"] for entry in entries)
    goals = sum(entry["goals"] for entry in entries)
    assists = sum(entry["assists"] for entry in entries)
    position = entries[-1]["position"]
    rates = {"goals_per90": round(goals * 90 / minutes, 2), "assists_per90": round(assists * 90 / minutes, 2)}
    metadata, stats, _, _ = catalogue()
    peers = [stats.get(row["Player Name"], {}) for row in metadata if row["Position"] == position]
    peers = [row for row in peers if (number(row.get("Minutes")) or 0) >= 450]
    reference = {}
    for field in ("Goals", "Assists"):
        values = [number(row.get(field)) * 90 / number(row.get("Minutes")) for row in peers if number(row.get(field)) is not None]
        reference[field.lower() + "_per90"] = round(median(values), 2) if values else None
    if minutes < 450:
        insight = "Early sample: add more matches before interpreting the rates. The reference group plays in a different competitive context."
    else:
        insight = "Track how your own rates change over time. The reference values are descriptive professional-season medians, not a talent score."
    return {"player": player, "position": position, "entries": len(entries), "minutes": minutes, "rates": rates, "reference": reference, "insight": insight}


@app.get("/api/watchlist")
def get_watchlist():
    with database() as db:
        saved = db.execute("SELECT player,added_at FROM watchlist ORDER BY added_at DESC,player").fetchall()
    metadata, stats, names, _ = catalogue()
    index = {name: i for i, name in enumerate(names)}
    output = []
    for item in saved:
        name = item["player"]
        if name not in index:
            continue
        profile = metadata[index[name]]
        row = stats.get(name, {})
        output.append({"name": name, "club": profile["Club"], "position": profile["Position"], "age": player_ages().get(name), "minutes": int(number(row.get("Minutes")) or 0), "goals": int(number(row.get("Goals")) or 0), "assists": int(number(row.get("Assists")) or 0), "added_at": item["added_at"]})
    return output


@app.post("/api/watchlist", status_code=201)
def add_watchlist(item: WatchItem):
    if item.player not in catalogue()[2]:
        raise HTTPException(404, "Player not found")
    with database() as db:
        db.execute("INSERT OR IGNORE INTO watchlist(player) VALUES(?)", (item.player,))
        db.commit()
    return {"player": item.player}


@app.delete("/api/watchlist/{name}", status_code=204)
def remove_watchlist(name: str):
    with database() as db:
        db.execute("DELETE FROM watchlist WHERE player=?", (name,))
        db.commit()


@app.get("/api/notes/{name}")
def get_note(name: str):
    if name not in catalogue()[2]:
        raise HTTPException(404, "Player not found")
    with database() as db:
        row = db.execute("SELECT body, updated_at FROM notes WHERE player=?", (name,)).fetchone()
    return {"player": name, "body": row["body"] if row else "", "updated_at": row["updated_at"] if row else None}


@app.put("/api/notes/{name}")
def save_note(name: str, note: PlayerNote):
    if name not in catalogue()[2]:
        raise HTTPException(404, "Player not found")
    with database() as db:
        db.execute("""INSERT INTO notes(player,body) VALUES(?,?)
            ON CONFLICT(player) DO UPDATE SET body=excluded.body,updated_at=CURRENT_TIMESTAMP""", (name, note.body))
        db.commit()
    return {"player": name, "saved": True}


@app.get("/reports/{name}", response_class=HTMLResponse)
def scouting_report(name: str):
    detail = player(name)
    neighbours = similar(name, position=detail["position"], min_minutes=450, max_age=0, limit=5)["results"]
    with database() as db:
        row = db.execute("SELECT body FROM notes WHERE player=?", (name,)).fetchone()
    note = row["body"] if row else ""
    stats = detail["stats"]
    minutes = stats.get("Minutes") or 0
    relevant = list(PRESETS.get(detail["position"], {}))
    evidence = []
    for key in relevant:
        if key in stats and minutes:
            evidence.append((key, round(stats[key] * 90 / minutes, 2)))
    safe = html.escape
    evidence_html = "".join(f"<div class='stat'><span>{safe(key)}</span><strong>{value}/90</strong></div>" for key, value in evidence)
    neighbours_html = "".join(f"<tr><td>{safe(candidate['name'])}</td><td>{safe(candidate['club'])}</td><td>{candidate['model_agreement']}/3</td><td>{candidate['mean_rank']}</td></tr>" for candidate in neighbours)
    note_html = f"<section><h2>Scout's notes</h2><p class='note'>{safe(note)}</p></section>" if note else ""
    return f"""<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>{safe(name)} | Dugout scouting report</title><style>
    *{{box-sizing:border-box}}body{{font-family:Arial,sans-serif;background:#f2f1e9;color:#171d1b;margin:0}}main{{max-width:860px;margin:40px auto;background:#fff;border:3px solid #171d1b;box-shadow:9px 9px #171d1b;padding:42px}}header{{border-bottom:3px solid #171d1b;padding-bottom:23px}}.brand{{font-weight:900;letter-spacing:-1px}}.tag{{font-size:10px;font-weight:900;letter-spacing:2px;color:#47704c;text-transform:uppercase}}h1{{font-size:52px;text-transform:uppercase;letter-spacing:-2px;margin:12px 0 4px}}h2{{font-size:19px;text-transform:uppercase;margin-top:32px}}.meta{{color:#607067}}.stats{{display:grid;grid-template-columns:repeat(2,1fr);gap:10px}}.stat{{border:2px solid #171d1b;background:#dcf6bd;padding:18px}}.stat span{{display:block;font-size:12px}}.stat strong{{font-size:27px}}table{{width:100%;border-collapse:collapse}}th,td{{padding:12px;border-bottom:1px solid #b9c7bd;text-align:left;font-size:13px}}th{{text-transform:uppercase;font-size:10px}}.note{{white-space:pre-wrap;line-height:1.6}}.foot{{border-top:2px solid #171d1b;padding-top:16px;font-size:11px;color:#5d6b61;margin-top:36px}}button{{background:#c6fc63;border:2px solid #171d1b;box-shadow:3px 3px #171d1b;padding:10px 16px;font-weight:900;cursor:pointer}}@media print{{body{{background:#fff}}main{{margin:0;border:0;box-shadow:none;padding:10px}}button{{display:none}}}}
    </style></head><body><main><header><div class='brand'>DUGOUT.</div><p class='tag'>Scouting report · 2024/25 Premier League</p><h1>{safe(name)}</h1><div class='meta'>{safe(detail['club'])} · {safe(detail['position'])} · {int(minutes):,} minutes</div></header><section><h2>Performance signals</h2><div class='stats'>{evidence_html}</div></section><section><h2>Statistically similar players</h2><table><thead><tr><th>Player</th><th>Club</th><th>Top-20 models</th><th>Mean rank</th></tr></thead><tbody>{neighbours_html}</tbody></table></section>{note_html}<div class='foot'>Similarity is model-based and constrained to this dataset. Per-90 statistics reflect recorded performance. This report does not estimate transfer value or future performance.</div><p><button onclick='window.print()'>Print / save PDF</button></p></main></body></html>"""


@app.get("/api/ranking/options")
def ranking_options():
    return {"metrics": METRICS, "presets": PRESETS}


@app.post("/api/rankings")
def rankings(request: RankingRequest):
    metadata, stats, _, _ = catalogue()
    try:
        ages = player_ages()
        limit = len(metadata) if request.max_age else request.limit
        ranked = rank_players(metadata, stats, request.position, request.min_minutes, request.max_minutes, request.weights, limit, number)
        rows = [dict(row, age=ages.get(row["name"])) for row in ranked["results"]]
        if request.max_age:
            rows = [row for row in rows if row["age"] is not None and row["age"] <= request.max_age]
        ranked["results"] = rows[:request.limit]
        return ranked
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@app.post("/api/squad-assessment")
def squad_assessment(request: SquadAssessmentRequest):
    metadata, stats, _, _ = catalogue()
    known = {row["Player Name"]: row for row in metadata}
    if len({slot.slot for slot in request.slots}) != len(request.slots):
        raise HTTPException(422, "Each squad position can be assigned once")
    for slot in request.slots:
        if slot.position not in PRESETS or slot.player not in known:
            raise HTTPException(422, "Choose a player from the assigned position")
    # A player covering another line (e.g. a midfielder up front in a thin squad) is scored in their own position.
    request.slots = [slot.model_copy(update={"position": known[slot.player]["Position"]}) for slot in request.slots]
    assigned = {slot.player for slot in request.slots}
    ranked = {position: rank_players(metadata, stats, position, 450, 0, {}, len(metadata), number)["results"] for position in {slot.position for slot in request.slots}}
    output = []
    for slot in request.slots:
        peers = ranked[slot.position]
        profile = next((row for row in peers if row["name"] == slot.player), None)
        alternatives = [row for row in peers if row["name"] not in assigned and row["minutes"] >= 900][:3]
        output.append({"slot": slot.slot, "position": slot.position, "player": slot.player,
                       "score": profile["score"] if profile else None,
                       "minutes": profile["minutes"] if profile else int(number(stats.get(slot.player, {}).get("Minutes")) or 0),
                       "alternatives": [{"name": row["name"], "club": row["club"], "score": row["score"]} for row in alternatives]})
    output.sort(key=lambda row: (row["score"] is None, row["score"] if row["score"] is not None else 101))
    return {"positions": output, "method": "Squad scores are weighted per-90 percentiles within position for players with at least 450 minutes. They reflect recorded performance, not tactical chemistry or transfer value."}


def quoted(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def local_program(objective: str) -> str:
    """Keep the workspace usable even before a model key is configured."""
    lower = objective.casefold()
    title = objective.strip().rstrip(".?!")
    if any(word in lower for word in ("rebuild", "recruit", "transfer plan")):
        role = "MID" if "midfield" in lower else "FWD" if any(word in lower for word in ("striker", "forward")) else "DEF" if "defend" in lower else "MID"
        return "\n".join([
            f'rank = Ranking({quoted("Candidate shortlist")}, {quoted(role)})',
            f'compare = Comparison({quoted("Compare candidates")})',
            f'pitch = Tactics({quoted("Squad fit")}, {quoted("4-3-3")}, {quoted("Place a candidate into your formation.")})',
            f'root = Workspace({quoted(title)}, {quoted("Rank, compare and test candidates in one workspace.")}, [rank, compare, pitch])',
        ])
    if any(word in lower for word in ("compare", "versus", " vs ")):
        panel = f'panel = Comparison({quoted("Player comparison")})'
        subtitle = "Put two player profiles side by side and inspect the numbers."
    elif any(word in lower for word in ("formation", "tactic", "squad", "4-3-3", "4-2-3-1", "3-5-2", "4-4-2")):
        formation = next((f for f in ("4-3-3", "4-2-3-1", "3-5-2", "4-4-2") if f in lower), "4-3-3")
        panel = f'panel = Tactics({quoted("Tactical board")}, {quoted(formation)}, {quoted("Choose a position and assign players from the dataset.")})'
        subtitle = "Explore a formation and test player combinations."
    elif any(word in lower for word in ("explain", "learn", "understand", "what is")):
        if "false nine" in lower:
            concept = "false nine"
            summary = "A central forward drops toward midfield to pull a defender out and create space for runners."
            steps = ["Start centrally|The false nine begins between the centre-backs, giving the defence a familiar reference point.", "Drop into space|When the forward moves between the lines, a centre-back must decide whether to follow or hold position.", "Attack the gap|Wide forwards or attacking midfielders run into the space created behind the defender.", "Check the trade-off|The team gains a link player but may lose a constant presence in the penalty area."]
        elif "inverted fullback" in lower:
            concept = "inverted fullback"
            summary = "A fullback moves inside during possession to add a midfielder and support progression."
            steps = ["Move inside|The fullback leaves the touchline and joins central midfield when the team has the ball.", "Build a passing option|The central position offers a safer route around pressure and supports ball retention.", "Protect the transition|The wide lane is less protected if possession is lost, so teammates must cover it."]
        elif "xg" in lower or "expected goals" in lower:
            concept = "expected goals"
            summary = "Expected goals estimates the likelihood of a shot becoming a goal from the shot's context."
            steps = ["Observe the chance|Location, angle and shot type are common inputs to an xG model.", "Read the number|A 0.20 xG chance represents roughly one goal in five similar chances, not a guarantee.", "Use a sample|Several matches provide a better signal than a single shot or isolated game."]
        else:
            concept = "football concept"
            summary = "Work through the role, movement and trade-offs behind the idea."
            steps = ["Identify the role|Start with where the player or unit operates on the pitch.", "Watch the movement|Look at how teammates and opponents respond when the shape changes.", "Consider its trade-offs|Every tactical advantage exposes another space or responsibility."]
        panel = f'panel = Explainer({quoted(title)}, {quoted(concept)}, {quoted(summary)}, [{", ".join(quoted(step) for step in steps)}])'
        subtitle = "A guided starting point for tactical learning."
    else:
        position = "MID" if "midfield" in lower else "FWD" if any(x in lower for x in ("striker", "forward")) else "DEF" if "defend" in lower else "ALL"
        panel = f'panel = Discovery({quoted("Player discovery")}, {quoted(position)})'
        subtitle = "Search the player pool and investigate model-backed alternatives."
    return panel + "\n" + f'root = Workspace({quoted(title)}, {quoted(subtitle)}, [panel])'


POSITION_WORDS = {
    "GKP": ("goalkeeper", "keeper", "shot-stopper"),
    "DEF": ("defender", "centre-back", "center-back", "centre back", "center back", "fullback", "full-back", "back four", "defence", "defense"),
    "MID": ("midfield", "midfielder", "winger", "playmaker", "number 10", "no. 10"),
    "FWD": ("striker", "forward", "centre-forward", "center-forward", "number 9", "no. 9", "goalscorer"),
}


def mentioned_players(text: str, limit: int = 3) -> list[str]:
    """Find catalogue players named in a question, by full name first, then by unique surname."""
    _, stats, names, _ = catalogue()
    lower = f" {text.casefold()} "
    found = [name for name in names if name.casefold() in lower]
    by_surname: dict[str, list[str]] = {}
    for name in names:
        surname = name.split()[-1].casefold()
        if len(surname) >= 4:
            by_surname.setdefault(surname, []).append(name)
    common = {"young", "white", "walker", "king", "james", "rice", "mount", "gray", "little", "hill", "cash", "stones", "ward", "wood", "dowell", "best", "high", "long"}
    words = {re.sub(r"'s$", "", word) for word in re.findall(r"[^\W\d_][\w'-]*", text)}
    words = {word.casefold() for word in words if word[:1].isupper() or word.casefold() not in common}
    for word in words:
        if word in by_surname and not any(name in found for name in by_surname[word]):
            found.append(max(by_surname[word], key=lambda name: number(stats.get(name, {}).get("Minutes")) or 0))
    found.sort(key=lambda name: lower.find(name.casefold()) if name.casefold() in lower else lower.find(name.split()[-1].casefold()))
    return found[:limit]


def formation_roles(formation: str) -> list[str]:
    """Slot roles in the same order the tactical board draws them: forwards first, goalkeeper last."""
    rows = [*reversed([int(part) for part in formation.split("-")]), 1]
    return [("GKP" if row == len(rows) - 1 else "DEF" if row == len(rows) - 2 else "FWD" if row == 0 else "MID") for row, count in enumerate(rows) for _ in range(count)]


def mentioned_club(text: str) -> str:
    metadata, _, _, _ = catalogue()
    clubs = sorted({row["Club"] for row in metadata})
    lower = text.casefold()
    aliases = {"man city": "Manchester City", "man united": "Manchester United", "man utd": "Manchester United", "spurs": "Tottenham Hotspur", "wolves": "Wolverhampton Wanderers", "villa": "Aston Villa", "forest": "Nottingham Forest", "palace": "Crystal Palace", "brighton": "Brighton & Hove Albion", "newcastle": "Newcastle United", "west ham": "West Ham United", "leicester": "Leicester City", "ipswich": "Ipswich Town"}
    for alias, club in aliases.items():
        if alias in lower:
            return club
    return next((club for club in clubs if club.casefold() in lower or club.split()[0].casefold() in lower.split()), "")


@app.get("/api/clubs/{club}/eleven")
def club_eleven(club: str, formation: str = "4-3-3"):
    """The club's most-used players for each slot, scored against same-role league peers."""
    if formation not in ("4-3-3", "4-2-3-1", "3-5-2", "4-4-2"):
        raise HTTPException(422, "Unsupported formation")
    metadata, stats, names, _ = catalogue()
    squad = [row for row in metadata if row["Club"] == club]
    if not squad:
        raise HTTPException(404, "Club not found")
    by_role: dict[str, list[str]] = {}
    for row in sorted(squad, key=lambda row: -(number(stats.get(row["Player Name"], {}).get("Minutes")) or 0)):
        by_role.setdefault(row["Position"], []).append(row["Player Name"])
    roles = formation_roles(formation)
    position_of = {row["Player Name"]: row["Position"] for row in squad}
    neighbours = {"FWD": ["MID"], "MID": ["FWD", "DEF"], "DEF": ["MID"], "GKP": []}
    taken: set[str] = set()
    picks: dict[int, str] = {}
    # Fill every slot from its own line first; thin lines then borrow the next most-used neighbour,
    # who is still scored in their own position.
    for lines_for in (lambda role: [role], lambda role: neighbours[role]):
        for index, role in enumerate(roles):
            if index in picks:
                continue
            pick = next((name for line in lines_for(role) for name in by_role.get(line, []) if name not in taken), "")
            if pick:
                taken.add(pick)
                picks[index] = pick
    slots = [SquadSlot(slot=index, position=position_of[name], player=name) for index, name in sorted(picks.items())]
    assessment = squad_assessment(SquadAssessmentRequest(slots=slots)) if slots else {"positions": [], "method": ""}
    return {"club": club, "formation": formation, "squad": {str(slot.slot): slot.player for slot in slots}, **assessment}


def mentioned_position(text: str) -> str:
    lower = text.casefold()
    return next((position for position, words in POSITION_WORDS.items() if any(word in lower for word in words)), "")


def mentioned_age(text: str) -> int:
    lower = text.casefold()
    for marker in ("under ", "u", "younger than "):
        for age in range(18, 31):
            if f"{marker}{age}" in lower:
                return age
    return 23 if any(word in lower for word in ("young", "youth", "prospect", "wonderkid")) else 0


def question_brief(objective: str) -> str:
    """Real numbers the model may cite. Components fetch the same data, so screens stay grounded."""
    metadata, stats, names, _ = catalogue()
    ages = player_ages()
    lines = ["DATA (2024/25 Premier League snapshot; cite only these facts):"]
    players = mentioned_players(objective)
    for name in players:
        detail = player(name)
        info = f"- {name}: {detail['club']}, position {detail['position']}, age {detail['age'] or 'unknown'}, {int(detail['stats'].get('Minutes', 0))} minutes, {int(detail['stats'].get('Goals', 0))} goals, {int(detail['stats'].get('Assists', 0))} assists."
        pct = "; ".join(f"{metric} {value['per90']}/90 ({value['percentile']}th pct)" for metric, value in detail["percentiles"].items() if metric != "Saves" or detail["position"] == "GKP")
        lines.append(info + " Within-position per-90: " + pct + ".")
        alike = similar(name, "", 600, 0, 5)["results"]
        lines.append(f"  Most similar to {name} (3-model consensus): " + "; ".join(f"{row['name']} ({row['club']}, {row['position']}, age {row['age'] or '?'}, {row['model_agreement']}/3 models)" for row in alike) + ".")
    club = mentioned_club(objective)
    if club:
        formation = next((f for f in ("4-3-3", "4-2-3-1", "3-5-2", "4-4-2") if f in objective), "4-3-3")
        eleven = club_eleven(club, formation)
        lines.append(f"- {club} most-used {formation} XI, weakest first (score = weighted per-90 percentile vs same-role peers, 0-100): " + "; ".join(f"{row['position']} {row['player']} {row['score'] if row['score'] is not None else 'low sample'}" + (f" (alternatives: {', '.join(alt['name'] + ' ' + str(alt['score']) for alt in row['alternatives'][:2])})" if row['alternatives'] else "") for row in eleven["positions"]) + ".")
    position = mentioned_position(objective)
    max_age = mentioned_age(objective)
    if position or not (players or club):
        role = position or "MID"
        ranked = rankings(RankingRequest(position=role, min_minutes=900, limit=6, max_age=max_age))["results"]
        label = f"Top {role} by default weighted per-90 percentile score" + (f", age {max_age} or under" if max_age else "")
        lines.append(f"- {label}: " + "; ".join(f"{row['name']} ({row['club']}, age {row['age'] or '?'}, score {row['score']}, best: {row['evidence'][0]['metric']} {row['evidence'][0]['per90']}/90)" for row in ranked if row["evidence"]) + ".")
    if club:
        lines.append("Caveat: squad scores use per-90 volume stats, so players in dominant or low-block teams can be under- or over-rated. Present weak spots as where to scout next, not as final verdicts.")
    if any(word in objective.casefold() for word in ("£", "$", "€", "budget", "fee", "price", "cost", "million", "window", "afford")):
        lines.append("- Transfer fees, wages and market values are NOT in this dataset. Never invent prices or budgets; say fees are outside the data and plan by need, age and performance instead.")
    lines.append(f"Detected: players={players or 'none'}, club={club or 'none'}, position={position or 'none'}, max_age={max_age or 'none'}. Positions in this dataset are GKP, DEF, MID, FWD; wingers such as Saka are listed as MID.")
    return "\n".join(lines)


def model_request(request: GenerationRequest, stream: bool) -> urllib.request.Request:
    key = os.getenv("THESYS_API_KEY")
    body = json.dumps({
        "model": os.getenv("THESYS_MODEL", "google/gemini-3.5-flash-free"),
        "stream": stream,
        "messages": [
            {"role": "system", "content": request.prompt + "\n\n" + question_brief(request.objective) + "\n\nReturn OpenUI Lang only, no code fences or prose."},
            {"role": "user", "content": model_task(request)},
        ],
    }).encode()
    return urllib.request.Request("https://api.thesys.dev/v1/chat/completions", data=body, headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})


def model_task(request: GenerationRequest) -> str:
    if request.mode == "edit" and request.current:
        return (f"The screen currently shown is this OpenUI Lang program:\n{request.current}\n\n"
                f"Edit request: {request.objective}\n\nOutput ONLY the statements that change or are new (a patch). "
                "Reuse existing statement names. Update root's headline/summary if the answer changes.")
    if request.mode == "repair" and request.current:
        return (f"This OpenUI Lang program failed to render:\n{request.current}\n\n"
                f"The renderer reported:\n{request.errors}\n\n"
                "Output ONLY the corrected statements (a patch) so every listed error is fixed. Keep everything else unchanged.")
    return request.objective


def strip_fences(program: str) -> str:
    program = program.strip()
    if program.startswith("```"):
        program = "\n".join(line for line in program.splitlines() if not line.startswith("```")).strip()
    return program


@app.post("/api/generate")
def generate(request: GenerationRequest):
    if not os.getenv("THESYS_API_KEY"):
        return {"program": local_program(request.objective), "mode": "local"}
    if not request.prompt:
        raise HTTPException(400, "OpenUI component prompt is required")
    try:
        with urllib.request.urlopen(model_request(request, False), timeout=45) as response:
            result = json.load(response)
        return {"program": strip_fences(result["choices"][0]["message"]["content"]), "mode": "gateway"}
    except urllib.error.HTTPError as error:
        raise HTTPException(503 if error.code in (429, 502, 503, 504) else 502, f"The model is unavailable right now (HTTP {error.code}). Try again.") from error
    except (urllib.error.URLError, KeyError, IndexError, ValueError, TimeoutError) as error:
        raise HTTPException(502, f"The model did not answer: {error}") from error


@app.post("/api/generate/stream")
def generate_stream(request: GenerationRequest):
    """Stream OpenUI Lang text as the model writes it, so the screen assembles live."""
    if not os.getenv("THESYS_API_KEY"):
        program = local_program(request.objective)
        return StreamingResponse(iter([program]), media_type="text/plain; charset=utf-8", headers={"X-Dugout-Mode": "local"})
    if not request.prompt:
        raise HTTPException(400, "OpenUI component prompt is required")
    try:
        upstream = urllib.request.urlopen(model_request(request, True), timeout=45)
    except urllib.error.HTTPError as error:
        raise HTTPException(503 if error.code in (429, 502, 503, 504) else 502, f"The model is unavailable right now (HTTP {error.code}). Try again.") from error
    except (urllib.error.URLError, TimeoutError) as error:
        raise HTTPException(502, f"The model did not answer: {error}") from error

    def chunks():
        with upstream:
            for raw in upstream:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    delta = json.loads(data)["choices"][0].get("delta", {}).get("content") or ""
                except (ValueError, KeyError, IndexError):
                    continue
                if delta:
                    yield delta

    return StreamingResponse(chunks(), media_type="text/plain; charset=utf-8", headers={"X-Dugout-Mode": "gateway", "Cache-Control": "no-cache"})


@app.get("/api/health")
def health():
    return {"status": "ok", "players": len(catalogue()[2])}


@app.get("/api/players")
def players(q: str = "", position: str = "", club: str = "", min_minutes: int = Query(0, ge=0), min_age: int = Query(0, ge=0), max_age: int = Query(0, ge=0), limit: int = Query(500, ge=1, le=500)):
    metadata, stats, _, _ = catalogue()
    ages = player_ages()
    result = []
    for row in metadata:
        name = row["Player Name"]
        stat = stats.get(name, {})
        minutes = number(stat.get("Minutes")) or 0
        age = ages.get(name)
        if q.casefold() not in name.casefold() or (position and row["Position"] != position) or (club and club.casefold() not in row["Club"].casefold()) or minutes < min_minutes or (min_age and (age is None or age < min_age)) or (max_age and (age is None or age > max_age)):
            continue
        result.append({"name": name, "club": row["Club"], "position": row["Position"], "age": age, "minutes": int(minutes), "goals": int(number(stat.get("Goals")) or 0), "assists": int(number(stat.get("Assists")) or 0)})
    return result[:limit]


@app.get("/api/players/{name}")
def player(name: str):
    metadata, stats, names, _ = catalogue()
    if name not in names:
        raise HTTPException(404, "Player not found")
    index = names.index(name)
    row = stats.get(name, {})
    return {"name": name, "club": metadata[index]["Club"], "position": metadata[index]["Position"], "age": player_ages().get(name), "stats": {key: number(value) for key, value in row.items() if key not in ("Player Name", "Club", "Nationality", "Position") and number(value) is not None}, "percentiles": profile_percentiles(name, metadata, stats, number)}


@app.get("/api/players/{name}/similar")
def similar(name: str, position: str = "", min_minutes: int = Query(0, ge=0), max_age: int = Query(0, ge=0), limit: int = Query(12, ge=1, le=50)):
    metadata, stats, names, matrices = catalogue()
    if name not in names:
        raise HTTPException(404, "Player not found")
    source = names.index(name)
    ages = player_ages()
    eligible = [i for i, row in enumerate(metadata) if i != source and (not position or row["Position"] == position) and (number(stats.get(names[i], {}).get("Minutes")) or 0) >= min_minutes and (not max_age or ages.get(names[i]) is not None and ages[names[i]] <= max_age)]
    ranks = {}
    for model, matrix in matrices.items():
        ordered = sorted(eligible, key=lambda i: float(matrix[source, i]), reverse=True)
        ranks[model] = {index: rank for rank, index in enumerate(ordered, 1)}
    results = []
    for i in eligible:
        model_scores = {model: round(float(matrix[source, i]), 4) for model, matrix in matrices.items()}
        top_count = sum(ranks[model][i] <= min(20, len(eligible)) for model in MODELS)
        mean_rank = sum(ranks[model][i] for model in MODELS) / len(MODELS)
        results.append({"name": names[i], "club": metadata[i]["Club"], "position": metadata[i]["Position"], "age": ages.get(names[i]), "minutes": int(number(stats.get(names[i], {}).get("Minutes")) or 0), "model_scores": model_scores, "model_ranks": {model: ranks[model][i] for model in MODELS}, "model_agreement": top_count, "mean_rank": round(mean_rank, 1)})
    results.sort(key=lambda row: (-row["model_agreement"], row["mean_rank"], row["name"]))
    return {"query": name, "population": len(eligible), "results": results[:limit], "method": "Candidates are ordered by how many of the three models place them in the top 20, then by average model rank. Scores show cosine similarity in each model's representation."}


@app.get("/api/workspaces")
def list_workspaces():
    with database() as db:
        rows = db.execute("SELECT * FROM workspaces ORDER BY updated_at DESC, id DESC").fetchall()
    return [{**dict(row), "state": json.loads(row["state"])} for row in rows]


@app.post("/api/workspaces", status_code=201)
def create_workspace(workspace: Workspace):
    with database() as db:
        cursor = db.execute("INSERT INTO workspaces (title, kind, state) VALUES (?, ?, ?)", (workspace.title.strip(), workspace.kind, json.dumps(workspace.state)))
        db.commit()
        identifier = cursor.lastrowid
    return {"id": identifier}


@app.put("/api/workspaces/{identifier}")
def update_workspace(identifier: int, workspace: Workspace):
    with database() as db:
        cursor = db.execute("UPDATE workspaces SET title=?, kind=?, state=?, updated_at=CURRENT_TIMESTAMP WHERE id=?", (workspace.title.strip(), workspace.kind, json.dumps(workspace.state), identifier))
        db.commit()
        if not cursor.rowcount:
            raise HTTPException(404, "Workspace not found")
    return {"id": identifier}


@app.delete("/api/workspaces/{identifier}", status_code=204)
def delete_workspace(identifier: int):
    with database() as db:
        token = db.execute("SELECT token FROM shares WHERE workspace_id=?", (identifier,)).fetchone()
        if token:
            db.execute("DELETE FROM share_comments WHERE token=?", (token["token"],))
            db.execute("DELETE FROM shares WHERE token=?", (token["token"],))
        cursor = db.execute("DELETE FROM workspaces WHERE id=?", (identifier,))
        db.commit()
        if not cursor.rowcount:
            raise HTTPException(404, "Workspace not found")


@app.post("/api/workspaces/{identifier}/share")
def share_workspace(identifier: int):
    with database() as db:
        if not db.execute("SELECT 1 FROM workspaces WHERE id=?", (identifier,)).fetchone():
            raise HTTPException(404, "Workspace not found")
        row = db.execute("SELECT token FROM shares WHERE workspace_id=?", (identifier,)).fetchone()
        token = row["token"] if row else secrets.token_urlsafe(24)
        if not row:
            db.execute("INSERT INTO shares(token,workspace_id) VALUES(?,?)", (token, identifier))
            db.commit()
    return {"token": token, "path": f"/?share={token}"}


@app.get("/api/shared/{token}")
def shared_workspace(token: str):
    with database() as db:
        workspace = db.execute("SELECT w.* FROM shares s JOIN workspaces w ON w.id=s.workspace_id WHERE s.token=?", (token,)).fetchone()
        if not workspace:
            raise HTTPException(404, "Shared workspace not found")
        comments = db.execute("SELECT id,author,body,created_at FROM share_comments WHERE token=? ORDER BY id", (token,)).fetchall()
    return {"workspace": {**dict(workspace), "state": json.loads(workspace["state"])}, "comments": [dict(row) for row in comments]}


@app.post("/api/shared/{token}/comments", status_code=201)
def add_share_comment(token: str, comment: ShareComment):
    with database() as db:
        if not db.execute("SELECT 1 FROM shares WHERE token=?", (token,)).fetchone():
            raise HTTPException(404, "Shared workspace not found")
        cursor = db.execute("INSERT INTO share_comments(token,author,body) VALUES(?,?,?)", (token, comment.author.strip(), comment.body.strip()))
        db.commit()
    return {"id": cursor.lastrowid}


@app.get("/")
def home():
    return FileResponse(ROOT / "web" / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/{asset:path}")
def assets(asset: str):
    path = (ROOT / "web" / asset).resolve()
    if not path.is_relative_to((ROOT / "web").resolve()) or not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, headers={"Cache-Control": "no-cache"})
