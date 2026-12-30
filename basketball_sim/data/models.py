from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

POSITIONS = ("PG", "SG", "SF", "PF", "C")


@dataclass
class Player:
    name: str
    position: str = "SF"
    offense: float = 1.0
    defense: float = 1.0
    shooting: float = 1.0
    rebounding: float = 1.0
    playmaking: float = 1.0
    stamina: float = 1.0
    form: float = 1.0
    fitness: float = 1.0
    injured: bool = False
    minutes: int = 0
    # Optional real-player metadata used by data packs and career mode.
    player_id: str = ""
    age: int = 0
    jersey: str = ""
    college: str = ""
    country: str = ""
    games_played: int = 0
    minutes_per_game: float = 0.0
    points_per_game: float = 0.0
    rebounds_per_game: float = 0.0
    assists_per_game: float = 0.0
    steals_per_game: float = 0.0
    blocks_per_game: float = 0.0
    turnovers_per_game: float = 0.0
    fg_pct: float = 0.0
    tp_pct: float = 0.0
    ft_pct: float = 0.0
    salary: int = 0
    contract_years: int = 1
    potential: float = 1.0
    peak_age: int = 27
    injury_games: int = 0
    draft_year: int = 0
    personality: str = ""

    def __post_init__(self) -> None:
        self.position = self.position.upper().strip()
        if self.position not in POSITIONS:
            raise ValueError(f"position must be one of {POSITIONS}, got {self.position!r}")
        for label, value in {
            "offense": self.offense,
            "defense": self.defense,
            "shooting": self.shooting,
            "rebounding": self.rebounding,
            "playmaking": self.playmaking,
            "stamina": self.stamina,
            "form": self.form,
            "fitness": self.fitness,
        }.items():
            if value <= 0:
                raise ValueError(f"{label} must be positive")
        if not 0.5 <= self.form <= 1.5:
            raise ValueError("form must be between 0.5 and 1.5")
        if not 0.5 <= self.fitness <= 1.2:
            raise ValueError("fitness must be between 0.5 and 1.2")
        if self.minutes < 0:
            raise ValueError("minutes cannot be negative")

    @property
    def available(self) -> bool:
        return not self.injured and self.fitness >= 0.6

    @property
    def overall(self) -> float:
        base = (
            0.38 * self.offense
            + 0.22 * self.shooting
            + 0.18 * self.playmaking
            + 0.12 * self.defense
            + 0.10 * self.rebounding
        )
        return base * (0.75 + 0.25 * self.form) * (0.75 + 0.25 * min(self.fitness, 1.0))

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "position": self.position,
            "offense": self.offense,
            "defense": self.defense,
            "shooting": self.shooting,
            "rebounding": self.rebounding,
            "playmaking": self.playmaking,
            "stamina": self.stamina,
            "form": self.form,
            "fitness": self.fitness,
            "injured": self.injured,
            "minutes": self.minutes,
            "player_id": self.player_id,
            "age": self.age,
            "jersey": self.jersey,
            "college": self.college,
            "country": self.country,
            "games_played": self.games_played,
            "minutes_per_game": self.minutes_per_game,
            "points_per_game": self.points_per_game,
            "rebounds_per_game": self.rebounds_per_game,
            "assists_per_game": self.assists_per_game,
            "steals_per_game": self.steals_per_game,
            "blocks_per_game": self.blocks_per_game,
            "turnovers_per_game": self.turnovers_per_game,
            "fg_pct": self.fg_pct,
            "tp_pct": self.tp_pct,
            "ft_pct": self.ft_pct,
            "salary": self.salary,
            "contract_years": self.contract_years,
            "potential": self.potential,
            "peak_age": self.peak_age,
            "injury_games": self.injury_games,
            "draft_year": self.draft_year,
            "personality": self.personality,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Player":
        return cls(
            name=str(data["name"]),
            position=str(data.get("position", "SF")),
            offense=float(data.get("offense", 1.0)),
            defense=float(data.get("defense", 1.0)),
            shooting=float(data.get("shooting", 1.0)),
            rebounding=float(data.get("rebounding", 1.0)),
            playmaking=float(data.get("playmaking", 1.0)),
            stamina=float(data.get("stamina", 1.0)),
            form=float(data.get("form", 1.0)),
            fitness=float(data.get("fitness", 1.0)),
            injured=bool(data.get("injured", False)),
            minutes=int(data.get("minutes", 0)),
            player_id=str(data.get("player_id", "")),
            age=int(data.get("age", 0) or 0),
            jersey=str(data.get("jersey", "")),
            college=str(data.get("college", "")),
            country=str(data.get("country", "")),
            games_played=int(data.get("games_played", 0) or 0),
            minutes_per_game=float(data.get("minutes_per_game", 0.0) or 0.0),
            points_per_game=float(data.get("points_per_game", 0.0) or 0.0),
            rebounds_per_game=float(data.get("rebounds_per_game", 0.0) or 0.0),
            assists_per_game=float(data.get("assists_per_game", 0.0) or 0.0),
            steals_per_game=float(data.get("steals_per_game", 0.0) or 0.0),
            blocks_per_game=float(data.get("blocks_per_game", 0.0) or 0.0),
            turnovers_per_game=float(data.get("turnovers_per_game", 0.0) or 0.0),
            fg_pct=float(data.get("fg_pct", 0.0) or 0.0),
            tp_pct=float(data.get("tp_pct", 0.0) or 0.0),
            ft_pct=float(data.get("ft_pct", 0.0) or 0.0),
            salary=int(data.get("salary", 0) or 0),
            contract_years=int(data.get("contract_years", 1) or 1),
            potential=float(data.get("potential", 1.0) or 1.0),
            peak_age=int(data.get("peak_age", 27) or 27),
            injury_games=int(data.get("injury_games", 0) or 0),
            draft_year=int(data.get("draft_year", 0) or 0),
            personality=str(data.get("personality", "")),
        )


