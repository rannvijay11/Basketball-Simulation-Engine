from __future__ import annotations

import copy
import math
import random
from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

from ..config import Ruleset, get_ruleset
from ..data.models import GameResult, Player, TableRow, Team
from ..fixtures import Fixture, generate_fixtures
from ..ratings.models import GameModel
from ..utils.rng import make_rng
from .game import GameSimulator
from .playbyplay import PlayByPlaySimulator


@dataclass
class PlayerSeasonStats:
    name: str
    team: str
    position: str
    appearances: int = 0
    minutes: int = 0
    points: int = 0
    rebounds: int = 0
    assists: int = 0
    steals: int = 0
    blocks: int = 0
    turnovers: int = 0
    fouls: int = 0
    games_fouled_out: int = 0
    form: float = 1.0
    fitness: float = 1.0

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "team": self.team,
            "position": self.position,
            "appearances": self.appearances,
            "minutes": self.minutes,
            "points": self.points,
            "rebounds": self.rebounds,
            "assists": self.assists,
            "steals": self.steals,
            "blocks": self.blocks,
            "turnovers": self.turnovers,
            "fouls": self.fouls,
            "games_fouled_out": self.games_fouled_out,
            "form": round(self.form, 3),
            "fitness": round(self.fitness, 3),
        }


@dataclass
class SeasonResult:
    table: list[TableRow]
    results: list[GameResult]
    fixtures: list[Fixture]
    player_stats: list[PlayerSeasonStats] = field(default_factory=list)
    teams: list[Team] = field(default_factory=list)

    @property
    def champion(self) -> str:
        return self.table[0].team if self.table else ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "champion": self.champion,
            "table": [r.as_dict() for r in self.table],
            "results": [
                {
                    "home": r.home,
                    "away": r.away,
                    "home_points": r.home_points,
                    "away_points": r.away_points,
                    "overtime_periods": r.overtime_periods,
                }
                for r in self.results
            ],
            "player_stats": [p.as_dict() for p in self.player_stats],
        }


@dataclass
class TeamProjection:
    team: str
    title_probability: float
    playoff_probability: float
    average_wins: float
    average_losses: float
    average_point_diff: float
    average_rank: float
    wins_std: float

    def as_dict(self) -> dict[str, Any]:
        return {
            "team": self.team,
            "title_probability": self.title_probability,
            "playoff_probability": self.playoff_probability,
            "average_wins": self.average_wins,
            "average_losses": self.average_losses,
            "average_point_diff": self.average_point_diff,
            "average_rank": self.average_rank,
            "wins_std": self.wins_std,
        }


class LeagueTable:
    def __init__(self, teams: Sequence[str]) -> None:
        self.rows: dict[str, TableRow] = {t: TableRow(team=t) for t in teams}
        if len(self.rows) != len(teams):
            raise ValueError("team names must be unique")

    def record(self, result: GameResult) -> None:
        self.rows[result.home].record(result.home_points, result.away_points)
        self.rows[result.away].record(result.away_points, result.home_points)

    def sorted_rows(self) -> list[TableRow]:
        return sorted(self.rows.values(), key=lambda r: (-r.win_pct, -r.point_diff, -r.points_for, r.team))


