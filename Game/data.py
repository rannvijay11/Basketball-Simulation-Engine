"""World loading for the NBA manager career."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from basketball_sim.sim.career import Career
from basketball_sim.utils.rng import make_rng

from .logos import league_logo, team_logo


@dataclass
class WorldPack:
    career: Career
    league_names: dict[str, str]
    league_logos: dict[str, str | None]
    team_logos: dict[str, str | None]


def load_world(
    *,
    pack: str | None = None,
    data_dir: str | Path | None = None,
    season: int | None = None,
    seed: int | None = None,
) -> WorldPack:
    """Load a bundled NBA pack into a private career world."""
    career = Career.from_packs(pack=pack, data_dir=data_dir, season=season, rng=make_rng(seed))
    league_names = {career.league.id: career.league.name}
    league_logos = {career.league.id: league_logo(career.league.id)}
    team_logos = {name: team_logo(name) for name in career.teams}
    return WorldPack(
        career=career,
        league_names=league_names,
        league_logos=league_logos,
        team_logos=team_logos,
    )
