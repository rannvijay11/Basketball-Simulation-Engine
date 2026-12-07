from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class Fixture:
    home: str
    away: str
    matchday: int = 0


def generate_fixtures(teams: Sequence[str], double: bool = True) -> list[Fixture]:
    names = list(teams)
    if len(names) < 2:
        raise ValueError("at least two teams are needed")
    if len(set(names)) != len(names):
        raise ValueError("team names must be unique")

    bye = "__BYE__"
    if len(names) % 2:
        names.append(bye)

    n = len(names)
    rounds = n - 1
    rotation = names[:]
    fixtures: list[Fixture] = []
    for round_index in range(rounds):
        for i in range(n // 2):
            a = rotation[i]
            b = rotation[n - 1 - i]
            if a == bye or b == bye:
                continue
            if round_index % 2 == 0:
                home, away = a, b
            else:
                home, away = b, a
            fixtures.append(Fixture(home=home, away=away, matchday=round_index + 1))
        rotation = [rotation[0], rotation[-1]] + rotation[1:-1]

    if double:
        fixtures.extend([Fixture(home=f.away, away=f.home, matchday=f.matchday + rounds) for f in fixtures])
    return fixtures
