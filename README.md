# Dugout

A recruitment analyst for football clubs that answers with screens, not text. Ask "Saka is out for six weeks, who could cover?" and get a ranked lookalike shortlist you can star, compare and open. Ask "Salah or Palmer?" and get a head-to-head with a verdict. Ask "Where is Man United's 4-3-3 weakest?" and get the club's scored XI on a pitch with one-click replacements.

## How it works

1. The server reads the question, detects named players, clubs, positions and age limits, and builds a short data brief from the 2024/25 Premier League snapshot and three similarity models (`question_brief` in `app.py`).
2. The model (via the Thesys gateway) streams OpenUI Lang that composes answer components: `Answer`, `Insight`, `Candidates`, `HeadToHead`, `Profile`, `Tactics`, `Ranking`, `Explainer` (`ui/src/main.tsx`). The screen assembles while it streams.
   Each answer also gets a live board built from OpenUI's own component library, `@openuidev/react-ui` (`Card`, `Tabs`, `Table`, `BarChart`, `RadarChart`, `PieChart`, `Select`, …), themed to match Dugout. The board's `Query()` calls run against Dugout's API through the Renderer's `toolProvider` (`ui/src/openuiKit.tsx`: `rank_players`, `player_profile`, `compare_players`, `similar_players`, `club_squad`). `Select` filters bind to `$variables`, so changing one re-runs the query without calling the model again.
3. Components fetch their own numbers from the API, so the model arranges real data instead of writing statistics. Every card has actions (shortlist, compare, profile, follow-up questions) that ask the next question with a click.

## Run locally

```powershell
python -m pip install -r requirements.txt
python -m uvicorn app:app --reload
```

Open http://127.0.0.1:8000. The app uses a local 2024/25 Premier League player dataset and three trained similarity representations. Saved workspaces and watchlists are stored in `halfspace.db` on your machine.

## Demo video

[![Watch the earlier 52-second demo](demo/poster.png)](demo/halfspace-demo.mp4)

This video shows the earlier workspace interface and needs re-recording for the Ask flow. The extra research tools (player search, custom rankings, Championship U23, women's game, form updates, development tracking, tactics lessons) are under **More tools** in the sidebar.

## OpenUI answers

The **Ask** screen streams model-generated OpenUI Lang from `/api/generate/stream`. Set `THESYS_API_KEY` on the server or in a local `.env` file. Without a key it falls back to a rule-based screen and says so. You can optionally set `THESYS_MODEL`; the default is `google/gemini-3.5-flash-free`.

To rebuild the browser bundle after changing the OpenUI components:

```powershell
cd ui
npm install
npm run typecheck
npm run build
```

Run the API checks with `python -m pip install -r requirements-dev.txt` and `python -m pytest -q`. GitHub Actions runs these checks and rebuilds the OpenUI bundle on pushes to `main`.

## Current scope

- Search and filter players by name, club, position, and minutes.
- Find similar players with model consensus and individual similarity scores.
- Compare two players across their recorded statistics.
- Save discovery workspaces and watchlists; reopen or delete them later.
- Build position-specific rankings with adjustable metric weights, per-90 evidence, and low-minute filters; save the brief to your library.
- Keep player-specific scouting notes and open a printable report with per-90 evidence and model consensus.
- Try formations in the generated tactical board, assign players by position, and inspect ranked candidates for each slot.
- Compare within-position per-90 percentiles on an interactive radar chart.
- Filter the 2024/25 Premier League player pool by age where a confident age match exists, explore a separate 2024 NWSL player view, and inspect recorded 2024/25 Women's Super League and Women's Championship results.
- Keep a central watchlist across workspaces and return to player profiles, notes, and reports.
- Work through a dedicated Learn screen for the false nine, inverted fullback, and expected goals; move the pitch example, answer a short question, and return to saved completion progress.
- Build a recruitment workspace that combines an adjustable shortlist, candidate comparison, and squad placement.
- Assess filled squad positions against same-role league peers and swap in suggested alternatives from the tactical board.
- Log or import personal match totals and track your own development over time, with clearly labeled reference rates.
- Export or import saved workspaces as JSON files to hand a research screen to another analyst.
- Import dated player-stat CSV snapshots, inspect watchlist changes against the prior snapshot from the same season, mark performance signals reviewed, and export a printable update report.
- Explore 2026/27 Championship U23 talent and results from an attributed, non-commercial public release. Click **Check latest public release** to fetch current source data on demand.
- Open a weekly intelligence brief with results from the latest source week, season-to-date U23 leaders, and watchlist signals where snapshots exist. Check the latest public release from the Updates screen.
- Share a saved workspace by link and collect analyst comments that refresh automatically while the scouting room is open.

The Premier League scouting data is a fixed 2024/25 snapshot. Rankings describe statistical similarity within that dataset, not future performance or transfer value.
The NWSL view uses different season summaries and does not use the Premier League similarity models. See [public data notes](data/PUBLIC_DATA.md) for coverage and attribution.
Watchlist changes require two cumulative snapshots with `Player Name,Minutes,Goals,Assists` columns; the guided demo loads labeled example checkpoints. The Championship view checks the latest 11footy release on demand and shows its date. It is not a live score feed. To update the compact checked-in snapshot manually, run `python scripts/refresh_open_data.py` and review the resulting data files before committing. The read-only `weekly-brief` GitHub Action checks the public release every Monday and uploads an HTML and JSON brief under Actions artifacts for 30 days; it can also be run manually. It does not send email or commit data. Shared scouting links allow comments; they do not provide simultaneous editing or private user accounts.
