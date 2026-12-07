from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, Iterable

from .models import Match, Player, Team


def load_teams_csv(path: str | Path, players_path: str | Path | None = None) -> list[Team]:
    teams: list[Team] = []
    with Path(path).open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"{path} is empty")
        for row in reader:
            name = _value(row, ("name", "team"))
            if not name:
                raise ValueError(f"missing team name in row: {row}")
            teams.append(
                Team(
                    name=name.strip(),
                    offense=_float(row, ("offense", "off_rating", "ortg"), 114.5),
                    defense=_float(row, ("defense", "def_rating", "drtg"), 114.5),
                    pace=_float(row, ("pace",), 99.5),
                )
            )
    if players_path:
        squads = load_players_csv(players_path)
        by_name = {t.name: t for t in teams}
        for name, players in squads.items():
            if name in by_name:
                by_name[name].players = players
    return teams


def load_players_csv(path: str | Path) -> dict[str, list[Player]]:
    squads: dict[str, list[Player]] = {}
    with Path(path).open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"{path} is empty")
        for i, row in enumerate(reader, start=2):
            team = _value(row, ("team", "team_name"))
            name = _value(row, ("name", "player"))
            if not team or not name:
                raise ValueError(f"{path}:{i}: missing team or player name")
            pos = (_value(row, ("position", "pos")) or "SF").strip().upper()
            if pos not in {"PG","SG","SF","PF","C"}:
                raise ValueError(f"{path}:{i}: invalid position {pos!r}")
            squads.setdefault(team.strip(), []).append(Player(
                name=name.strip(),
                position=pos,
                offense=_float(row, ("offense","off"), 1.0),
                defense=_float(row, ("defense","def"), 1.0),
                shooting=_float(row, ("shooting","shot"), 1.0),
                rebounding=_float(row, ("rebounding","reb"), 1.0),
                playmaking=_float(row, ("playmaking","play","ast"), 1.0),
                stamina=_float(row, ("stamina","sta"), 1.0),
                form=_float(row, ("form",), 1.0),
                fitness=_float(row, ("fitness","fit"), 1.0),
                injured=_bool(row, ("injured","injury")),
                minutes=int(_float(row, ("minutes","mins"), 0.0)),
            ))
    return squads


def load_matches_csv(path: str | Path) -> list[Match]:
    matches: list[Match] = []
    with Path(path).open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"{path} is empty")
        for row in reader:
            home = _value(row, ("home","home_team"))
            away = _value(row, ("away","away_team"))
            hp = _value(row, ("home_points","home_score","hp"))
            ap = _value(row, ("away_points","away_score","ap"))
            if not home or not away or hp is None or ap is None:
                raise ValueError(f"incomplete match row: {row}")
            matches.append(Match(home=home.strip(), away=away.strip(), home_points=int(float(hp)), away_points=int(float(ap)), date=_value(row, ("date",)), neutral=_bool(row, ("neutral",))))
    return matches


def load_league(directory: str | Path) -> tuple[list[Team], list[Match]]:
    root = Path(directory)
    teams_path = root / "teams.csv"
    if not teams_path.exists():
        raise FileNotFoundError(f"{teams_path} does not exist")
    players_path = root / "players.csv"
    teams = load_teams_csv(teams_path, players_path if players_path.exists() else None)
    matches_path = root / "matches.csv"
    matches = load_matches_csv(matches_path) if matches_path.exists() else []
    return teams, matches


def _value(row: dict[str, Any], names: Iterable[str]) -> str | None:
    for name in names:
        if name in row and row[name] is not None and str(row[name]).strip() != "":
            return str(row[name])
    return None


def _float(row: dict[str, Any], names: Iterable[str], default: float) -> float:
    v = _value(row, names)
    if v is None:
        return default
    return float(v)


def _bool(row: dict[str, Any], names: Iterable[str]) -> bool:
    v = _value(row, names)
    if v is None:
        return False
    return v.strip().lower() in {"1","true","yes","y"}
