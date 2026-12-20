# Dugout

**Ask a football question. Get a screen you can use.**

Dugout is an AI recruitment analyst for football clubs. It doesn't reply with paragraphs: every question gets a working interface, assembled live with OpenUI from real 2024/25 Premier League data. You can shortlist, compare, filter and swap players on it, edit the screen by talking to it, and plan a whole transfer window.

![Dugout home screen](docs/screenshots/01-home.png)

## The impact

Recruitment questions like "who could cover for our injured winger?" or "where is this squad weakest?" usually mean an afternoon in spreadsheets. In Dugout they take one question and about five seconds.

| Before | With Dugout |
|---|---|
| Export stats, filter by position, sort, cross-check ages | One sentence: *"Best defenders aged 21 or under"* |
| A static chart that is out of date as soon as you change your mind | Live filters on the screen re-query the data instantly, **without asking the model again** |
| A chatbot answer you have to trust | Every number comes from the dataset; the model only arranges it. Lookalikes show how many of three similarity models agree |
| Copy names into another tool to act on them | Shortlist, compare, open a profile or swap a player straight from the answer |
| Ask again from scratch to tweak a report | Say *"only under 23s"* and the model rewrites just the lines that change; the rest of the screen stays put |
| A broken AI answer is a dead end | OpenUI reports exactly what failed and the model fixes those statements on its own |

What one question produces, measured on the live app:

- **About 5 seconds** from question to finished screen; the first components appear while the model is still writing.
- **12 to 15 components** per answer, mixing Dugout's football blocks with OpenUI's own charts, tables, tabs and filters.
- **At least one live data board**: `Query()` calls bound to `$variable` filters that keep working after the model has finished.
- **About 3 seconds per edit**: in our runs an edit patched 3 statements of a 20 to 40 line screen instead of regenerating it.

## Where OpenUI is used

### 1. The model answers in OpenUI Lang, and the screen builds as it streams

Dugout sends the question, a grounded data brief and an OpenUI component prompt to the model. The model streams **OpenUI Lang** back, and the OpenUI `Renderer` turns each line into a component while it arrives. The panel on the right shows the program being written in real time.

![A screen assembling while the model streams OpenUI Lang](docs/screenshots/02-streaming.png)

### 2. A football component library built with `defineComponent`

`Answer`, `Insight`, `Candidates`, `HeadToHead`, `Profile`, `Tactics`, `Ranking` and `Explainer` are Dugout components defined with OpenUI's `defineComponent` and `createLibrary` (`ui/src/main.tsx`). The model chooses and fills them; they fetch their own numbers and carry actions that use OpenUI's `useTriggerAction` to ask the next question. Hovering any block highlights the line of OpenUI Lang that produced it.

![Head-to-head with the matching OpenUI Lang line highlighted](docs/screenshots/03-head-to-head.png)

| `<Candidates>`: a shortlist you can act on | `<Tactics>`: a club's XI scored against league peers |
|---|---|
| ![Candidate cards with shortlist, compare and profile actions](docs/screenshots/08-candidates.png) | ![Manchester United 4-3-3 with weak slots highlighted](docs/screenshots/09-squad-board.png) |

### 3. OpenUI's component kit (`@openuidev/react-ui`) on live data

Each answer also gets a board built from OpenUI's own library (`Card`, `Tabs`, `Table`, `BarChart`, `HorizontalBarChart`, `RadarChart`, `PieChart`, `Select`, …), themed to match Dugout with OpenUI's `ThemeProvider`. The model writes `Query()` calls instead of numbers. The Renderer's `toolProvider` runs them against Dugout's API (`ui/src/openuiKit.tsx`: `rank_players`, `player_profile`, `compare_players`, `similar_players`, `club_squad`, `club_needs`, `shortlist`, plus the `shortlist_add`/`shortlist_remove` mutations).

Filters are `Select` components bound to `$variables`. Change one and the query re-runs: here, switching *Rank by* from overall score to progressive carries re-ranks the pool with no new model call.

| Before: ranked by overall score | After: one click, re-queried live |
|---|---|
| ![Live board ranked by overall score](docs/screenshots/06-live-board-before.png) | ![Live board re-ranked by progressive carries](docs/screenshots/07-live-board-after.png) |

| `RadarChart` from `compare_players` | `PieChart` from `club_squad` |
|---|---|
| ![React-ui radar comparing Salah and Palmer](docs/screenshots/04-react-ui-compare.png) | ![React-ui donut of Manchester United minutes by position](docs/screenshots/10-react-ui-squad.png) |

### 4. The source panel: OpenUI, visible

Every answer shows its program, which components it used (Dugout blocks vs `@openuidev/react-ui`) and its reactive parts (`Query()` calls and `$bindings`).

<p align="center"><img src="docs/screenshots/05-source-panel.png" alt="OpenUI Lang source panel listing components, queries and bindings" width="380"></p>

### 5. Edit the screen by talking to it (`editMode` + `mergeStatements`)

