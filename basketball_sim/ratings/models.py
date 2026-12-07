from __future__ import annotations

from dataclasses import dataclass

from ..config import DEFAULT_DEF_RATING, DEFAULT_HOME_COURT_POINTS, DEFAULT_OFF_RATING, DEFAULT_PACE, Ruleset, get_ruleset


@dataclass
class GameModel:
    """Simple possessions/efficiency model.

    Expected points:
      pace * (team_off / league_avg_off) * (opp_def / league_avg_def) * league_avg_off / 100
    """

    teams: dict[str, object]
    league_pace: float = DEFAULT_PACE
    league_off_rating: float = DEFAULT_OFF_RATING
    league_def_rating: float = DEFAULT_DEF_RATING
    home_court_points: float = DEFAULT_HOME_COURT_POINTS
    ruleset_name: str = "nba"

    @classmethod
    def from_teams(cls, teams: dict[str, object], ruleset: Ruleset | str | None = None) -> "GameModel":
        rs = ruleset if isinstance(ruleset, Ruleset) else get_ruleset(ruleset)
        return cls(
            teams=teams,
            league_pace=rs.default_pace,
            league_off_rating=rs.default_off_rating,
            league_def_rating=rs.default_def_rating,
            home_court_points=rs.home_court_points,
            ruleset_name=rs.name,
        )

    def expected_points(self, home: str, away: str, neutral: bool = False) -> tuple[float, float]:
        home_team = self._team(home)
        away_team = self._team(away)
        pace = ((home_team.pace + away_team.pace) / 2.0) * (self.league_pace / max(1.0, ((getattr(home_team, 'pace', self.league_pace) + getattr(away_team, 'pace', self.league_pace)) / 2.0))) if False else (home_team.pace + away_team.pace) / 2.0
        league_factor = self.league_off_rating / 100.0
        home_exp = pace * (home_team.offense / self.league_off_rating) * (away_team.defense / self.league_def_rating) * league_factor
        away_exp = pace * (away_team.offense / self.league_off_rating) * (home_team.defense / self.league_def_rating) * league_factor
        if not neutral:
            home_exp += self.home_court_points / 2.0
            away_exp -= self.home_court_points / 2.0
        return max(45.0, home_exp), max(45.0, away_exp)

    def _team(self, name: str):
        try:
            return self.teams[name]
        except KeyError as exc:
            raise KeyError(f"unknown team {name!r}") from exc