@dataclass
class Team:
    """Team strength profile.

    offense/defense are points-per-100-possessions style ratings.
    pace is possessions per game.
    """

    name: str
    offense: float = 114.5
    defense: float = 114.5
    pace: float = 99.5
    players: list[Player] = field(default_factory=list)
    team_id: str = ""
    abbreviation: str = ""
    city: str = ""
    conference: str = ""
    division: str = ""
    color: str = ""
    logo: str = ""
    wins: int = 0
    losses: int = 0
    personality: str = ""
    offense_style: str = ""
    defense_style: str = ""

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("team name cannot be empty")
        if self.offense <= 0 or self.defense <= 0 or self.pace <= 0:
            raise ValueError("offense, defense and pace must be positive")

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "offense": self.offense,
            "defense": self.defense,
            "pace": self.pace,
            "players": [p.as_dict() for p in self.players],
            "team_id": self.team_id,
            "abbreviation": self.abbreviation,
            "city": self.city,
            "conference": self.conference,
            "division": self.division,
            "color": self.color,
            "logo": self.logo,
            "wins": self.wins,
            "losses": self.losses,
            "personality": self.personality,
            "offense_style": self.offense_style,
            "defense_style": self.defense_style,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Team":
        return cls(
            name=str(data["name"]),
            offense=float(data.get("offense", 114.5)),
            defense=float(data.get("defense", 114.5)),
            pace=float(data.get("pace", 99.5)),
            players=[Player.from_dict(p) for p in data.get("players", [])],
            team_id=str(data.get("team_id", "")),
            abbreviation=str(data.get("abbreviation", "")),
            city=str(data.get("city", "")),
            conference=str(data.get("conference", "")),
            division=str(data.get("division", "")),
            color=str(data.get("color", "")),
            logo=str(data.get("logo", "")),
            wins=int(data.get("wins", 0) or 0),
            losses=int(data.get("losses", 0) or 0),
            personality=str(data.get("personality", "")),
            offense_style=str(data.get("offense_style", "")),
            defense_style=str(data.get("defense_style", "")),
        )


@dataclass(frozen=True)
class Match:
    home: str
    away: str
    home_points: int
    away_points: int
    date: str | None = None
    neutral: bool = False

    def __post_init__(self) -> None:
        if self.home_points < 0 or self.away_points < 0:
            raise ValueError("points cannot be negative")


@dataclass(frozen=True)
class Event:
    minute: int
    team: str
    kind: str
    player: str | None = None
    points: int = 0
    detail: str | None = None
    play_id: str | None = None


@dataclass
class GameResult:
    home: str
    away: str
    home_points: int
    away_points: int
    overtime_periods: int = 0
    events: list[Event] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)

    @property
    def total_points(self) -> int:
        return self.home_points + self.away_points

    @property
    def winner(self) -> str:
        return self.home if self.home_points > self.away_points else self.away

    @property
    def scoreline(self) -> str:
        suffix = f" (OT{overtime_periods_suffix(self.overtime_periods)})" if self.overtime_periods else ""
        return f"{self.home_points}-{self.away_points}{suffix}"


def overtime_periods_suffix(periods: int) -> str:
    return "" if periods == 1 else str(periods)


@dataclass
class TableRow:
    team: str
    played: int = 0
    won: int = 0
    lost: int = 0
    points_for: int = 0
    points_against: int = 0
    streak: list[str] = field(default_factory=list)

    @property
    def point_diff(self) -> int:
        return self.points_for - self.points_against

    @property
    def win_pct(self) -> float:
        return self.won / self.played if self.played else 0.0

    def record(self, points_for: int, points_against: int) -> None:
        self.played += 1
        self.points_for += points_for
        self.points_against += points_against
        if points_for > points_against:
            self.won += 1
            self.streak.append("W")
        else:
            self.lost += 1
            self.streak.append("L")
        self.streak = self.streak[-5:]

    def as_dict(self) -> dict[str, Any]:
        return {
            "team": self.team,
            "played": self.played,
            "won": self.won,
            "lost": self.lost,
            "win_pct": round(self.win_pct, 3),
            "points_for": self.points_for,
            "points_against": self.points_against,
            "point_diff": self.point_diff,
            "streak": "".join(self.streak),
        }
