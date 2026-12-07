# basketball-sim

A dependency-free basketball simulation engine (NBA-style baseline): game forecasts, Monte Carlo sims, play-by-play box scores, season standings/projections, and playoffs.

Pure Python 3.10+ stdlib only (works on Android/OpenCode).

## Quick start

```bash
cd basketball-sim
python3 -m basketball_sim teams
python3 -m basketball_sim match "Metro Hawks" "Harbor Kings" --sims 5000
python3 -m basketball_sim play "Metro Hawks" "Harbor Kings" --seed 42
python3 -m basketball_sim season --sims 1000
python3 -m basketball_sim playoffs --sims 1000 --best-of 7
python3 -m basketball_sim ui   # local web UI (opens browser)
```

## Commands

- `teams` — list team ratings (OffRtg/DefRtg/Pace)
- `match HOME AWAY` — expected score, spread, total, win probabilities, Monte Carlo
- `play HOME AWAY` — possession-based play-by-play + box score
- `season` — standings + Monte Carlo title/playoff projections
- `playoffs` — bracket title probabilities (best-of series)
- `ui` / `serve` — local web UI (`http://127.0.0.1:8000/`)

Use `--json` on most commands for machine-readable output.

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
- Current model is a simple pace + efficiency points model with randomness and OT for ties.
- Play-by-play is a lightweight possession simulator (fun/inspectable), not a full physics engine.
