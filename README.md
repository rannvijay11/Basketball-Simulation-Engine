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
python3 -m basketball_sim teams --ruleset nba
python3 -m basketball_sim match "Metro Hawks" "Harbor Kings" --ruleset nba --sims 5000
python3 -m basketball_sim play "Metro Hawks" "Harbor Kings" --ruleset fiba --seed 42
python3 -m basketball_sim season --ruleset euroleague --sims 1000
python3 -m basketball_sim playoffs --ruleset nba --sims 1000 --best-of 7
python3 -m basketball_sim ui   # local web UI (opens browser)
```

## Commands

- `teams` — list team ratings (OffRtg/DefRtg/Pace)
- `squad TEAM` — show roster and player attributes
- `match HOME AWAY` — expected score, spread, total, win probabilities, Monte Carlo
- `play HOME AWAY` — possession-based play-by-play + box score (`--all-events` for more detail)
- `season` — standings + Monte Carlo title/playoff projections + player leaders
- `playoffs` — bracket title probabilities (best-of series)
- `ui` / `serve` — local web UI (`http://127.0.0.1:8000/`)

Use `--json` on most commands for machine-readable output.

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

## Web UI

```bash
python3 -m basketball_sim ui
# or
./run_ui.sh 8000
```

The UI supports ruleset selection, CSV inputs, state loading, match/play/season/playoffs simulation, and saving season state.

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

- This is a statistical toy/model, not a betting product.
- The model is pace + efficiency based with randomness and OT for ties.
- Play-by-play is a lightweight possession simulator (fun/inspectable), not a full physics engine.
- Season progression updates player form/fitness/minutes in saved state.
