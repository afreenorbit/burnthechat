"""Refresh the compact Championship scouting sample from a licensed public release."""

from __future__ import annotations

import csv
import io
import json
import urllib.request
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
HEADERS = {"User-Agent": "Halfspace research demo", "Accept": "application/vnd.github+json"}
RELEASE = "https://api.github.com/repos/fm-devlab/11footy-dataset/releases/latest"


def read_csv(archive: zipfile.ZipFile, name: str) -> list[dict[str, str]]:
    with archive.open(name) as stream:
        return list(csv.DictReader(io.TextIOWrapper(stream, encoding="utf-8-sig")))


def download(url: str) -> zipfile.ZipFile:
    request = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(request, timeout=45) as response:
        return zipfile.ZipFile(io.BytesIO(response.read()))


def fetch_compact() -> tuple[list[dict[str, str]], list[dict[str, str]], dict[str, str]]:
    with urllib.request.urlopen(urllib.request.Request(RELEASE, headers=HEADERS), timeout=20) as response:
        release = json.load(response)
    assets = {asset["name"]: asset["browser_download_url"] for asset in release["assets"]}
    with download(assets["players.csv.zip"]) as archive:
        people = {row["player_id"]: row for row in read_csv(archive, "players.csv")}
    with download(assets["england.championship.csv.zip"]) as archive:
        built_at = read_csv(archive, "format_version.csv")[0]["built_at"]
        seasons = read_csv(archive, "seasons.csv")
        season = next((row for row in seasons if row["status"] == "in_progress"), max(seasons, key=lambda row: row["name"]))
        teams = {row["team_id"]: row["name"] for row in read_csv(archive, "teams.csv")}
        totals = read_csv(archive, "player_season_totals.csv")
        matches = read_csv(archive, "matches.csv")

    role = {"goalkeeper": "GKP", "defender": "DEF", "midfielder": "MID", "forward": "FWD"}
    players = []
    for row in totals:
        if row["season_id"] != season["season_id"] or int(row["minutes"] or 0) < 90:
            continue
        person = people.get(row["player_id"])
        if not person or person["usual_position_group"] not in role:
            continue
        players.append({
            "player_id": row["player_id"], "name": person["name"], "club": teams.get(row["team_id"], "Unknown"),
            "position": role[person["usual_position_group"]], "birth_date": person["birth_date"],
            "minutes": row["minutes"], "goals": row["goals"], "assists": row["assists"],
            "shots": row["shots"], "key_passes": row["key_passes"],
        })
    players.sort(key=lambda row: (row["name"], row["club"]))
    recent = []
    for row in matches:
        if row["season_id"] != season["season_id"] or row["status"] != "played":
            continue
        recent.append({"date": row["local_date"], "home": teams.get(row["home_team_id"], "Unknown"),
                       "away": teams.get(row["away_team_id"], "Unknown"), "home_goals": row["home_goals"],
                       "away_goals": row["away_goals"]})
    recent.sort(key=lambda row: row["date"], reverse=True)
    metadata = {"season": season["name"], "built_at": built_at, "release": release["tag_name"], "source": "11footy", "license": "CC BY-NC 4.0"}
    return players, recent[:48], metadata


def refresh() -> dict[str, object]:
    players, recent, metadata = fetch_compact()
    output = ROOT / "data" / "championship_current.csv"
    with output.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(players[0]))
        writer.writeheader()
        writer.writerows(players)
    with (ROOT / "data" / "championship_matches.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(recent[0]))
        writer.writeheader()
        writer.writerows(recent)
    (ROOT / "data" / "championship_release.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    return {"season": metadata["season"], "players": len(players), "matches": len(recent), "built_at": metadata["built_at"]}


if __name__ == "__main__":
    print(refresh())
