"""Simulation settings and rulesets.

The model is intentionally simple and dependency-free: possessions/pace drive
scoring, with Gaussian noise around team offensive/defensive strength.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Ruleset:
    name: str
    label: str
    quarters: int = 4
    quarter_minutes: int = 12
    overtime_minutes: int = 5
    foul_limit: int = 6
    team_fouls_bonus: int = 5
    default_pace: float = 99.5
    default_off_rating: float = 114.5
    default_def_rating: float = 114.5
    home_court_points: float = 2.5
    score_std_dev: float = 11.5
    min_points: int = 70
    max_points: int = 170
    three_point_weight: float = 0.42
    # Slightly different scoring environments by ruleset.
    pace_scale: float = 1.0
    scoring_scale: float = 1.0

    @property
    def regulation_minutes(self) -> int:
        return self.quarters * self.quarter_minutes


RULESETS: dict[str, Ruleset] = {
    "nba": Ruleset(
        name="nba",
        label="NBA",
        quarter_minutes=12,
        overtime_minutes=5,
        foul_limit=6,
        team_fouls_bonus=5,
        default_pace=99.5,
        default_off_rating=114.5,
        default_def_rating=114.5,
        home_court_points=2.8,
        score_std_dev=11.5,
        min_points=70,
        max_points=175,
        three_point_weight=0.42,
        pace_scale=1.0,
        scoring_scale=1.0,
    ),
    "fiba": Ruleset(
        name="fiba",
        label="FIBA",
        quarter_minutes=10,
        overtime_minutes=5,
        foul_limit=5,
        team_fouls_bonus=5,
        default_pace=95.0,
        default_off_rating=108.5,
        default_def_rating=108.5,
        home_court_points=2.2,
        score_std_dev=10.5,
        min_points=55,
        max_points=130,
        three_point_weight=0.38,
        pace_scale=0.95,
        scoring_scale=0.94,
    ),
    "euroleague": Ruleset(
        name="euroleague",
        label="EuroLeague",
        quarter_minutes=10,
        overtime_minutes=5,
        foul_limit=5,
        team_fouls_bonus=5,
        default_pace=93.5,
        default_off_rating=112.0,
        default_def_rating=112.0,
        home_court_points=3.0,
        score_std_dev=10.0,
        min_points=55,
        max_points=125,
        three_point_weight=0.39,
        pace_scale=0.94,
        scoring_scale=0.95,
    ),
}

DEFAULT_RULESET = "nba"


def get_ruleset(name: str | None) -> Ruleset:
    key = (name or DEFAULT_RULESET).strip().lower()
    aliases = {
        "nba": "nba",
        "fiba": "fiba",
        "euro": "euroleague",
        "euroleague": "euroleague",
        "euroleague_basketball": "euroleague",
    }
    key = aliases.get(key, key)
    if key not in RULESETS:
        raise ValueError(f"unknown ruleset {name!r}. Choose from: {', '.join(RULESETS)}")
    return RULESETS[key]


# Backward-compatible defaults (NBA).
_nba = RULESETS["nba"]
DEFAULT_PACE = _nba.default_pace
DEFAULT_OFF_RATING = _nba.default_off_rating
DEFAULT_DEF_RATING = _nba.default_def_rating
DEFAULT_HOME_COURT_POINTS = _nba.home_court_points
SCORE_STD_DEV = _nba.score_std_dev
MIN_POINTS = _nba.min_points
MAX_POINTS = _nba.max_points
REGULATION_MINUTES = _nba.regulation_minutes
OVERTIME_MINUTES = _nba.overtime_minutes
PLAYBYPLAY_SCORE_CALIBRATION = 0.995
