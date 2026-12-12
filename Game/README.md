# Courtside 27 — NBA manager career

`Game/` is a manager-career game built on top of the `basketball_sim` engine.
It loads the bundled real **2026-27 NBA** pack, adds a manager profile,
finances, free agency, trades, the draft, job offers, an inbox and a browser
UI, and simulates an 82-game season with a play-in, 16-team playoffs and a full
offseason.

The bundled `data/` packs are read-only. Everything a career changes (rosters,
ratings, results, contracts, draft picks, payroll) lives in memory or in a
separate JSON save under `Game/saves/`.

> Unofficial fan project. Not affiliated with the NBA, its teams, ESPN or any
> league. Team names and logos are trademarks of their owners.

---

## Quick start

Requirements: Python 3.10+. No third-party packages are needed at runtime.

```bash
# Explore the 30 playable teams
python3 -m Game teams --conference West
python3 -m Game teams --search Lakers

# Start a career (saved to Game/saves/career.json by default)
python3 -m Game new --manager "Alex Morgan" --team Lakers --seed 2027

# Dashboard
python3 -m Game show

# Advance the career
python3 -m Game sim --matchdays 5
python3 -m Game sim --season --playoffs
python3 -m Game sim --offseason

# Browser UI
python3 -m Game serve --port 8127 --open
# then open http://127.0.0.1:8127
```

`new`, `sim`, `sign`, `release` and `trade` write the save automatically. Use
`--save path.json` to keep multiple careers.

### World size

- 30 real NBA teams in two conferences and six divisions.
- 529 real players with 2026-27 ESPN season averages, ages, jersey numbers,
  colleges and countries where available.
- 82 games per team, 1,230 total fixtures across 87 matchdays.
- Real team and league logos bundled locally under `Game/assets/logos`.

### What the manager career adds

- **Dashboard** — record, conference seed, payroll and cap space, roster
  average, next fixtures, recent results, team leaders, inbox, job offers and
  the latest transactions.
- **Roster** — every player with position, age, overall, potential, per-game
  stats, salary, contract years, form, fitness and injury state; release players
  from here.
- **Free agency** — search the veteran market by name and position, then sign.
  A signing moves the player into the rotation, changes roster strength and
  payroll, and is logged in the inbox.
- **Trade desk** — pick a partner, select players on each side and propose a
  deal. Trades must satisfy the 125% salary rule and the partner's value check.
- **Schedule** — the full 82-game slate with scores once played.
- **League** — East/West standings, playoff bracket, draft results and season
  history.
- **Playoffs** — the play-in, conference brackets and the NBA Finals, with a
  Finals MVP.
- **Offseason** — awards, draft lottery and two rounds, free agency,
  development, retirements, roster trimming and a fresh schedule.
- **Determinism** — the seed and the engine's RNG state are stored in the save,
  so the same seed and the same actions reproduce the same career.

---

## Browser UI

`python3 -m Game serve` starts a dependency-free single-page app on
`127.0.0.1:8127` (configurable with `--host`/`--port`).

Pages: Dashboard, Roster, Free Agency, Trades, Schedule, League, Playoffs,
Inbox. The first launch opens a "new career" modal with team search. The
**Continue** button plays the next matchday, runs the playoffs when the regular
season is done, or runs the offseason. The dashboard also exposes explicit
game/matchday/season/playoffs/offseason/auto buttons.

