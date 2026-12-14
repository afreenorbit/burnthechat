"""Refresh compact English women's league results from the EWF Database.

Derived CSV remains CC BY-SA 4.0 and retains source attribution in metadata.
"""

from __future__ import annotations

import csv
import io
import json
import urllib.request
from datetime import date
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = "https://raw.githubusercontent.com/probjects/ewf-database/main/data/ewf_matches.csv"
FIELDS = ("season", "tier", "division", "date", "home_team_name", "away_team_name", "home_team_score", "away_team_score")


def fetch_compact() -> tuple[list[dict[str, str]], dict[str, object]]:
    request = urllib.request.Request(SOURCE, headers={"User-Agent": "Halfspace data refresh"})
    with urllib.request.urlopen(request, timeout=30) as response:
        source_rows = list(csv.DictReader(io.StringIO(response.read().decode("utf-8-sig"))))
    latest = {tier: max(row["season"] for row in source_rows if row["tier"] == tier) for tier in ("1", "2")}
    rows = [{key: row[key] for key in FIELDS} for row in source_rows if row["tier"] in latest and row["season"] == latest[row["tier"]]]
    rows.sort(key=lambda row: (row["tier"], row["date"], row["home_team_name"]))
    if not rows:
        raise ValueError("The source has no English women's league matches")
    metadata = {"source": "English Women's Football Database", "source_url": "https://github.com/probjects/ewf-database",
                "license": "CC BY-SA 4.0", "checked_at": date.today().isoformat(),
                "seasons": {tier: {"season": season, "last_match": max(row["date"] for row in rows if row["tier"] == tier)} for tier, season in latest.items()}}
    return rows, metadata


def refresh() -> dict[str, object]:
    rows, metadata = fetch_compact()
    with (ROOT / "data" / "women_english_matches.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    (ROOT / "data" / "women_english_release.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    return {"matches": len(rows), "seasons": metadata["seasons"]}


if __name__ == "__main__":
    print(refresh())
