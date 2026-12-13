from __future__ import annotations

import csv
import json
import os
import sqlite3
import urllib.error
import urllib.request
from functools import lru_cache
from pathlib import Path

import numpy as np
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from analysis import METRICS, PRESETS, rank_players

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
DB = ROOT / "halfspace.db"
MODELS = ("standard", "siamese", "triplet")

app = FastAPI(title="Halfspace")


def number(value: str | None) -> float | None:
    if value is None or not value.strip():
        return None
    try:
        return float(value.strip().replace(",", "").rstrip("%"))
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
    connection.commit()
    return connection


class Workspace(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    kind: str = Field(default="discovery", max_length=40)
    state: dict = Field(default_factory=dict)


class GenerationRequest(BaseModel):
    objective: str = Field(min_length=3, max_length=500)
    prompt: str = Field(default="", max_length=100000)


class RankingRequest(BaseModel):
    position: str = "MID"
    min_minutes: int = Field(default=450, ge=1)
    max_minutes: int = Field(default=0, ge=0)
    weights: dict[str, float] = Field(default_factory=dict)
    limit: int = Field(default=20, ge=1, le=100)


@app.get("/api/ranking/options")
def ranking_options():
    return {"metrics": METRICS, "presets": PRESETS}


@app.post("/api/rankings")
def rankings(request: RankingRequest):
    metadata, stats, _, _ = catalogue()
    try:
        return rank_players(metadata, stats, request.position, request.min_minutes, request.max_minutes, request.weights, request.limit, number)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


def quoted(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def local_program(objective: str) -> str:
    """Keep the workspace usable even before a model key is configured."""
    lower = objective.casefold()
    title = objective.strip().rstrip(".?!")
    if any(word in lower for word in ("compare", "versus", " vs ")):
        panel = f'panel = Comparison({quoted("Player comparison")})'
        subtitle = "Put two player profiles side by side and inspect the numbers."
    elif any(word in lower for word in ("formation", "tactic", "squad", "4-3-3", "4-2-3-1", "3-5-2", "4-4-2")):
        formation = next((f for f in ("4-3-3", "4-2-3-1", "3-5-2", "4-4-2") if f in lower), "4-3-3")
        panel = f'panel = Tactics({quoted("Tactical board")}, {quoted(formation)}, {quoted("Choose a position and assign players from the dataset.")})'
        subtitle = "Explore a formation and test player combinations."
    elif any(word in lower for word in ("explain", "learn", "understand", "what is")):
        panel = f'panel = Explainer({quoted(title)}, {quoted("football concept")}, {quoted("Explore the concept as a sequence of decisions on the pitch.")}, [{quoted("Identify the role")}, {quoted("Watch the movement")}, {quoted("Consider its trade-offs")}])'
        subtitle = "A guided starting point for tactical learning."
    else:
        position = "MID" if "midfield" in lower else "FWD" if any(x in lower for x in ("striker", "forward")) else "DEF" if "defend" in lower else "ALL"
        panel = f'panel = Discovery({quoted("Player discovery")}, {quoted(position)})'
        subtitle = "Search the player pool and investigate model-backed alternatives."
    return panel + "\n" + f'root = Workspace({quoted(title)}, {quoted(subtitle)}, [panel])'


@app.post("/api/generate")
def generate(request: GenerationRequest):
    key = os.getenv("THESYS_API_KEY")
    if not key:
        return {"program": local_program(request.objective), "mode": "local"}
    if not request.prompt:
        raise HTTPException(400, "OpenUI component prompt is required")
    body = json.dumps({
        "model": os.getenv("THESYS_MODEL", "openai/gpt-4.1-mini"),
        "messages": [
            {"role": "system", "content": request.prompt + "\nBuild a useful football screen. Never invent player statistics. Use the supplied interactive components. Return OpenUI Lang only."},
            {"role": "user", "content": request.objective},
        ],
    }).encode()
    upstream = urllib.request.Request("https://api.thesys.dev/v1/chat/completions", data=body, headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(upstream, timeout=35) as response:
            result = json.load(response)
        program = result["choices"][0]["message"]["content"].strip()
        if program.startswith("```"):
            program = "\n".join(program.splitlines()[1:-1]).strip()
        return {"program": program, "mode": "gateway"}
    except (urllib.error.URLError, KeyError, IndexError, ValueError) as error:
        raise HTTPException(502, f"Workspace generation failed: {error}") from error


@app.get("/api/health")
def health():
    return {"status": "ok", "players": len(catalogue()[2])}


@app.get("/api/players")
def players(q: str = "", position: str = "", club: str = "", min_minutes: int = Query(0, ge=0), limit: int = Query(500, ge=1, le=500)):
    metadata, stats, _, _ = catalogue()
    result = []
    for row in metadata:
        name = row["Player Name"]
        stat = stats.get(name, {})
        minutes = number(stat.get("Minutes")) or 0
        if q.casefold() not in name.casefold() or (position and row["Position"] != position) or (club and club.casefold() not in row["Club"].casefold()) or minutes < min_minutes:
            continue
        result.append({"name": name, "club": row["Club"], "position": row["Position"], "minutes": int(minutes), "goals": int(number(stat.get("Goals")) or 0), "assists": int(number(stat.get("Assists")) or 0)})
    return result[:limit]


@app.get("/api/players/{name}")
def player(name: str):
    metadata, stats, names, _ = catalogue()
    if name not in names:
        raise HTTPException(404, "Player not found")
    index = names.index(name)
    row = stats.get(name, {})
    return {"name": name, "club": metadata[index]["Club"], "position": metadata[index]["Position"], "stats": {key: number(value) for key, value in row.items() if key not in ("Player Name", "Club", "Nationality", "Position") and number(value) is not None}}


@app.get("/api/players/{name}/similar")
def similar(name: str, position: str = "", min_minutes: int = Query(0, ge=0), limit: int = Query(12, ge=1, le=50)):
    metadata, stats, names, matrices = catalogue()
    if name not in names:
        raise HTTPException(404, "Player not found")
    source = names.index(name)
    eligible = [i for i, row in enumerate(metadata) if i != source and (not position or row["Position"] == position) and (number(stats.get(names[i], {}).get("Minutes")) or 0) >= min_minutes]
    ranks = {}
    for model, matrix in matrices.items():
        ordered = sorted(eligible, key=lambda i: float(matrix[source, i]), reverse=True)
        ranks[model] = {index: rank for rank, index in enumerate(ordered, 1)}
    results = []
    for i in eligible:
        model_scores = {model: round(float(matrix[source, i]), 4) for model, matrix in matrices.items()}
        top_count = sum(ranks[model][i] <= min(20, len(eligible)) for model in MODELS)
        mean_rank = sum(ranks[model][i] for model in MODELS) / len(MODELS)
        results.append({"name": names[i], "club": metadata[i]["Club"], "position": metadata[i]["Position"], "minutes": int(number(stats.get(names[i], {}).get("Minutes")) or 0), "model_scores": model_scores, "model_ranks": {model: ranks[model][i] for model in MODELS}, "model_agreement": top_count, "mean_rank": round(mean_rank, 1)})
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
        cursor = db.execute("DELETE FROM workspaces WHERE id=?", (identifier,))
        db.commit()
        if not cursor.rowcount:
            raise HTTPException(404, "Workspace not found")


@app.get("/")
def home():
    return FileResponse(ROOT / "web" / "index.html")


@app.get("/{asset:path}")
def assets(asset: str):
    path = (ROOT / "web" / asset).resolve()
    if not path.is_relative_to((ROOT / "web").resolve()) or not path.is_file():
        raise HTTPException(404)
    return FileResponse(path)
