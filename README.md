# basketball-sim

A dependency-free basketball simulation engine with selectable rulesets (**NBA**, **FIBA**, **EuroLeague**): game forecasts, Monte Carlo sims, play-by-play box scores, season standings/projections, playoffs, and persistent season progression.

Pure Python 3.10+ stdlib only (works on Android/OpenCode).

## Rulesets

Use `--ruleset` with `nba` (default), `fiba`, or `euroleague`.

Differences modeled (lightweight but gameplay-relevant):
- **NBA**: 4x12 min, 6 fouls, higher pace/scoring environment
- **FIBA**: 4x10 min, 5 fouls, lower pace/scoring environment
- **EuroLeague**: 4x10 min, 5 fouls, slightly lower pace, stronger home-court effect

## Quick start

```bash
cd basketball-sim
python3 -m basketball_sim packs
python3 -m basketball_sim teams --ruleset nba
python3 -m basketball_sim match "Metro Hawks" "Harbor Kings" --ruleset nba --sims 5000
python3 -m basketball_sim play "Metro Hawks" "Harbor Kings" --ruleset fiba --seed 42
python3 -m basketball_sim season --ruleset euroleague --sims 1000
python3 -m basketball_sim playoffs --ruleset nba --sims 1000 --best-of 7
python3 -m basketball_sim career --seasons 3 --seed 42 --state career.json
python3 -m basketball_sim ui   # local web UI (opens browser)
```

## Commands

- `packs` — list bundled real-data packs
- `teams` — list team ratings (OffRtg/DefRtg/Pace)
- `squad TEAM` — show roster and player attributes
- `match HOME AWAY` — expected score, spread, total, win probabilities, Monte Carlo
- `play HOME AWAY` — possession-based play-by-play + box score (`--all-events` for more detail)
- `season` — standings + Monte Carlo title/playoff projections + player leaders
- `playoffs` — bracket title probabilities (best-of series)
- `career` — multi-season NBA career with playoffs, draft, free agency and development
- `ui` / `serve` — local web UI (`http://127.0.0.1:8000/`)

Use `--json` on most commands for machine-readable output.

## Real 2026-27 NBA data

The repository bundles a generated **2026-27 NBA** pack:

```bash
python3 -m basketball_sim packs
python3 -m basketball_sim career --seasons 1 --state nba_career.json
```

- 30 teams, six divisions, conferences East/West.
- 529 real players with 2026-27 ESPN season averages, ages, jersey numbers,
  colleges and countries where available.
- 82 games per team (1,230 fixtures) generated deterministically.
- Ratings, positions and salaries are derived from public season averages;
  they are simulation inputs, not official figures.

Regenerate the pack with `python3 tools/build_nba_data.py` (ESPN public JSON,
cached under `tools/cache/`). The bundled `data/` files are read-only: career
changes live in memory or in a separate `--state` JSON file.

## Multi-season career

`career` plays full seasons with the real pack, then runs the playoffs,
awards, draft lottery and two rounds, free agency, player development,
retirements and a fresh schedule. State is a normal JSON file so you can stop
and resume; the engine RNG stream is preserved.

```bash
python3 -m basketball_sim career --seasons 3 --seed 42 --state career.json
python3 -m basketball_sim career --seasons 1 --state career.json --json
```

## Common options

- `--ruleset nba|fiba|euroleague`
- `--teams-csv PATH` / `--players-csv PATH`
- `--state PATH` load progressed player/team state
- `--seed N` reproducible runs

## Season progression (persistent)

Simulate a season with play-by-play progression and save state:

```bash
python3 -m basketball_sim season --ruleset nba --sims 500 --save-state season_state.json
```

Then reuse it:

```bash
python3 -m basketball_sim play "Metro Hawks" "Harbor Kings" --state season_state.json
python3 -m basketball_sim squad "Metro Hawks" --state season_state.json
```

`--fast` uses scoreline-only simulation (faster Monte Carlo-style season results, no player progression).

## Courtside 27 — manager career (`Game/`)

`Game/` is a separate, FM-style manager career built on the same engine. It
loads the real 2026-27 NBA pack and adds a manager profile, finances, free
agency, a trade desk, the draft, job offers, an inbox and a browser UI.

```bash
python3 -m Game teams --conference West
python3 -m Game new --manager "Alex Morgan" --team Lakers --seed 2027
python3 -m Game show
python3 -m Game sim --matchdays 5
python3 -m Game sim --season --playoffs
python3 -m Game serve --port 8127 --open
```

The UI runs on `http://127.0.0.1:8127/` with Dashboard, Roster, Free Agency,
Trades, Schedule, League, Playoffs and Inbox pages. Team and league logos are
bundled locally; runtime needs no network access. See
[`Game/README.md`](Game/README.md) for the API, save format and asset
licensing notes.

## Web UI

The engine's own UI:

```bash
python3 -m basketball_sim ui
# or
python3 -m basketball_sim serve --port 8000
```

It supports ruleset selection, CSV inputs, state loading,
match/play/season/playoffs simulation, and saving season state.

The manager-career UI is separate and runs on port 8127:

```bash
python3 -m Game serve --port 8127 --open
# or
./run_ui.sh
```

## CSV inputs

### `teams.csv`
Required: `name`  
Optional: `offense` (OffRtg), `defense` (DefRtg), `pace`

```csv
name,offense,defense,pace
Metro Hawks,118.5,110.5,101.0
Harbor Kings,116.0,111.5,99.0
```

### `players.csv` (optional)
Required: `team,name`  
Optional: `position` (`PG/SG/SF/PF/C`), `offense,defense,shooting,rebounding,playmaking,stamina,form,fitness,injured,minutes`

## Notes

- The real-data pack for 2026-27 was generated from ESPN's public JSON. Player
  ratings, positions, salaries and contracts are deterministic simulation
  inputs derived from season averages, not official figures.
- Team and league logos in `Game/assets/logos` are trademarks of the NBA and
  its teams, bundled for non-commercial identification only. See
  [`Game/README.md`](Game/README.md) for attribution and licensing caveats.
- This is a statistical toy/model, not a betting product.
- The model is pace + efficiency based with randomness and OT for ties.
- Play-by-play is a lightweight possession simulator (fun/inspectable), not a full physics engine.
- Season progression updates player form/fitness/minutes in saved state.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

The suite covers the engine basics, rulesets and state round-trips, the real
2026-27 pack, the balanced 82-game schedule, multi-season save/load
determinism, playoffs and offseason, plus the `Game` manager career and logo
manifests.