class SeasonSimulator:
    def __init__(
        self,
        model: GameModel,
        teams: Sequence[str] | Sequence[Team],
        *,
        fixtures: Sequence[Fixture] | None = None,
        rng: random.Random | None = None,
        double: bool = True,
        ruleset: Ruleset | str | None = None,
    ) -> None:
        if len(teams) < 2:
            raise ValueError("at least two teams are needed")
        self.model = model
        self.rng = rng or make_rng()
        self.ruleset = ruleset if isinstance(ruleset, Ruleset) else get_ruleset(ruleset or model.ruleset_name)
        if teams and isinstance(teams[0], Team):
            self.team_objects = [copy.deepcopy(t) for t in teams]  # type: ignore[arg-type]
            self.teams = [t.name for t in self.team_objects]
        else:
            self.teams = list(teams)  # type: ignore[arg-type]
            self.team_objects = [Team(name=n) for n in self.teams]
        self.fixtures = list(fixtures) if fixtures is not None else generate_fixtures(self.teams, double=double)
        self.game_sim = GameSimulator(model, rng=self.rng, ruleset=self.ruleset)

    def simulate(self, include_results: bool = True, use_playbyplay: bool = True) -> SeasonResult:
        table = LeagueTable(self.teams)
        results: list[GameResult] = []
        stats_map: dict[tuple[str, str], PlayerSeasonStats] = {}
        team_map = {t.name: t for t in self.team_objects}

        for fixture in self.fixtures:
            if use_playbyplay:
                result = PlayByPlaySimulator(self.model, team_map, rng=self.rng, ruleset=self.ruleset).simulate(fixture.home, fixture.away)
                self._accumulate_player_stats(result, team_map, stats_map)
            else:
                result = self.game_sim.simulate(fixture.home, fixture.away)
            table.record(result)
            if include_results:
                results.append(result)

        player_stats = sorted(stats_map.values(), key=lambda p: (-p.points, -p.assists, -p.rebounds, p.minutes))
        return SeasonResult(table=table.sorted_rows(), results=results, fixtures=self.fixtures, player_stats=player_stats, teams=self.team_objects)

    def _accumulate_player_stats(self, result: GameResult, team_map: dict[str, Team], stats_map: dict[tuple[str, str], PlayerSeasonStats]) -> None:
        for side in ("home", "away"):
            team_name = result.home if side == "home" else result.away
            team = team_map.get(team_name)
            team_stats = result.stats.get(side, {})
            for row in team_stats.get("players", []):
                key = (team_name, row["name"])
                ps = stats_map.get(key)
                if ps is None:
                    ps = PlayerSeasonStats(name=row["name"], team=team_name, position=row.get("position", "SF"))
                    stats_map[key] = ps
                minutes = int(row.get("minutes", 0) or 0)
                points = int(row.get("points", 0) or 0)
                rebounds = int(row.get("rebounds", 0) or 0)
                assists = int(row.get("assists", 0) or 0)
                steals = int(row.get("steals", 0) or 0)
                blocks = int(row.get("blocks", 0) or 0)
                turnovers = int(row.get("turnovers", 0) or 0)
                fouls = int(row.get("fouls", 0) or 0)
                ps.appearances += 1 if minutes > 0 or points + rebounds + assists > 0 else 0
                ps.minutes += minutes
                ps.points += points
                ps.rebounds += rebounds
                ps.assists += assists
                ps.steals += steals
                ps.blocks += blocks
                ps.turnovers += turnovers
                ps.fouls += fouls
                if fouls >= self.ruleset.foul_limit:
                    ps.games_fouled_out += 1

                # Progression: small form/fitness updates after each game.
                if team:
                    player = self._find_player(team, row["name"])
                    if player:
                        game_score = points + 0.7 * assists + 0.6 * rebounds + 0.8 * steals + 0.8 * blocks - 0.7 * turnovers
                        # Normalize around ~15 impact.
                        delta = max(-0.08, min(0.08, (game_score - 15.0) / 300.0))
                        player.form = max(0.7, min(1.3, player.form + delta))
                        fatigue_hit = 0.01 + max(0.0, minutes - 28) * 0.0015
                        player.fitness = max(0.75, min(1.1, player.fitness - fatigue_hit + 0.015))
                        if player.fitness < 0.82 and self.rng.random() < 0.03:
                            player.injured = True
                        elif player.injured and self.rng.random() < 0.35:
                            player.injured = False
                        player.minutes += minutes
                        ps.form = player.form
                        ps.fitness = player.fitness

    def _find_player(self, team: Team, name: str) -> Player | None:
        for p in team.players:
            if p.name == name:
                return p
        return None

    def monte_carlo(
        self,
        simulations: int,
        *,
        playoff_spots: int = 4,
        progress: Callable[[int, int], None] | None = None,
    ) -> list[TeamProjection]:
        if simulations <= 0:
            raise ValueError("simulations must be positive")
        playoff_spots = max(0, min(playoff_spots, len(self.teams)))
        title = {t: 0 for t in self.teams}
        playoffs = {t: 0 for t in self.teams}
        wins_sum = {t: 0 for t in self.teams}
        wins_sq = {t: 0 for t in self.teams}
        losses_sum = {t: 0 for t in self.teams}
        diff_sum = {t: 0 for t in self.teams}
        rank_sum = {t: 0 for t in self.teams}

        for i in range(simulations):
            # Fast projection path (no player progression mutation).
            sim = SeasonSimulator(self.model, self.team_objects, fixtures=self.fixtures, rng=self.rng, double=False, ruleset=self.ruleset)
            # but fixtures already contain double config; avoid regenerating incorrectly
            sim.fixtures = list(self.fixtures)
            sim.teams = list(self.teams)
            table = LeagueTable(self.teams)
            for fixture in self.fixtures:
                table.record(self.game_sim.simulate(fixture.home, fixture.away))
            rows = table.sorted_rows()
            title[rows[0].team] += 1
            for rank, row in enumerate(rows, start=1):
                wins_sum[row.team] += row.won
                wins_sq[row.team] += row.won * row.won
                losses_sum[row.team] += row.lost
                diff_sum[row.team] += row.point_diff
                rank_sum[row.team] += rank
            for row in rows[:playoff_spots]:
                playoffs[row.team] += 1
            if progress and (i == 0 or (i + 1) % max(1, simulations // 10) == 0):
                progress(i + 1, simulations)

        projections: list[TeamProjection] = []
        for team in self.teams:
            avg_wins = wins_sum[team] / simulations
            var = max(wins_sq[team] / simulations - avg_wins * avg_wins, 0.0)
            projections.append(
                TeamProjection(
                    team=team,
                    title_probability=title[team] / simulations,
                    playoff_probability=playoffs[team] / simulations,
                    average_wins=avg_wins,
                    average_losses=losses_sum[team] / simulations,
                    average_point_diff=diff_sum[team] / simulations,
                    average_rank=rank_sum[team] / simulations,
                    wins_std=math.sqrt(var),
                )
            )
        projections.sort(key=lambda p: (-p.average_wins, p.average_rank, p.team))
        return projections
