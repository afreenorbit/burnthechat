"""Evidence-first player rankings for the local season snapshot."""

from __future__ import annotations

from collections import defaultdict


METRICS = {
    "Goals": "Goals",
    "Assists": "Assists",
    "Progressive Carries": "Progressive carries",
    "Successful Passes": "Completed passes",
    "Tackles": "Tackles",
    "Interceptions": "Interceptions",
    "Clearances": "Clearances",
    "Saves": "Saves",
}

PRESETS = {
    "GKP": {"Saves": 3, "Successful Passes": 1},
    "DEF": {"Tackles": 2, "Interceptions": 2, "Clearances": 1, "Progressive Carries": 1},
    "MID": {"Progressive Carries": 2, "Successful Passes": 2, "Assists": 1, "Tackles": 1},
    "FWD": {"Goals": 3, "Assists": 1, "Progressive Carries": 1},
}


def rank_players(metadata, stats, position, minimum_minutes, maximum_minutes, weights, limit, number):
    if position not in PRESETS:
        raise ValueError("Choose GKP, DEF, MID or FWD")
    if not weights:
        weights = PRESETS[position]
    if not any(value > 0 for value in weights.values()):
        raise ValueError("At least one metric must have a positive weight")
    if any(key not in METRICS or value < 0 or value > 5 for key, value in weights.items()):
        raise ValueError("Weights must use supported metrics between 0 and 5")

    pool = []
    for row in metadata:
        if row["Position"] != position:
            continue
        stat = stats.get(row["Player Name"], {})
        minutes = number(stat.get("Minutes")) or 0
        if minutes < minimum_minutes or (maximum_minutes and minutes > maximum_minutes):
            continue
        pool.append((row, stat, minutes))

    values = defaultdict(list)
    rows = []
    for meta, stat, minutes in pool:
        rates = {}
        for metric in weights:
            raw = number(stat.get(metric))
            if raw is not None:
                rates[metric] = raw * 90 / minutes
                values[metric].append(rates[metric])
        rows.append({"name": meta["Player Name"], "club": meta["Club"], "position": position, "minutes": int(minutes), "rates": rates})

    for row in rows:
        percentiles = {}
        for metric, rate in row["rates"].items():
            population = values[metric]
            percentiles[metric] = round(100 * sum(value <= rate for value in population) / len(population)) if population else 0
        active = {metric: weight for metric, weight in weights.items() if weight and metric in percentiles}
        row["score"] = round(sum(percentiles[metric] * weight for metric, weight in active.items()) / sum(active.values()), 1) if active else 0
        row["percentiles"] = percentiles
        row["rates"] = {metric: round(value, 2) for metric, value in row["rates"].items()}
        row["evidence"] = sorted(({"metric": METRICS[metric], "per90": row["rates"][metric], "percentile": percentiles[metric]} for metric in active), key=lambda item: item["percentile"], reverse=True)[:3]
    rows.sort(key=lambda row: (-row["score"], -row["minutes"], row["name"]))
    return {"population": len(rows), "weights": weights, "results": rows[:limit], "method": "Weighted average of within-position percentiles. Counting statistics are divided by minutes and shown per 90. This describes recorded performance, not future ability."}


def profile_percentiles(name, metadata, stats, number):
    profile = next((row for row in metadata if row["Player Name"] == name), None)
    if profile is None:
        return {}
    peers = [row for row in metadata if row["Position"] == profile["Position"] and (number(stats.get(row["Player Name"], {}).get("Minutes")) or 0) >= 450]
    output = {}
    for metric in METRICS:
        values = []
        target = None
        for peer in peers:
            player_name = peer["Player Name"]
            row = stats.get(player_name, {})
            minutes = number(row.get("Minutes")) or 0
            raw = number(row.get(metric))
            if minutes and raw is not None:
                rate = raw * 90 / minutes
                values.append(rate)
                if player_name == name:
                    target = rate
        if target is not None and values:
            output[metric] = {"percentile": round(100 * sum(value <= target for value in values) / len(values)), "per90": round(target, 2), "population": len(values)}
    return output
