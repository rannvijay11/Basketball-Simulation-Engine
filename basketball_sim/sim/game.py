from __future__ import annotations

import random
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from ..config import Ruleset, get_ruleset
from ..data.models import GameResult
from ..ratings.models import GameModel
from ..utils.rng import make_rng


@dataclass
class GameForecast:
    home: str
    away: str
    home_win: float
    away_win: float
    expected_home_points: float
    expected_away_points: float
    expected_spread: float
    expected_total: float
    top_scorelines: list[tuple[str, float]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "home": self.home,
            "away": self.away,
            "home_win": self.home_win,
            "away_win": self.away_win,
            "expected_home_points": self.expected_home_points,
            "expected_away_points": self.expected_away_points,
            "expected_spread": self.expected_spread,
            "expected_total": self.expected_total,
            "top_scorelines": [{"score": s, "probability": p} for s, p in self.top_scorelines],
        }


@dataclass
class SimulationSummary:
    n: int
    home_wins: int
    away_wins: int
    home_points: int
    away_points: int
    scorelines: Counter[str] = field(default_factory=Counter)

    @property
    def home_win_probability(self) -> float:
        return self.home_wins / self.n if self.n else 0.0

    @property
    def away_win_probability(self) -> float:
        return self.away_wins / self.n if self.n else 0.0

    @property
    def average_home_points(self) -> float:
        return self.home_points / self.n if self.n else 0.0

    @property
    def average_away_points(self) -> float:
        return self.away_points / self.n if self.n else 0.0

    def as_dict(self) -> dict[str, Any]:
        return {
            "simulations": self.n,
            "home_win": self.home_win_probability,
            "away_win": self.away_win_probability,
            "average_home_points": self.average_home_points,
            "average_away_points": self.average_away_points,
            "top_scorelines": [{"score": s, "count": c} for s, c in self.scorelines.most_common(8)],
        }


class GameSimulator:
    def __init__(self, model: GameModel, rng: random.Random | None = None, ruleset: Ruleset | str | None = None) -> None:
        self.model = model
        self.rng = rng or make_rng()
        self.ruleset = ruleset if isinstance(ruleset, Ruleset) else get_ruleset(ruleset or model.ruleset_name)

    def expected_points(self, home: str, away: str, neutral: bool = False) -> tuple[float, float]:
        home_exp, away_exp = self.model.expected_points(home, away, neutral=neutral)
        # Apply ruleset scoring environment.
        return home_exp * self.ruleset.scoring_scale, away_exp * self.ruleset.scoring_scale

    def sample_score(self, home: str, away: str, neutral: bool = False) -> tuple[int, int, int]:
        exp_home, exp_away = self.expected_points(home, away, neutral=neutral)
        home_points = self._sample_points(exp_home)
        away_points = self._sample_points(exp_away)
        overtime = 0
        while home_points == away_points:
            overtime += 1
            ot_scale = self.ruleset.overtime_minutes / max(1, self.ruleset.regulation_minutes)
            home_points += max(0, int(round(self.rng.gauss(exp_home * ot_scale, self.ruleset.score_std_dev * 0.35))))
            away_points += max(0, int(round(self.rng.gauss(exp_away * ot_scale, self.ruleset.score_std_dev * 0.35))))
            if overtime > 10:
                home_points += 1
        return home_points, away_points, overtime

    def _sample_points(self, expected: float) -> int:
        value = int(round(self.rng.gauss(expected, self.ruleset.score_std_dev)))
        return max(self.ruleset.min_points, min(self.ruleset.max_points, value))

    def simulate(self, home: str, away: str, neutral: bool = False) -> GameResult:
        home_points, away_points, overtime = self.sample_score(home, away, neutral=neutral)
        return GameResult(home=home, away=away, home_points=home_points, away_points=away_points, overtime_periods=overtime)

    def simulate_many(self, home: str, away: str, n: int, neutral: bool = False) -> SimulationSummary:
        if n <= 0:
            raise ValueError("n must be positive")
        home_wins = away_wins = home_points = away_points = 0
        scorelines: Counter[str] = Counter()
        for _ in range(n):
            hp, ap, _ = self.sample_score(home, away, neutral=neutral)
            home_points += hp
            away_points += ap
            if hp > ap:
                home_wins += 1
            else:
                away_wins += 1
            scorelines[f"{hp}-{ap}"] += 1
        return SimulationSummary(n=n, home_wins=home_wins, away_wins=away_wins, home_points=home_points, away_points=away_points, scorelines=scorelines)

    def forecast(self, home: str, away: str, neutral: bool = False, samples: int = 5000) -> GameForecast:
        summary = self.simulate_many(home, away, samples, neutral=neutral)
        exp_home, exp_away = self.expected_points(home, away, neutral=neutral)
        top = [(s, c / summary.n) for s, c in summary.scorelines.most_common(8)]
        return GameForecast(
            home=home,
            away=away,
            home_win=summary.home_win_probability,
            away_win=summary.away_win_probability,
            expected_home_points=exp_home,
            expected_away_points=exp_away,
            expected_spread=exp_home - exp_away,
            expected_total=exp_home + exp_away,
            top_scorelines=top,
        )
