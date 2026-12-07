from __future__ import annotations

import random
import zlib

from .models import Player, Team

SAMPLE_TEAMS: list[Team] = [
    Team("Metro Hawks", offense=118.5, defense=110.5, pace=101.0),
    Team("Harbor Kings", offense=116.0, defense=111.5, pace=99.0),
    Team("Summit Bulls", offense=114.0, defense=112.5, pace=98.5),
    Team("Capital Raptors", offense=113.0, defense=113.0, pace=100.5),
    Team("Lakeside Suns", offense=111.5, defense=114.0, pace=102.0),
    Team("Bay Warriors", offense=110.0, defense=115.5, pace=97.5),
    Team("Desert Wolves", offense=108.5, defense=116.5, pace=98.0),
    Team("North Stars", offense=106.5, defense=118.0, pace=96.5),
]

FIRST = ["Jalen","Marcus","Ty","Noah","Leo","Andre","Caleb","Miles","Darius","Victor","Isaiah","Owen","Mateo","Riley","Kobe","Jordan","Shawn","Devon"]
LAST = ["Carter","Reed","Hayes","Walker","Morgan","Brooks","Price","Bennett","Flores","Parker","Hill","Young","Cook","Ross","Ward","Diaz"]


def build_sample_teams() -> list[Team]:
    teams: list[Team] = []
    for t in SAMPLE_TEAMS:
        rng = random.Random(zlib.crc32(t.name.encode()))
        teams.append(Team(name=t.name, offense=t.offense, defense=t.defense, pace=t.pace, players=_make_roster(rng)))
    return teams


def _make_roster(rng: random.Random) -> list[Player]:
    positions = ["PG", "SG", "SF", "PF", "C", "PG", "SG", "SF", "PF", "C"]
    used: set[str] = set()
    roster: list[Player] = []
    for pos in positions:
        name = _name(rng, used)
        base = 1.05 if roster.__len__() < 5 else 0.9
        roster.append(Player(
            name=name,
            position=pos,
            offense=round(rng.uniform(0.85, 1.2) * base, 3),
            defense=round(rng.uniform(0.85, 1.2) * base, 3),
            shooting=round(rng.uniform(0.8, 1.25) * base, 3),
            rebounding=round(rng.uniform(0.75, 1.2) * (1.1 if pos in {"PF","C"} else 0.95), 3),
            playmaking=round(rng.uniform(0.75, 1.25) * (1.1 if pos in {"PG","SG"} else 0.9), 3),
            stamina=round(rng.uniform(0.85, 1.2), 3),
            form=round(rng.uniform(0.95, 1.05), 3),
            fitness=round(rng.uniform(0.92, 1.0), 3),
        ))
    return roster


def _name(rng: random.Random, used: set[str]) -> str:
    for _ in range(100):
        n = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
        if n not in used:
            used.add(n)
            return n
    n = f"Player {len(used)+1}"
    used.add(n)
    return n
