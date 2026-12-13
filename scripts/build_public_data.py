"""Convert public ISAR season tables into compact app-ready CSVs.

Input .rda files are available from https://github.com/rtelmore/ISAR/tree/main/data.
Run after downloading epl_player_stats_2025.rda and nwsl_player_stats_2024.rda
into data/. Requires `pip install rdata`.
"""

import csv
import math
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

import rdata

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def key(value):
    plain = unicodedata.normalize("NFKD", str(value)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", plain)


def integer(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


epl = rdata.read_rda(DATA / "epl_player_stats_2025.rda")["epl_player_stats_2025"]
with (DATA / "player_metadata.csv").open(encoding="utf-8", newline="") as file:
    metadata = list(csv.DictReader(file))

age_map = defaultdict(set)
for row in epl.itertuples():
    age = integer(row.age)
    if age is not None:
        age_map[key(row.player)].add(age)

with (DATA / "player_ages.csv").open("w", encoding="utf-8", newline="") as file:
    writer = csv.writer(file)
    writer.writerow(["Player Name", "Age"])
    for player in metadata:
        ages = age_map.get(key(player["Player Name"]), set())
        if len(ages) == 1:
            writer.writerow([player["Player Name"], next(iter(ages))])

nwsl = rdata.read_rda(DATA / "nwsl_player_stats_2024.rda")["nwsl_player_stats_2024"]
with (DATA / "nwsl_players.csv").open("w", encoding="utf-8", newline="") as file:
    writer = csv.writer(file)
    writer.writerow(["Player", "Club", "Position", "Age", "Minutes", "GoalsPer90", "AssistsPer90", "XGPer90", "XAPer90"])
    for row in nwsl.itertuples():
        position = str(row.pos)
        role = "GKP" if "GK" in position else "DEF" if "DF" in position else "FWD" if "FW" in position else "MID"
        values = [row.player, row.squad, role, integer(row.age), integer(row.min), row.Gp90, row.Ap90, row.xGp90, row.xAp90]
        writer.writerow(["" if value is None or isinstance(value, float) and not math.isfinite(value) else value for value in values])

print("Wrote player_ages.csv and nwsl_players.csv")
