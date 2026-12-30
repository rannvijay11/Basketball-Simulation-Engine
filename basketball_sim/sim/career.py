"""Multi-season basketball career simulation.

The career owns a private copy of every team and player.  Pack files are
read-only; all movement, development, drafts and results live in this object
or in a JSON save produced by :meth:`Career.save`.

The design mirrors the football engine's career package but uses basketball's
structure: an 82-game schedule, conference standings, a play-in tournament,
best-of-seven playoffs, a two-round draft lottery, free agency and a soft
payroll limit instead of promotion and relegation.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

from ..data.models import Player, Team
from ..data.packs import load_index, load_pack, resolve_pack
from ..fixtures import Fixture, generate_nba_schedule
from ..ratings.models import GameModel
from ..sim.game import GameSimulator, SimulationSummary
from ..sim.playbyplay import PlayByPlaySimulator
from ..utils.rng import make_rng

CAREER_VERSION = 1

SALARY_CAP = 165_000_000
LUXURY_TAX = 200_000_000
PAYROLL_LIMIT = 240_000_000
MIN_SALARY = 1_100_000
MAX_SALARY = 55_000_000
MAX_ROSTER = 20
MIN_ROSTER = 13
PLAYOFF_SPOTS = 8

ELO_BASE = 1500.0
ELO_HOME = 60.0
ELO_K = 12.0
POWER_POINT_SCALE = 12.0

# How strongly a roster change moves a team's power rating.  A trade that
# adds a star can matter immediately without letting one deal break the league.
ROSTER_POWER_SCALE = 320.0
ROSTER_POWER_CAP = 55.0

FIRST_NAMES = [
    "Aiden", "Amari", "Andre", "Anthony", "Caleb", "Cameron", "Carter", "Chase",
    "Darius", "Devin", "Dylan", "Elijah", "Ethan", "Isaiah", "Jalen", "Jaxon",
    "Jordan", "Josiah", "Julian", "Kai", "Kendrick", "Levi", "Liam", "Lucas",
    "Malik", "Marcus", "Mason", "Mateo", "Micah", "Miles", "Noah", "Owen",
    "Quentin", "Riley", "Roman", "Shawn", "Terrance", "Theo", "Tyrese", "Xavier",
]
LAST_NAMES = [
    "Adams", "Allen", "Anderson", "Bailey", "Baker", "Bennett", "Brooks", "Brown",
    "Butler", "Carter", "Coleman", "Collins", "Cook", "Cooper", "Davis", "Diaz",
    "Edwards", "Ellis", "Evans", "Foster", "Garcia", "Gray", "Green", "Hall",
    "Harris", "Hayes", "Hill", "Howard", "Jackson", "James", "Johnson", "Jones",
    "King", "Lee", "Lewis", "Martin", "Mitchell", "Moore", "Morgan", "Morris",
    "Nelson", "Parker", "Patterson", "Perry", "Powell", "Price", "Reed", "Reed",
    "Robinson", "Ross", "Russell", "Sanders", "Scott", "Simmons", "Smith",
    "Stewart", "Taylor", "Thomas", "Thompson", "Turner", "Walker", "Ward",
    "Washington", "Watson", "White", "Williams", "Wilson", "Wright", "Young",
]


def season_label(year: int) -> str:
    return f"{year}-{str(year + 1)[-2:]}"


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def salary_for(player: Player) -> int:
    base = player.overall
    if base >= 1.30:
        salary = 48_000_000
    elif base <= 0.80:
        salary = MIN_SALARY
    else:
        salary = int(MIN_SALARY + (base - 0.80) * 62_000_000)
    age = player.age or 27
    if 27 <= age <= 31:
        salary = int(salary * 1.05)
    elif age and age <= 21:
        salary = int(salary * 0.80)
    return int(clamp(salary, MIN_SALARY, MAX_SALARY))


def player_value(player: Player) -> int:
    overall = max(0.60, player.overall)
    age = player.age or 26
    if age <= 23:
        age_factor = 1.22
    elif age <= 27:
        age_factor = 1.08
    elif age <= 30:
        age_factor = 0.92
    elif age <= 33:
        age_factor = 0.62
    else:
        age_factor = 0.30
    return int((overall ** 5) * 30_000_000 * age_factor)


def roster_strength(team: Team) -> float:
    values = sorted((player.overall for player in team.players), reverse=True)
    if not values:
        return 0.0
    top3 = sum(values[:3]) / min(3, len(values))
    top6 = sum(values[:6]) / min(6, len(values))
    everyone = sum(values) / len(values)
    return 0.50 * top3 + 0.30 * top6 + 0.20 * everyone


def team_payroll(team: Team) -> int:
    return sum(player.salary or salary_for(player) for player in team.players)


def _player_from_dict(payload: dict[str, Any]) -> Player:
    return Player.from_dict(payload)


@dataclass
class CareerLeague:
    id: str
    name: str
    country: str = "USA"
    level: int = 1
    teams: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "country": self.country,
            "level": self.level,
            "teams": list(self.teams),
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "CareerLeague":
        return cls(
            id=str(payload.get("id", "nba")),
            name=str(payload.get("name", "NBA")),
            country=str(payload.get("country", "USA")),
            level=int(payload.get("level", 1) or 1),
            teams=list(payload.get("teams", [])),
        )


class Career:
    """An in-memory multi-season NBA world."""

    def __init__(
        self,
        league: CareerLeague,
        teams: dict[str, Team],
        *,
        season: int = 2026,
        rng: random.Random | None = None,
        history: list[dict[str, Any]] | None = None,
        schedule: list[Fixture] | None = None,
        phase: str = "regular",
        game_index: int = 0,
        power: dict[str, float] | None = None,
        records: dict[str, dict[str, Any]] | None = None,
        results: list[dict[str, Any]] | None = None,
        playoffs: dict[str, Any] | None = None,
        draft: dict[str, Any] | None = None,
        free_agents: list[Player] | None = None,
        transactions: list[dict[str, Any]] | None = None,
    ) -> None:
        self.league = league
        self.teams = {name: copy.deepcopy(team) for name, team in teams.items()}
        self.season = int(season)
        self.rng = rng or make_rng()
        self.history: list[dict[str, Any]] = list(history or [])
        self.phase = phase
        self.records: dict[str, dict[str, Any]] = records or {
            name: {"wins": 0, "losses": 0, "points_for": 0, "points_against": 0, "streak": []}
            for name in self.teams
        }
        self.power: dict[str, float] = power or self._initial_power()
        self.results: list[dict[str, Any]] = list(results or [])
        self.playoffs = playoffs
        self.draft = draft
        self.free_agents = list(free_agents or [])
        self.transactions: list[dict[str, Any]] = list(transactions or [])
        self.schedule: list[Fixture] = list(
            schedule or generate_nba_schedule(list(self.teams.values()), season=self.season)
        )
        self.game_index = int(game_index)
        self._validate()

    # ------------------------------------------------------------------
    # construction
    # ------------------------------------------------------------------
    @classmethod
    def from_packs(
        cls,
        *,
        pack: str | None = None,
        data_dir: str | Path | None = None,
        season: int | None = None,
        rng: random.Random | None = None,
    ) -> "Career":
        index = load_index(data_dir)
        pack_id = pack
        if not pack_id:
            rows = [row for row in index.get("leagues", []) if row.get("id")]
            if not rows:
                raise ValueError("no bundled basketball data packs found")
            rows.sort(key=lambda row: str(row.get("season", "")))
            pack_id = str(rows[-1]["id"])
        pack_teams, meta = load_pack(pack_id, data_dir)
        if len(pack_teams) < 2:
            raise ValueError(f"pack {pack_id!r} does not contain enough teams")
        season_year = season
        if season_year is None:
            marker = str(meta.get("season", ""))[:4]
            season_year = int(marker) if marker.isdigit() else 2026
        league = CareerLeague(
            id=pack_id,
            name=str(meta.get("name", pack_id)).split(" (")[0],
            country=str(meta.get("country", "USA")),
            level=int(meta.get("level", 1) or 1),
            teams=[team.name for team in pack_teams],
        )
        teams = {team.name: team for team in pack_teams}
        for team in teams.values():
            team.players.sort(key=lambda p: (-p.overall, p.name))
            for player in team.players:
                if not player.salary:
                    player.salary = salary_for(player)
                if not player.contract_years:
                    player.contract_years = 1
                if not player.age:
                    player.age = 26
                if not player.potential or player.potential < player.overall:
                    player.potential = round(min(1.55, max(player.overall, player.overall + 0.02)), 3)
                if not player.draft_year:
                    player.draft_year = season_year - max(0, player.age - 19)
        career = cls(league, teams, season=season_year, rng=rng)
        career.seed_free_agents()
        return career

    @classmethod
    def from_teams(
        cls,
        teams: Sequence[Team],
        *,
        season: int = 2026,
        rng: random.Random | None = None,
    ) -> "Career":
        team_map = {team.name: team for team in teams}
        for team in team_map.values():
            for player in team.players:
                if not player.salary:
                    player.salary = salary_for(player)
                if not player.age:
                    player.age = 26
                if not player.potential or player.potential < player.overall:
                    player.potential = round(min(1.55, max(player.overall, player.overall + 0.02)), 3)
                if not player.draft_year:
                    player.draft_year = season - max(0, player.age - 19)
        league = CareerLeague(
            id="custom",
            name="Custom League",
            teams=[team.name for team in teams],
        )
        career = cls(league, team_map, season=season, rng=rng)
        career.seed_free_agents()
        return career

    def _initial_power(self) -> dict[str, float]:
        values = list(self.teams.values())
        if not values:
            return {}
        net = [team.offense - team.defense for team in values]
        mean_net = sum(net) / len(net)
        return {
            team.name: ELO_BASE + (team.offense - team.defense - mean_net) * POWER_POINT_SCALE
            for team in values
        }

    def _validate(self) -> None:
        missing = [name for name in self.league.teams if name not in self.teams]
        if missing:
            raise ValueError(f"league references unknown teams: {missing[:4]}")

    def seed_free_agents(self, count: int = 45) -> None:
        """Create a deterministic veteran free-agent pool.

        Bundled packs only list players under contract, so a fresh career would
        otherwise have an empty market.  These players are synthetic and use
        the same rating scale as real players; they never touch pack files.
        """
        if self.free_agents or count <= 0:
            return
        taken = {p.name for team in self.teams.values() for p in team.players}
        positions = ("PG", "SG", "SF", "PF", "C")
        for index in range(count):
            rng = random.Random(f"freeagent:{self.season}:{index}")
            first = FIRST_NAMES[(index * 5 + 3) % len(FIRST_NAMES)]
            last = LAST_NAMES[(index * 11 + self.season) % len(LAST_NAMES)]
            name = f"{first} {last}"
            suffix = 2
            while name in taken:
                name = f"{first} {last} {suffix}"
                suffix += 1
            taken.add(name)
            position = positions[index % len(positions)]
            tier = 1.14 - (index / max(1, count - 1)) * 0.30
            overall = clamp(tier + rng.uniform(-0.025, 0.025), 0.74, 1.20)
            rating = lambda bias=1.0: round(clamp(overall * bias + rng.uniform(-0.03, 0.03), 0.62, 1.45), 3)
            rebounding_bias = 1.12 if position in {"PF", "C"} else 0.92
            playmaking_bias = 1.12 if position in {"PG", "SG"} else 0.94
            age = rng.randint(22, 34)
            player = Player(
                name=name,
                position=position,
                offense=rating(1.02),
                defense=rating(0.96),
                shooting=rating(1.0),
                rebounding=rating(rebounding_bias),
                playmaking=rating(playmaking_bias),
                stamina=round(clamp(0.95 + rng.uniform(-0.06, 0.08), 0.80, 1.15), 3),
                age=age,
                potential=round(clamp(overall + (0.05 if age <= 24 else 0.01), overall, 1.35), 3),
                peak_age=27,
                draft_year=self.season - max(0, age - 19),
                contract_years=0,
                salary=0,
                player_id=f"freeagent-{self.season}-{index:03d}",
            )
            player.salary = salary_for(player)
            self.free_agents.append(player)

    # ------------------------------------------------------------------
    # persistence
    # ------------------------------------------------------------------
    def _rng_state(self) -> list[Any]:
        version, internal, gauss = self.rng.getstate()
        return [version, list(internal), gauss]

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "basketball_career_state",
            "version": CAREER_VERSION,
            "season": self.season,
            "phase": self.phase,
            "game_index": self.game_index,
            "league": self.league.as_dict(),
            "teams": [self.teams[name].as_dict() for name in sorted(self.teams)],
            "power": {name: round(value, 3) for name, value in self.power.items()},
            "records": self.records,
            "schedule": [
                {"home": row.home, "away": row.away, "matchday": row.matchday}
                for row in self.schedule
            ],
            "results": self.results,
            "playoffs": self.playoffs,
            "draft": self.draft,
            "free_agents": [player.as_dict() for player in self.free_agents],
            "transactions": self.transactions,
            "history": self.history,
            # Persist the RNG stream so a resumed save continues identically.
            "rng_state": self._rng_state(),
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any], *, rng: random.Random | None = None) -> "Career":
        if payload.get("type") not in (None, "basketball_career_state"):
            raise ValueError(f"not a basketball career state: {payload.get('type')!r}")
        if int(payload.get("version", 0) or 0) > CAREER_VERSION:
            raise ValueError(
                f"career save is newer than this build "
                f"(version {payload.get('version')}, supported {CAREER_VERSION})"
            )
        teams = {
            str(row["name"]): Team.from_dict(row)
            for row in payload.get("teams", [])
            if row.get("name")
        }
        schedule = [
            Fixture(home=str(row["home"]), away=str(row["away"]), matchday=int(row.get("matchday", 0) or 0))
            for row in payload.get("schedule", [])
        ]
        stream = rng or make_rng()
        state = payload.get("rng_state")
        if state and len(state) == 3:
            try:
                stream.setstate((int(state[0]), tuple(int(v) for v in state[1]), state[2]))
            except (TypeError, ValueError):
                pass
        return cls(
            CareerLeague.from_dict(payload.get("league", {})),
            teams,
            season=int(payload.get("season", 2026)),
            rng=stream,
            history=list(payload.get("history", [])),
            schedule=schedule,
            phase=str(payload.get("phase", "regular")),
            game_index=int(payload.get("game_index", 0) or 0),
            power={str(k): float(v) for k, v in (payload.get("power") or {}).items()},
            records=payload.get("records"),
            results=list(payload.get("results", [])),
            playoffs=payload.get("playoffs"),
            draft=payload.get("draft"),
            free_agents=[_player_from_dict(row) for row in payload.get("free_agents", [])],
            transactions=list(payload.get("transactions", [])),
        )

    def save(self, path: str | Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path, *, rng: random.Random | None = None) -> "Career":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")), rng=rng)

    # ------------------------------------------------------------------
    # summary / lookups
    # ------------------------------------------------------------------
    @property
    def season_label(self) -> str:
        return season_label(self.season)

    @property
    def teams_remaining(self) -> int:
        return max(0, len(self.schedule) - self.game_index)

    def team(self, name: str) -> Team:
        try:
            return self.teams[name]
        except KeyError as exc:
            raise KeyError(f"unknown team {name!r}") from exc

    def resolve_team(self, value: str) -> str:
        raw = value.strip()
        if raw in self.teams:
            return raw
        lowered = raw.lower()
        for name in self.teams:
            if name.lower() == lowered:
                return name
        matches = [name for name in self.teams if lowered in name.lower()]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise ValueError(f"ambiguous team {value!r}; matches: {', '.join(matches[:5])}")
        raise ValueError(f"unknown team {value!r}")

    def summary(self) -> dict[str, Any]:
        return {
            "league": {"id": self.league.id, "name": self.league.name},
            "season": self.season_label,
            "year": self.season,
            "phase": self.phase,
            "teams": len(self.teams),
            "games_played": self.game_index,
            "games_total": len(self.schedule),
            "seasons_played": len(self.history),
            "champion": (self.playoffs or {}).get("champion"),
        }

    def record(self, team_name: str) -> dict[str, Any]:
        row = self.records.get(team_name, {})
        played = int(row.get("wins", 0)) + int(row.get("losses", 0))
        return {
            "team": team_name,
            "played": played,
            "wins": int(row.get("wins", 0)),
            "losses": int(row.get("losses", 0)),
            "win_pct": round(int(row.get("wins", 0)) / played, 3) if played else 0.0,
            "points_for": int(row.get("points_for", 0)),
            "points_against": int(row.get("points_against", 0)),
            "point_diff": int(row.get("points_for", 0)) - int(row.get("points_against", 0)),
            "streak": "".join(row.get("streak", [])[-5:]),
            "power": round(self.power.get(team_name, ELO_BASE), 1),
        }

    def standings(self, conference: str | None = None) -> list[dict[str, Any]]:
        names = [
            name for name in self.teams
            if not conference or self.teams[name].conference.lower().startswith(conference.lower()[:4])
        ]
        rows = [self.record(name) for name in names]
        rows.sort(key=lambda row: (-row["win_pct"], -row["point_diff"], -row["points_for"], row["team"]))
        for index, row in enumerate(rows, start=1):
            row["position"] = index
        return rows

    def conference_standings(self) -> dict[str, list[dict[str, Any]]]:
        groups: dict[str, list[dict[str, Any]]] = {}
        for name, team in self.teams.items():
            groups.setdefault(team.conference or "League", []).append(self.record(name))
        for rows in groups.values():
            rows.sort(key=lambda row: (-row["win_pct"], -row["point_diff"], -row["points_for"], row["team"]))
            for index, row in enumerate(rows, start=1):
                row["position"] = index
        return {conference: rows for conference, rows in sorted(groups.items())}

    def schedule_view(self, team: str | None = None, limit: int = 12, include_results: bool = True) -> list[dict[str, Any]]:
        start = max(0, self.game_index - (0 if team else 0))
        rows: list[dict[str, Any]] = []
        for index in range(start, len(self.schedule)):
            fixture = self.schedule[index]
            if team and fixture.home != team and fixture.away != team:
                continue
            played = index < self.game_index
            if played and not include_results:
                continue
            row = {
                "index": index + 1,
                "matchday": fixture.matchday,
                "home": fixture.home,
                "away": fixture.away,
                "played": played,
            }
            if played and index < len(self.results):
                result = self.results[index]
                row.update(
                    {
                        "home_points": result.get("home_points"),
                        "away_points": result.get("away_points"),
                        "overtime": result.get("overtime", 0),
                    }
                )
            rows.append(row)
            if limit and len(rows) >= limit:
                break
        return rows

    def results_view(self, team: str | None = None, limit: int = 10) -> list[dict[str, Any]]:
        rows = []
        for row in reversed(self.results):
            if team and team not in {row.get("home"), row.get("away")}:
                continue
            rows.append(row)
            if len(rows) >= limit:
                break
        return rows

    # ------------------------------------------------------------------
    # ratings and simulation
    # ------------------------------------------------------------------
    def _injury_penalty(self, team: Team) -> float:
        penalty = 0.0
        for player in team.players:
            if player.injury_games > 0 or player.injured:
                penalty += max(0.0, player.overall - 0.82) * 55.0
        return min(55.0, penalty)

    def power_of(self, team_name: str) -> float:
        return self.power.get(team_name, ELO_BASE) - self._injury_penalty(self.team(team_name))

    def _derived_teams(self) -> dict[str, Team]:
        derived: dict[str, Team] = {}
        for name, team in self.teams.items():
            # Map Elo points to a per-100-possession rating swing.  The model
            # squares the (offense/defense) terms, so ~4 points of rating gap
            # translate to roughly a 16-point expected margin: keep the swing
            # small enough that a full season lands in a realistic 45-65 wins.
            swing = clamp((self.power_of(name) - ELO_BASE) * 0.010, -4.0, 4.0)
            derived[name] = Team(
                name=name,
                offense=clamp(114.5 + swing, 100.0, 130.0),
                defense=clamp(114.5 - swing, 100.0, 130.0),
                pace=team.pace if team.pace > 0 else 99.5,
                # The play-by-play simulator needs the actual rotation.
                players=list(team.players),
                personality=team.personality,
                offense_style=team.offense_style,
                defense_style=team.defense_style,
            )
        return derived

    def model(self) -> GameModel:
        return GameModel.from_teams(self._derived_teams(), ruleset="nba")

    def simulator(self) -> GameSimulator:
        return GameSimulator(self.model(), rng=self.rng, ruleset="nba")

    def _tick_injuries(self, team: Team) -> None:
        for player in team.players:
            if player.injury_games > 0:
                player.injury_games -= 1
                if player.injury_games <= 0:
                    player.injury_games = 0
                    player.injured = False

    def _maybe_injure(self, team: Team) -> None:
        rotation = sorted(team.players, key=lambda p: -p.overall)[:12]
        for player in rotation:
            if player.injured:
                continue
            chance = 0.0035 + max(0.0, player.minutes_per_game - 28) * 0.00012
            if self.rng.random() < chance:
                player.injured = True
                player.injury_games = self.rng.randint(1, 6)
                self.transactions.insert(
                    0,
                    {
                        "type": "injury",
                        "team": team.name,
                        "player": player.name,
                        "games": player.injury_games,
                        "season": self.season_label,
                    },
                )
                del self.transactions[400:]

    def _update_power(self, home: str, away: str, home_points: int, away_points: int, k: float = ELO_K) -> None:
        home_power = self.power.get(home, ELO_BASE)
        away_power = self.power.get(away, ELO_BASE)
        expected = 1.0 / (1.0 + 10 ** ((away_power - home_power - ELO_HOME) / 400.0))
        score = 1.0 if home_points > away_points else 0.0
        margin = abs(home_points - away_points)
        margin_factor = (margin + 3.0) ** 0.8 / 7.5
        delta = k * margin_factor * (score - expected)
        self.power[home] = home_power + delta
        self.power[away] = away_power - delta

    def _record_game(self, result: dict[str, Any]) -> None:
        home, away = result["home"], result["away"]
        hp, ap = int(result["home_points"]), int(result["away_points"])
        for team_name, scored, allowed in ((home, hp, ap), (away, ap, hp)):
            row = self.records.setdefault(
                team_name,
                {"wins": 0, "losses": 0, "points_for": 0, "points_against": 0, "streak": []},
            )
            row["points_for"] += scored
            row["points_against"] += allowed
            if scored > allowed:
                row["wins"] += 1
                row["streak"].append("W")
            else:
                row["losses"] += 1
                row["streak"].append("L")
            row["streak"] = row["streak"][-10:]

    def play_next_game(
        self,
        *,
        focus_team: str | None = None,
        use_playbyplay: bool = False,
        preferred_lineups: dict[str, list[str]] | None = None,
    ) -> dict[str, Any]:
        if self.phase != "regular":
            raise ValueError(f"cannot play a regular-season game in phase {self.phase!r}")
        if self.game_index >= len(self.schedule):
            self.phase = "playoffs"
            raise ValueError("regular season is complete")
        fixture = self.schedule[self.game_index]
        for name in (fixture.home, fixture.away):
            self._tick_injuries(self.team(name))

        use_pbp = use_playbyplay or (focus_team is not None and focus_team in {fixture.home, fixture.away})
        if use_pbp:
            simulator = PlayByPlaySimulator(
                self.model(),
                self._derived_teams(),
                rng=self.rng,
                ruleset="nba",
            )
            game = simulator.simulate(fixture.home, fixture.away, preferred_lineups=preferred_lineups)
            result = {
                "home": game.home,
                "away": game.away,
                "home_points": game.home_points,
                "away_points": game.away_points,
                "overtime": game.overtime_periods,
                "game_index": self.game_index + 1,
                "matchday": fixture.matchday,
            }
            if focus_team in {fixture.home, fixture.away}:
                result["box_score"] = game.stats
                result["events"] = [
                    {
                        "minute": event.minute,
                        "team": event.team,
                        "kind": event.kind,
                        "player": event.player,
                        "points": event.points,
                        "detail": event.detail,
                        "play_id": event.play_id,
                    }
                    for event in game.events
                ]
        else:
            game = self.simulator().simulate(fixture.home, fixture.away)
            result = {
                "home": game.home,
                "away": game.away,
                "home_points": game.home_points,
                "away_points": game.away_points,
                "overtime": game.overtime_periods,
                "game_index": self.game_index + 1,
                "matchday": fixture.matchday,
            }

        self._record_game(result)
        self._update_power(fixture.home, fixture.away, result["home_points"], result["away_points"])
        self._maybe_injure(self.team(fixture.home))
        self._maybe_injure(self.team(fixture.away))
        self.results.append(result)
        self.game_index += 1
        if self.game_index >= len(self.schedule):
            self.phase = "playoffs"
        return result

    def play_regular_season(
        self,
        *,
        focus_team: str | None = None,
        progress: Any | None = None,
    ) -> list[dict[str, Any]]:
        played: list[dict[str, Any]] = []
        total = len(self.schedule)
        while self.phase == "regular" and self.game_index < total:
            played.append(self.play_next_game(focus_team=focus_team))
            if progress and (len(played) % 100 == 0 or self.game_index >= total):
                progress(self.game_index, total)
        return played

    def play_next_matchday(
        self,
        *,
        focus_team: str | None = None,
        use_playbyplay: bool = False,
        preferred_lineups: dict[str, list[str]] | None = None,
    ) -> list[dict[str, Any]]:
        """Play every fixture on the current schedule date."""
        if self.phase != "regular":
            raise ValueError(f"cannot play a regular-season matchday in phase {self.phase!r}")
        if self.game_index >= len(self.schedule):
            raise ValueError("regular season is complete")
        matchday = self.schedule[self.game_index].matchday
        played: list[dict[str, Any]] = []
        while (
            self.phase == "regular"
            and self.game_index < len(self.schedule)
            and self.schedule[self.game_index].matchday == matchday
        ):
            played.append(
                self.play_next_game(
                    focus_team=focus_team,
                    use_playbyplay=use_playbyplay,
                    preferred_lineups=preferred_lineups,
                )
            )
        return played

    # ------------------------------------------------------------------
    # playoffs
    # ------------------------------------------------------------------
    def _seeds(self, conference: str) -> list[str]:
        rows = self.standings(conference)
        return [row["team"] for row in rows]

    def _sim_series(self, higher: str, lower: str, best_of: int = 7) -> dict[str, Any]:
        needed = best_of // 2 + 1
        pattern = [higher, higher, lower, lower, higher, lower, higher]
        wins_higher = wins_lower = 0
        games: list[dict[str, Any]] = []
        for index in range(best_of):
            home = pattern[index]
            away = lower if home == higher else higher
            for name in (home, away):
                self._tick_injuries(self.team(name))
            game = self.simulator().simulate(home, away)
            self._update_power(home, away, game.home_points, game.away_points, k=8.0)
            winner = home if game.home_points > game.away_points else away
            if winner == higher:
                wins_higher += 1
            else:
                wins_lower += 1
            games.append(
                {
                    "game": index + 1,
                    "home": home,
                    "away": away,
                    "home_points": game.home_points,
                    "away_points": game.away_points,
                    "winner": winner,
                }
            )
            if wins_higher == needed or wins_lower == needed:
                break
        return {
            "higher": higher,
            "lower": lower,
            "wins_higher": wins_higher,
            "wins_lower": wins_lower,
            "winner": higher if wins_higher > wins_lower else lower,
            "games": games,
        }

    def _play_in(self, conference: str) -> dict[str, Any]:
        seeds = self._seeds(conference)
        seven, eight, nine, ten = seeds[6], seeds[7], seeds[8], seeds[9]
        first = self._sim_series(seven, eight, best_of=1)
        second = self._sim_series(nine, ten, best_of=1)
        final_seed_eight = self._sim_series(first["winner"], second["winner"], best_of=1)
        return {
            "conference": conference,
            "games": [first, second, final_seed_eight],
            "seven": seven,
            "eight": eight,
            "nine": nine,
            "ten": ten,
            "seed_seven": first["winner"],
            "seed_eight": final_seed_eight["winner"],
        }

    def _bracket_round(self, seeds: list[str], round_name: str) -> dict[str, Any]:
        series = []
        for i in range(0, len(seeds), 2):
            series.append(self._sim_series(seeds[i], seeds[i + 1]))
        return {"name": round_name, "series": series, "winners": [row["winner"] for row in series]}

    def _conference_bracket(self, conference: str, seed_seven: str, seed_eight: str) -> dict[str, Any]:
        seeds = self._seeds(conference)
        # Bracket order: 1v8, 4v5, 3v6, 2v7.  The play-in winners take the
        # 7 and 8 seeds, so the top two seeds face them respectively.
        final_seeds = [
            seeds[0], seed_eight,
            seeds[3], seeds[4],
            seeds[2], seeds[5],
            seeds[1], seed_seven,
        ]
        rounds = []
        current = final_seeds
        for name in ("First Round", "Conference Semifinals", "Conference Finals"):
            round_result = self._bracket_round(current, name)
            rounds.append(round_result)
            current = round_result["winners"]
        return {"conference": conference, "seeds": final_seeds, "rounds": rounds, "champion": current[0]}

    def run_playoffs(self) -> dict[str, Any]:
        if self.phase not in {"regular", "playoffs"}:
            raise ValueError(f"playoffs are not available in phase {self.phase!r}")
        if self.game_index < len(self.schedule):
            raise ValueError("finish the regular season before the playoffs")
        play_in = {conference: self._play_in(conference) for conference in self._conferences()}
        brackets = {}
        for conference in self._conferences():
            info = play_in[conference]
            brackets[conference] = self._conference_bracket(
                conference, info["seed_seven"], info["seed_eight"]
            )
        finalists = {conference: brackets[conference]["champion"] for conference in brackets}
        conferences = self._conferences()
        finals = self._sim_series(finalists[conferences[0]], finalists[conferences[1]]) if len(conferences) >= 2 else None
        champion = finals["winner"] if finals else (conferences[0] if conferences else None)
        runner_up = None
        if finals:
            runner_up = finals["lower"] if finals["winner"] == finals["higher"] else finals["higher"]
        mvp = None
        if champion:
            candidates = sorted(self.team(champion).players, key=lambda p: -p.overall)
            mvp = candidates[0].name if candidates else None
        self.playoffs = {
            "season": self.season_label,
            "play_in": play_in,
            "brackets": brackets,
            "finals": finals,
            "champion": champion,
            "runner_up": runner_up,
            "finals_mvp": mvp,
        }
        self.phase = "offseason"
        return self.playoffs

    def _conferences(self) -> list[str]:
        rows = sorted({team.conference or "League" for team in self.teams.values()})
        return rows

    # ------------------------------------------------------------------
    # awards and season reports
    # ------------------------------------------------------------------
    def awards(self) -> dict[str, Any]:
        rows = []
        for team in self.teams.values():
            wins = self.records.get(team.name, {}).get("wins", 0)
            for player in team.players:
                rows.append((player, team, wins))
        if not rows:
            return {}

        def mvp_score(item: tuple[Player, Team, int]) -> float:
            player, team, wins = item
            return player.overall * 100.0 + wins * 0.35

        mvp_player, mvp_team, _ = max(rows, key=mvp_score)
        dpoy_player, dpoy_team, _ = max(rows, key=lambda item: item[0].defense * 100.0 + item[0].rebounding)
        rookies = [item for item in rows if 0 < item[0].age <= 22]
        rookie_player, rookie_team = (None, None)
        if rookies:
            rookie_player, rookie_team, _ = max(rookies, key=lambda item: item[0].overall)
        all_nba = [
            {
                "player": player.name,
                "team": team.name,
                "position": player.position,
                "overall": round(player.overall, 3),
            }
            for player, team, _ in sorted(rows, key=lambda item: -item[0].overall)[:15]
        ]
        return {
            "mvp": {"player": mvp_player.name, "team": mvp_team.name, "overall": round(mvp_player.overall, 3)},
            "dpoy": {"player": dpoy_player.name, "team": dpoy_team.name, "defense": round(dpoy_player.defense, 3)},
            "rookie": (
                {"player": rookie_player.name, "team": rookie_team.name, "overall": round(rookie_player.overall, 3)}
                if rookie_player and rookie_team
                else None
            ),
            "all_nba": all_nba,
        }

    def season_report(self, manager_team: str | None = None) -> dict[str, Any]:
        conferences = self.conference_standings()
        report = {
            "season": self.season_label,
            "year": self.season,
            "conferences": conferences,
            "playoffs": self.playoffs,
            "awards": self.awards() if self.playoffs else {},
            "transactions": [row for row in self.transactions if row.get("season") == self.season_label][:40],
        }
        if manager_team and manager_team in self.teams:
            row = self.record(manager_team)
            row["conference"] = self.teams[manager_team].conference
            report["manager_team"] = row
        return report

    # ------------------------------------------------------------------
    # roster moves
    # ------------------------------------------------------------------
    def _adjust_power_for_roster(self, team_name: str, before: float) -> None:
        after = roster_strength(self.team(team_name))
        delta = clamp((after - before) * ROSTER_POWER_SCALE, -ROSTER_POWER_CAP, ROSTER_POWER_CAP)
        self.power[team_name] = self.power.get(team_name, ELO_BASE) + delta

    def log(self, payload: dict[str, Any]) -> None:
        payload.setdefault("season", self.season_label)
        self.transactions.insert(0, payload)
        del self.transactions[400:]

    def sign_free_agent(self, team_name: str, player_name: str, salary: int | None = None) -> dict[str, Any]:
        team = self.team(team_name)
        if len(team.players) >= MAX_ROSTER:
            raise ValueError(f"{team_name} roster is full ({MAX_ROSTER})")
        player = next((p for p in self.free_agents if p.name == player_name), None)
        if player is None:
            raise ValueError(f"{player_name!r} is not a free agent")
        ask = int(salary if salary is not None else max(player.salary, salary_for(player)))
        ask = int(clamp(ask, MIN_SALARY, MAX_SALARY))
        if team_payroll(team) + ask > PAYROLL_LIMIT:
            raise ValueError(
                f"not enough payroll room: {ask:,} needed, "
                f"{max(0, PAYROLL_LIMIT - team_payroll(team)):,} available"
            )
        before = roster_strength(team)
        self.free_agents.remove(player)
        player.salary = ask
        player.contract_years = max(1, player.contract_years)
        player.injured = False
        player.injury_games = 0
        team.players.append(player)
        self._adjust_power_for_roster(team_name, before)
        record = {
            "type": "free_agent_signing",
            "team": team_name,
            "player": player.name,
            "position": player.position,
            "salary": ask,
        }
        self.log(record)
        return record

    def release_player(self, team_name: str, player_name: str) -> dict[str, Any]:
        team = self.team(team_name)
        if len(team.players) <= MIN_ROSTER - 1:
            raise ValueError(f"cannot go below {MIN_ROSTER - 1} players")
        player = next((p for p in team.players if p.name == player_name), None)
        if player is None:
            raise ValueError(f"{player_name!r} is not on {team_name}")
        before = roster_strength(team)
        team.players.remove(player)
        player.contract_years = 0
        self.free_agents.append(player)
        self._adjust_power_for_roster(team_name, before)
        record = {
            "type": "release",
            "team": team_name,
            "player": player.name,
            "position": player.position,
        }
        self.log(record)
        return record

    def trade(
        self,
        team_name: str,
        partner_name: str,
        outgoing_names: Sequence[str],
        incoming_names: Sequence[str],
        *,
        force: bool = False,
    ) -> dict[str, Any]:
        if team_name == partner_name:
            raise ValueError("cannot trade with yourself")
        team = self.team(team_name)
        partner = self.team(partner_name)
        outgoing = [p for p in team.players if p.name in set(outgoing_names)]
        incoming = [p for p in partner.players if p.name in set(incoming_names)]
        if len(outgoing) != len(set(outgoing_names)):
            raise ValueError("one or more outgoing players were not found")
        if len(incoming) != len(set(incoming_names)):
            raise ValueError("one or more incoming players were not found")
        if not outgoing and not incoming:
            raise ValueError("a trade needs at least one player")
        if len(team.players) - len(outgoing) + len(incoming) > MAX_ROSTER:
            raise ValueError(f"{team_name} would exceed the roster limit")
        if len(partner.players) - len(incoming) + len(outgoing) > MAX_ROSTER:
            raise ValueError(f"{partner_name} would exceed the roster limit")

        outgoing_salary = sum(p.salary for p in outgoing)
        incoming_salary = sum(p.salary for p in incoming)
        if not force:
            if incoming_salary > outgoing_salary * 1.25 + 100_000:
                raise ValueError("incoming salary does not match outgoing salary (125% rule)")
            if outgoing_salary > incoming_salary * 1.25 + 100_000:
                raise ValueError("partner cannot absorb the outgoing salary (125% rule)")
            outgoing_value = sum(player_value(p) for p in outgoing)
            incoming_value = sum(player_value(p) for p in incoming)
            if incoming_value < outgoing_value * 0.97:
                raise ValueError(
                    f"{partner_name} rejected the trade: incoming value "
                    f"{incoming_value:,} is below {outgoing_value:,}"
                )

        team_before = roster_strength(team)
        partner_before = roster_strength(partner)
        for player in outgoing:
            team.players.remove(player)
            partner.players.append(player)
        for player in incoming:
            partner.players.remove(player)
            team.players.append(player)
        team.players.sort(key=lambda p: (-p.overall, p.name))
        partner.players.sort(key=lambda p: (-p.overall, p.name))
        self._adjust_power_for_roster(team_name, team_before)
        self._adjust_power_for_roster(partner_name, partner_before)
        record = {
            "type": "trade",
            "team": team_name,
            "partner": partner_name,
            "outgoing": [{"player": p.name, "salary": p.salary} for p in outgoing],
            "incoming": [{"player": p.name, "salary": p.salary} for p in incoming],
        }
        self.log(record)
        return record

    def payroll(self, team_name: str) -> dict[str, Any]:
        team = self.team(team_name)
        payroll = team_payroll(team)
        return {
            "payroll": payroll,
            "salary_cap": SALARY_CAP,
            "luxury_tax": LUXURY_TAX,
            "payroll_limit": PAYROLL_LIMIT,
            "cap_space": max(0, SALARY_CAP - payroll),
            "room": max(0, PAYROLL_LIMIT - payroll),
            "tax_bill": max(0, payroll - LUXURY_TAX) * 1.5,
            "roster_size": len(team.players),
        }

    # ------------------------------------------------------------------
    # offseason
    # ------------------------------------------------------------------
    def _develop_players(self) -> list[dict[str, Any]]:
        changes: list[dict[str, Any]] = []
        attributes = ("offense", "defense", "shooting", "rebounding", "playmaking", "stamina")
        for team in self.teams.values():
            for player in list(team.players):
                old_overall = player.overall
                player.age = (player.age or 26) + 1
                player.form = 1.0
                player.fitness = 1.0
                player.injured = False
                player.injury_games = 0
                if player.age <= (player.peak_age or 27):
                    growth = 0.012 + max(0.0, player.potential - old_overall) * 0.10
                    growth *= max(0.35, 1.0 - abs(player.age - 21) / 18.0)
                else:
                    growth = -0.008 * (player.age - (player.peak_age or 27))
                growth = clamp(growth, -0.045, 0.045)
                for attribute in attributes:
                    value = getattr(player, attribute)
                    setattr(player, attribute, round(clamp(value * (1.0 + growth), 0.62, 1.65), 3))
                player.contract_years = max(0, player.contract_years - 1)
                delta = player.overall - old_overall
                if abs(delta) >= 0.01:
                    changes.append(
                        {
                            "player": player.name,
                            "team": team.name,
                            "age": player.age,
                            "change": round(delta, 3),
                            "overall": round(player.overall, 3),
                        }
                    )
                if not player.salary:
                    player.salary = salary_for(player)
                # Retirement: age and decline catch up with veterans.
                if player.age >= 38 and self.rng.random() < 0.18 + (player.age - 38) * 0.12:
                    team.players.remove(player)
                    changes.append(
                        {"player": player.name, "team": team.name, "age": player.age, "retired": True}
                    )
        changes.sort(key=lambda row: -abs(row.get("change", 0)))
        return changes

    def _expire_contracts(self) -> None:
        for team in self.teams.values():
            expiring = [p for p in team.players if p.contract_years <= 0]
            for player in expiring:
                team.players.remove(player)
                player.contract_years = 0
                self.free_agents.append(player)

    def _ai_free_agency(self) -> list[dict[str, Any]]:
        signed: list[dict[str, Any]] = []
        # Re-sign and fill rosters, best teams and best players first.
        for team in sorted(self.teams.values(), key=lambda t: -roster_strength(t)):
            while len(team.players) < MIN_ROSTER + 1 and self.free_agents:
                payroll = team_payroll(team)
                affordable = [p for p in self.free_agents if payroll + max(p.salary, salary_for(p)) <= PAYROLL_LIMIT]
                if not affordable:
                    break
                player = max(affordable, key=lambda p: (p.overall, -max(p.salary, salary_for(p))))
                self.free_agents.remove(player)
                player.salary = int(max(player.salary, salary_for(player)))
                player.contract_years = max(1, player.contract_years)
                team.players.append(player)
                signed.append({"team": team.name, "player": player.name, "salary": player.salary})
            team.players.sort(key=lambda p: (-p.overall, p.name))
        return signed

    def _draft_order(self) -> list[str]:
        playoff_teams: set[str] = set()
        if self.playoffs:
            for bracket in self.playoffs.get("brackets", {}).values():
                playoff_teams.update(bracket.get("seeds", []))
            finalists = [self.playoffs.get("champion"), self.playoffs.get("runner_up")]
            playoff_teams.update(name for name in finalists if name)
            for conference, rows in self.conference_standings().items():
                playoff_teams.update(row["team"] for row in rows[:PLAYOFF_SPOTS])
        rows = [self.record(name) for name in self.teams if name not in playoff_teams]
        rows.sort(key=lambda row: (row["win_pct"], row["point_diff"], row["points_for"]))
        lottery_teams = [row["team"] for row in rows][:14]
        # Weighted lottery for the first four picks, then reverse standings.
        weights = [140, 140, 140, 125, 105, 90, 75, 60, 45, 30, 20, 15, 10, 5]
        pool = lottery_teams[: len(weights)]
        lottery: list[str] = []
        for _ in range(min(4, len(pool))):
            total = sum(weights[: len(pool)])
            roll = self.rng.random() * total
            running = 0.0
            for index, team_name in enumerate(pool):
                running += weights[index]
                if roll <= running:
                    lottery.append(team_name)
                    pool.pop(index)
                    weights.pop(index)
                    break
        remaining = [name for name in lottery_teams if name not in lottery]
        remaining.sort(key=lambda name: (self.record(name)["win_pct"], self.record(name)["point_diff"]))
        bottom = lottery + remaining
        non_playoff = set(bottom)
        other_teams = [name for name in self.teams if name not in non_playoff]
        other_teams.sort(key=lambda name: (self.record(name)["win_pct"], self.record(name)["point_diff"]))
        return bottom + other_teams

    def _prospect(self, index: int, season: int) -> Player:
        first = FIRST_NAMES[(index * 7 + season) % len(FIRST_NAMES)]
        last = LAST_NAMES[(index * 13 + season * 3) % len(LAST_NAMES)]
        name = f"{first} {last}"
        position = ["PG", "SG", "SF", "PF", "C"][index % 5]
        rng = random.Random(f"prospect:{season}:{index}:{name}")
        talent = max(0.0, 1.0 - index / 80.0)
        overall = 0.74 + talent * 0.20 + rng.uniform(-0.03, 0.03)
        potential = clamp(overall + 0.12 + talent * 0.12 + rng.uniform(0.0, 0.06), overall, 1.55)
        ratings = {
            "offense": overall * (1.0 + rng.uniform(-0.05, 0.08)),
            "defense": overall * (1.0 + rng.uniform(-0.08, 0.05)),
            "shooting": overall * (1.0 + rng.uniform(-0.06, 0.08)),
            "rebounding": overall * (1.0 + (0.10 if position in {"PF", "C"} else -0.04)),
            "playmaking": overall * (1.0 + (0.10 if position in {"PG", "SG"} else -0.03)),
            "stamina": 0.92 + rng.uniform(0.0, 0.12),
        }
        age = 19 + index % 4
        player = Player(
            name=name,
            position=position,
            age=age,
            offense=round(clamp(ratings["offense"], 0.65, 1.45), 3),
            defense=round(clamp(ratings["defense"], 0.65, 1.35), 3),
            shooting=round(clamp(ratings["shooting"], 0.65, 1.45), 3),
            rebounding=round(clamp(ratings["rebounding"], 0.65, 1.40), 3),
            playmaking=round(clamp(ratings["playmaking"], 0.65, 1.45), 3),
            stamina=round(clamp(ratings["stamina"], 0.80, 1.20), 3),
            potential=round(potential, 3),
            peak_age=27,
            draft_year=season,
            contract_years=3,
            salary=MIN_SALARY,
            player_id=f"prospect-{season}-{index:03d}",
        )
        player.salary = salary_for(player)
        return player

    def run_draft(self) -> dict[str, Any]:
        order = self._draft_order()
        prospects = [self._prospect(index, self.season + 1) for index in range(60)]
        picks: list[dict[str, Any]] = []
        pick_number = 0
        for round_number, round_order in ((1, order), (2, order)):
            for team_name in round_order:
                if not prospects:
                    break
                pick_number += 1
                team = self.team(team_name)
                # Best player available with a small positional-need bump.
                counts = {position: 0 for position in ("PG", "SG", "SF", "PF", "C")}
                for player in team.players:
                    counts[player.position] = counts.get(player.position, 0) + 1
                def score(candidate: Player) -> float:
                    need = 1.0 + max(0, 4 - counts.get(candidate.position, 0)) * 0.02
                    return (candidate.overall + max(0.0, candidate.potential - candidate.overall) * 0.35) * need
                prospect = max(prospects, key=score)
                prospects.remove(prospect)
                prospect.contract_years = 3 if round_number == 1 else 2
                prospect.salary = salary_for(prospect)
                team.players.append(prospect)
                team.players.sort(key=lambda p: (-p.overall, p.name))
                picks.append(
                    {
                        "pick": pick_number,
                        "round": round_number,
                        "team": team_name,
                        "player": prospect.name,
                        "position": prospect.position,
                        "age": prospect.age,
                        "overall": round(prospect.overall, 3),
                        "potential": round(prospect.potential, 3),
                    }
                )
        self.free_agents.extend(prospects)
        self.draft = {
            "season": season_label(self.season),
            "order": order,
            "picks": picks,
            "undrafted": [player.name for player in prospects],
        }
        self.log({"type": "draft", "season": season_label(self.season), "picks": picks[:60]})
        return self.draft

    def _trim_rosters(self) -> list[dict[str, Any]]:
        """Move surplus players to free agency so rosters fit the season limit."""
        cut: list[dict[str, Any]] = []
        for team in self.teams.values():
            team.players.sort(key=lambda p: (-p.overall, p.name))
            while len(team.players) > MAX_ROSTER:
                player = min(team.players, key=lambda p: (p.overall, p.age))
                team.players.remove(player)
                player.contract_years = 0
                self.free_agents.append(player)
                cut.append({"team": team.name, "player": player.name})
        return cut

    def _rebalance_power(self) -> None:
        """Blend end-of-offseason rosters back toward the Elo baseline.

        Roster moves nudge power during the season, but without a fade the
        ratings would ratchet away from 1500 over many years.  This keeps the
        league centered while preserving relative roster strength.
        """
        strengths = {name: roster_strength(team) for name, team in self.teams.items()}
        if not strengths:
            return
        mean = sum(strengths.values()) / len(strengths)
        for name, strength in strengths.items():
            target = ELO_BASE + (strength - mean) * 500.0
            current = self.power.get(name, ELO_BASE)
            self.power[name] = round(0.65 * current + 0.35 * target, 3)

    def run_offseason(self) -> dict[str, Any]:
        if self.phase not in {"offseason"}:
            if self.playoffs is None:
                raise ValueError("run the playoffs before the offseason")
        # Capture the completed season before mutating anything.
        report = self.season_report()
        development = self._develop_players()
        self._expire_contracts()
        self._ai_free_agency()
        draft = self.run_draft()
        # Free agency again after the draft fills any remaining holes.
        self._ai_free_agency()
        trimmed = self._trim_rosters()
        self._ai_free_agency()
        self._rebalance_power()
        report["development"] = development[:30]
        report["draft"] = draft
        report["retirements"] = [row for row in development if row.get("retired")]
        report["roster_cuts"] = trimmed
        self.history.append(report)
        self.season += 1
        self.records = {
            name: {"wins": 0, "losses": 0, "points_for": 0, "points_against": 0, "streak": []}
            for name in self.teams
        }
        self.results = []
        self.playoffs = None
        self.game_index = 0
        self.schedule = generate_nba_schedule(list(self.teams.values()), season=self.season)
        self.phase = "regular"
        return report

    # ------------------------------------------------------------------
    # convenience
    # ------------------------------------------------------------------
    def monte_carlo(self, simulations: int = 500, playoff_spots: int = 8) -> list[dict[str, Any]]:
        """Project the rest of the season from the current power ratings.

        Uses a private RNG so projections never disturb the career's saved
        stream.  Each simulated season also plays a projected bracket, so the
        title probability reflects the postseason, not just the top record.
        """
        if simulations <= 0:
            raise ValueError("simulations must be positive")
        remaining = self.schedule[self.game_index :]
        title_counts = {name: 0 for name in self.teams}
        win_totals = {name: 0 for name in self.teams}
        diff_totals = {name: 0 for name in self.teams}
        playoff_counts = {name: 0 for name in self.teams}
        base_records = copy.deepcopy(self.records)
        base_power = dict(self.power)
        stream = random.Random(f"montecarlo:{self.season}:{self.game_index}:{simulations}")
        model = self.model()
        derived = self._derived_teams()

        def update_power(power: dict[str, float], home: str, away: str, hp: int, ap: int) -> None:
            home_power = power.get(home, ELO_BASE)
            away_power = power.get(away, ELO_BASE)
            expected = 1.0 / (1.0 + 10 ** ((away_power - home_power - ELO_HOME) / 400.0))
            margin = abs(hp - ap)
            delta = ELO_K * ((margin + 3.0) ** 0.8 / 7.5) * ((1.0 if hp > ap else 0.0) - expected)
            power[home] = home_power + delta
            power[away] = away_power - delta

        def projected_bracket(records: dict[str, dict[str, Any]], power: dict[str, float]) -> str | None:
            conferences = sorted({self.teams[name].conference or "League" for name in self.teams})
            bracket: list[list[str]] = []
            for conference in conferences:
                rows = [
                    name
                    for name in self.teams
                    if (self.teams[name].conference or "League") == conference
                ]
                rows.sort(
                    key=lambda name: (
                        -(records[name]["wins"] / max(1, records[name]["wins"] + records[name]["losses"])),
                        -(records[name]["points_for"] - records[name]["points_against"]),
                        name,
                    )
                )
                bracket.append(rows[:playoff_spots])
            if len(bracket) < 2:
                return None

            def series_winner(a: str, b: str) -> str:
                edge = clamp((power.get(a, ELO_BASE) - power.get(b, ELO_BASE)) / 120.0, -2.5, 2.5)
                probability = 1.0 / (1.0 + math.exp(-edge))
                return a if stream.random() < probability else b

            finalists: list[str] = []
            for seeds in bracket:
                current = list(seeds)
                while len(current) > 1:
                    current = [
                        series_winner(current[index], current[index + 1])
                        for index in range(0, len(current), 2)
                    ]
                if current:
                    finalists.append(current[0])
            if len(finalists) < 2:
                return finalists[0] if finalists else None
            return series_winner(finalists[0], finalists[1])

        sims = GameSimulator(model, rng=stream, ruleset="nba")
        for _ in range(simulations):
            records = copy.deepcopy(base_records)
            power = dict(base_power)
            for fixture in remaining:
                game = sims.simulate(fixture.home, fixture.away)
                hp, ap = game.home_points, game.away_points
                for team_name, scored, allowed in ((fixture.home, hp, ap), (fixture.away, ap, hp)):
                    row = records[team_name]
                    row["points_for"] += scored
                    row["points_against"] += allowed
                    if scored > allowed:
                        row["wins"] += 1
                    else:
                        row["losses"] += 1
                update_power(power, fixture.home, fixture.away, hp, ap)
            for team_name in self.teams:
                win_totals[team_name] += records[team_name]["wins"]
                diff_totals[team_name] += records[team_name]["points_for"] - records[team_name]["points_against"]
            for conference in sorted({self.teams[name].conference or "League" for name in self.teams}):
                rows = [
                    name for name in self.teams
                    if (self.teams[name].conference or "League") == conference
                ]
                rows.sort(
                    key=lambda name: (
                        -(records[name]["wins"] / max(1, records[name]["wins"] + records[name]["losses"])),
                        -(records[name]["points_for"] - records[name]["points_against"]),
                        name,
                    )
                )
                for name in rows[:playoff_spots]:
                    playoff_counts[name] += 1
            champion = projected_bracket(records, power)
            if champion:
                title_counts[champion] += 1
        rows = []
        for team_name in self.teams:
            rows.append(
                {
                    "team": team_name,
                    "average_wins": round(win_totals[team_name] / simulations, 2),
                    "average_point_diff": round(diff_totals[team_name] / simulations, 2),
                    "playoff_probability": round(playoff_counts[team_name] / simulations, 3),
                    "title_probability": round(title_counts[team_name] / simulations, 3),
                }
            )
        rows.sort(key=lambda row: (-row["average_wins"], row["team"]))
        return rows