After an answer, the composer switches to **Edit this screen**. Dugout sends the current program and the request to the model with OpenUI's edit-mode prompt (`library.prompt({ editMode: true })`). The model returns only the statements that change, and OpenUI's `mergeStatements` merges them into the live program. Unchanged components keep their state, deleted ones are dropped, and the source panel highlights the patched lines.

Here *"Remove the insight box and switch the formation to 4-2-3-1"* patched 3 statements: the Answer root, the pitch and the `club_needs` query.

![An edit patching three statements in place](docs/screenshots/12-edit-in-place.png)

### 6. Self-repairing answers (`onError`)

The Renderer's `onError` returns structured errors: source, statement, message and hint. If a generated screen has a parser or runtime error, Dugout sends those errors back to the model in repair mode. The model returns corrected statements only, which are merged in the same way. It tries at most twice, and the topbar shows what it fixed.

| OpenUI flags 2 problems | Patched and rendered |
|---|---|
| ![Repair banner listing an unknown component and a missing field](docs/screenshots/13-self-repair.png) | ![Repaired screen with the self-repaired badge](docs/screenshots/14-self-repaired.png) |

### 7. The write side: `Mutation()` buttons and the window planner

The model can also write `Mutation("shortlist_add", {player: $pick})`. Every candidate table gets a **★ Add** column: `Action([@Set($pick, r.name), @Run(addPick), @Run(saved)])`. One tap saves the player to the real shortlist, then re-runs the `shortlist` query, so the sidebar count and any plan on screen update immediately.

*"Plan Man United's summer window"* builds a planner from three queries and one mutation: weakest slots (`club_needs`), a scouting pool filtered by `$need`/`$age`, and your plan as a donut and table. Transfer fees are not in the dataset, so Dugout never invents prices.

<p align="center"><img src="docs/screenshots/11-window-plan.png" alt="Window planner: shortlist plan donut and table built from Query and Mutation" width="560"></p>

### OpenUI features used

| OpenUI feature | Where in Dugout |
|---|---|
| OpenUI Lang streaming + `Renderer` | `/api/generate/stream` → `App` in `ui/src/main.tsx` |
| `defineComponent` / `createLibrary` / `library.prompt()` | Dugout's 8 answer components and the generated system prompt |
| `@openuidev/react-ui` components | Boards in every answer (`ui/src/openuiKit.tsx`) |
| `Query()` + `toolProvider` | 7 data tools backed by Dugout's API |
| `Mutation()` + `@Set` / `@Run` / `Action` | ★ Add buttons that write to the shortlist and refresh it |
| `library.prompt({ editMode })` + `mergeStatements` | Edit-in-place follow-ups that patch the live screen |
| `onError` (`OpenUIError`) | Self-repair: structured errors sent back to the model |
| `$variables` + `Select` bindings | Live filters that re-query without the model |
| `useTriggerAction`, `useIsStreaming`, `onParseResult` | Follow-up buttons, streaming placeholders, the source panel |
| `ThemeProvider` | Dugout's dark theme and chart palette applied to react-ui |

## How an answer is grounded

1. The server reads the question and detects players, clubs, positions and age limits, then builds a data brief from the 2024/25 snapshot and three similarity models (`question_brief` in `app.py`).
2. The model writes OpenUI Lang using only names and facts from that brief.
3. Components and `Query()` calls fetch the actual numbers from the API, so what you see is data, not model output.

## Run locally

```powershell
python -m pip install -r requirements.txt
python -m uvicorn app:app --reload
```

Open http://127.0.0.1:8000. Set `THESYS_API_KEY` on the server or in a local `.env` file to generate answers through the Thesys gateway; `THESYS_MODEL` is optional (default `google/gemini-3.5-flash-free`). Without a key, Ask shows a rule-based screen and says so.

To rebuild the browser bundle after changing the OpenUI components:

```powershell
cd ui
npm install
npm run typecheck
npm run build
```

Run the API checks with `python -m pip install -r requirements-dev.txt` and `python -m pytest -q`. GitHub Actions runs these checks and rebuilds the OpenUI bundle on pushes to `main`.

To regenerate the screenshots above (the app must be running with a model key):

```powershell
python demo/screenshots.py
```

## More tools

Beyond Ask, the **More tools** section of the sidebar keeps Dugout's research tools.

<details>
<summary>Full feature list</summary>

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

</details>

The Premier League scouting data is a fixed 2024/25 snapshot. Rankings describe statistical similarity within that dataset, not future performance or transfer value.
The NWSL view uses different season summaries and does not use the Premier League similarity models. See [public data notes](data/PUBLIC_DATA.md) for coverage and attribution.
Watchlist changes require two cumulative snapshots with `Player Name,Minutes,Goals,Assists` columns; the guided demo loads labeled example checkpoints. The Championship view checks the latest 11footy release on demand and shows its date. It is not a live score feed. To update the compact checked-in snapshot manually, run `python scripts/refresh_open_data.py` and review the resulting data files before committing. The read-only `weekly-brief` GitHub Action checks the public release every Monday and uploads an HTML and JSON brief under Actions artifacts for 30 days; it can also be run manually. It does not send email or commit data. Shared scouting links allow comments; they do not provide simultaneous editing or private user accounts.