JSON endpoints:

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/state` | Full dashboard state |
| GET | `/api/roster` | Current roster and payroll |
| GET | `/api/free-agents` | Free-agent search (`q`, `position`) |
| GET | `/api/partners` | Trade partners |
| GET | `/api/assets` | A team's trade assets (`team`) |
| GET | `/api/schedule` | Full schedule (`limit`) |
| GET | `/api/results` | Recent results (`limit`) |
| GET | `/api/league` | Conference standings, playoffs, draft |
| GET | `/api/inbox` | Inbox messages |
| GET | `/api/teams` | Team search (`query`) |
| POST | `/api/new` | `{manager, team, seed}` |
| POST | `/api/advance` | `{mode}` (`game`, `matchday`, `season`, `playoffs`, `offseason`, `auto`) |
| POST | `/api/sign` | `{player, salary}` |
| POST | `/api/release` | `{player}` |
| POST | `/api/trade` | `{partner, outgoing, incoming}` |
| POST | `/api/tactics` | `{offense, defense}` |
| POST | `/api/job` | `{team}` |
| POST | `/api/save` | Autosave the current career |

Static logos are served from `/assets/logos/...` with browser caching. The
server loads the default save (`Game/saves/career.json`) on start when it
exists.

---

## Save format

A save is a single JSON document:

```json
{
  "type": "nba27_manager_career",
  "version": 1,
  "manager": {"name": "...", "team": "Los Angeles Lakers", "nationality": "International", "reputation": 50},
  "world": {"...": "basketball_sim Career.to_dict()"},
  "team_logos": {"Los Angeles Lakers": "/assets/logos/teams/lal.png"},
  "league_logos": {"nba_2026_27": "/assets/logos/leagues/nba_2026_27.png"},
  "inbox": [],
  "tactics": {"offense": "Balanced", "defense": "Man"},
  "applied_tactics_bonus": 0.0,
  "seed": 2027
}
```

The `world` payload is the underlying `basketball_sim.sim.career.Career`
state: teams, players, contracts, the schedule, results, Elo power, playoffs,
draft, free agents, transactions and the engine RNG state. Deleting the save
restores the original bundled world. `Game/saves/*.json` is git-ignored.

---

## Data pack

The pack was generated once by `tools/build_nba_data.py` from ESPN's public
JSON (teams, standings, rosters, 2026-27 season averages). Player ratings,
positions, ages, salaries and contracts are deterministic simulation inputs
derived from those averages; they are not official figures.

```bash
python3 tools/build_nba_data.py
```

The script caches HTTP responses under `tools/.cache/` and rewrites
`data/leagues/nba_2026_27/{teams,players}.csv`, `meta.json` and
`data/index.json`.

### Ratings and salaries

- Team offense/defense come from the pack's ratings, with a small Elo swing
  during a career.
- Player overall and attributes are normalized from per-game production.
- Salaries are generated from overall, age and potential on a $1.1M–$55M
  scale, then tuned so payrolls sit near the real cap and tax lines.
- The draft class is synthetic and deterministic per season.

---

## Logo assets

Logos are generated once by `Game/tools/build_assets.py` and committed as
plain files. Runtime never downloads anything: the UI only reads
`Game/assets/logos/teams.json`, `leagues.json`, `sources.json` and the local
images.

```bash
python3 -m Game.tools.build_assets
```

The build script downloads from ESPN's public CDN once and writes the
manifests plus `sources.json` with the exact source of every file. Re-run it
only if the team list changes.

**Licensing caveat:** NBA team and league logos are trademarks and copyrighted
works. They are bundled for local, personal, non-commercial identification
only. Do not redistribute them commercially or as part of a published product.
If you are a rights holder and want an asset removed, delete the corresponding
file and manifest entry.

Attribution and exact URLs are stored in
`Game/assets/logos/sources.json`.

---

## Architecture

```
Game/
├── __init__.py
├── __main__.py          # python -m Game
├── cli.py               # teams / new / show / sim / sign / release / trade / serve
├── career.py            # ManagerCareer wrapper (saves, dashboard, finances, trades)
├── data.py              # loads the 2026-27 Career world + logo maps
├── logos.py             # local logo lookup and manifests
├── web.py               # single-page UI + JSON API + static assets
├── assets/logos/        # bundled team/league logos and manifests
├── saves/               # career JSON (git-ignored)
└── tools/build_assets.py
```

`Game.career.ManagerCareer` wraps `basketball_sim.sim.career.Career`, which
already handles the multi-season world: schedule, simulation, Elo updates,
injuries, playoffs, awards, draft, free agency, trades, development and
retirements. `Game` adds the human-manager layer on top.

---

## Tests

```bash
python3 -m unittest tests.test_career tests.test_game -v
```

Coverage includes real-pack loading, the 82-game schedule, career save/load
determinism, season → playoffs → offseason loops, dashboard wiring, free-agent
signing and release, trade partners, logo manifest coverage and the `Game`
save format.

---

## Limitations

- Ratings, salaries and contracts are simulation inputs, not official data.
- Draft prospects are synthetic; there is no real 2027 draft class.
- Finances model the salary cap, luxury tax and payroll limit, but not every
  CBA exception (Bird rights, mid-level variants, sign-and-trades).
- Trades use a simplified 125% salary rule and a value check; no pick swaps or
  trade exceptions.
- No staff, training schedules, two-way contracts or G-League affiliates.
- The web server is intended for local use and has no authentication.
