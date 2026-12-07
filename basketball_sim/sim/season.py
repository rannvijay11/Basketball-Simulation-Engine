from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Any, Callable, Sequence

from ..data.models import GameResult, TableRow, Team
from ..fixtures import Fixture, generate_fixtures
from ..ratings.models import GameModel
from ..utils.rng import make_rng
from .game import GameSimulator


@dataclass
class SeasonResult:
    table: list[TableRow]
    results: list[GameResult]
    fixtures: list[Fixture]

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
    ) -> None:
        if len(teams) < 2:
            raise ValueError("at least two teams are needed")
        self.model = model
        self.rng = rng or make_rng()
        if teams and isinstance(teams[0], Team):
            self.team_objects = list(teams)  # type: ignore[arg-type]
            self.teams = [t.name for t in self.team_objects]
        else:
            self.teams = list(teams)  # type: ignore[arg-type]
            self.team_objects = [Team(name=n) for n in self.teams]
        self.fixtures = list(fixtures) if fixtures is not None else generate_fixtures(self.teams, double=double)
        self.game_sim = GameSimulator(model, rng=self.rng)

    def simulate(self, include_results: bool = True) -> SeasonResult:
        table = LeagueTable(self.teams)
        results: list[GameResult] = []
        for fixture in self.fixtures:
            result = self.game_sim.simulate(fixture.home, fixture.away)
            table.record(result)
            if include_results:
                results.append(result)
        return SeasonResult(table=table.sorted_rows(), results=results, fixtures=self.fixtures)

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
