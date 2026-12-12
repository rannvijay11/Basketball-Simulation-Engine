from __future__ import annotations

import random
from collections import Counter
from dataclasses import dataclass
from typing import Any, Sequence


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


def generate_nba_schedule(teams: Sequence[Any], season: int = 2026) -> list[Fixture]:
    """Build an 82-game NBA-style schedule.

    The real CBA matrix is approximated exactly enough for a simulation:
    4 games against division rivals, 4 or 3 against the rest of the
    conference (six fours and four threes), and 2 against the other
    conference.  Falls back to a double round robin when the supplied teams
    do not carry conference/division metadata.
    """
    names = [team.name for team in teams]
    if len(names) < 2:
        raise ValueError("at least two teams are needed")
    if len(set(names)) != len(names):
        raise ValueError("team names must be unique")

    by_conference: dict[str, list[Any]] = {}
    for team in teams:
        by_conference.setdefault(str(getattr(team, "conference", "") or "League"), []).append(team)

    has_alignment = len(by_conference) >= 2 and all(
        str(getattr(team, "division", "") or "")
        for team in teams
    )
    if len(names) != 30 or not has_alignment:
        return generate_fixtures(names, double=True)

    counts: Counter[tuple[str, str]] = Counter()

    def add_pair(a: str, b: str, games: int) -> None:
        if a == b:
            return
        counts[tuple(sorted((a, b)))] = games

    for conference, members in by_conference.items():
        divisions: dict[str, list[Any]] = {}
        for team in members:
            divisions.setdefault(team.division, []).append(team)
        for division in divisions.values():
            for i, a in enumerate(division):
                for b in division[i + 1:]:
                    add_pair(a.name, b.name, 4)
        division_names = sorted(divisions)
        for i, left_name in enumerate(division_names):
            for right_name in division_names[i + 1:]:
                left = divisions[left_name]
                right = divisions[right_name]
                # A 3-regular bipartite graph on 5+5: each team gets three
                # four-game opponents and two three-game opponents.  Rotate
                # the pattern by season so the matrix changes yearly.
                offset = season % 5
                for li, left_team in enumerate(left):
                    for ri, right_team in enumerate(right):
                        four = ((ri - li - offset) % 5) in {0, 1, 2}
                        add_pair(left_team.name, right_team.name, 4 if four else 3)

    conferences = sorted(by_conference)
    for i, left_name in enumerate(conferences):
        for right_name in conferences[i + 1:]:
            for left_team in by_conference[left_name]:
                for right_team in by_conference[right_name]:
                    add_pair(left_team.name, right_team.name, 2)

    games: list[Fixture] = []
    for (a, b), total in sorted(counts.items()):
        if total == 4:
            home_plan = [a, b, a, b]
        elif total == 3:
            first_home = (names.index(a) + names.index(b) + season) % 2 == 0
            home_plan = [a, b, a] if first_home else [b, a, b]
        else:
            home_plan = [a, b]
        for home in home_plan:
            away = b if home == a else a
            games.append(Fixture(home=home, away=away))

    # Spread games into pseudo-rounds so no team plays twice on a date.
    rng = random.Random(f"schedule:{season}:{len(names)}")
    rng.shuffle(games)
    rounds: list[list[Fixture]] = []
    remaining = games
    while remaining:
        used: set[str] = set()
        current: list[Fixture] = []
        deferred: list[Fixture] = []
        for game in remaining:
            if game.home in used or game.away in used:
                deferred.append(game)
            else:
                current.append(game)
                used.add(game.home)
                used.add(game.away)
        if not current:
            current = [deferred.pop(0)]
        rounds.append(current)
        remaining = deferred
    return [
        Fixture(home=game.home, away=game.away, matchday=index + 1)
        for index, round_games in enumerate(rounds)
        for game in round_games
    ]
