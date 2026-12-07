from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any, Sequence

from ..config import Ruleset, get_ruleset
from ..ratings.models import GameModel
from ..utils.rng import make_rng
from .game import GameSimulator


@dataclass
class SeriesResult:
    home: str
    away: str
    wins_home: int
    wins_away: int
    winner: str
    games: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "home": self.home,
            "away": self.away,
            "wins_home": self.wins_home,
            "wins_away": self.wins_away,
            "winner": self.winner,
            "games": self.games,
        }


class PlayoffSimulator:
    def __init__(self, model: GameModel, rng: random.Random | None = None, ruleset: Ruleset | str | None = None) -> None:
        self.model = model
        self.rng = rng or make_rng()
        self.ruleset = ruleset if isinstance(ruleset, Ruleset) else get_ruleset(ruleset or model.ruleset_name)
        self.game_sim = GameSimulator(model, rng=self.rng, ruleset=self.ruleset)

    def simulate_series(self, higher_seed: str, lower_seed: str, best_of: int = 7) -> SeriesResult:
        if best_of < 1 or best_of % 2 == 0:
            raise ValueError("best_of must be an odd positive integer")
        needed = best_of // 2 + 1
        wins_h = wins_l = 0
        games = []
        home_pattern = [higher_seed, higher_seed, lower_seed, lower_seed, higher_seed, lower_seed, higher_seed]
        for i in range(best_of):
            home = home_pattern[i]
            away = lower_seed if home == higher_seed else higher_seed
            result = self.game_sim.simulate(home, away)
            if result.home_points > result.away_points:
                game_winner = home
            else:
                game_winner = away
            if game_winner == higher_seed:
                wins_h += 1
            else:
                wins_l += 1
            games.append({
                "game": i + 1,
                "home": home,
                "away": away,
                "home_points": result.home_points,
                "away_points": result.away_points,
                "winner": game_winner,
            })
            if wins_h == needed or wins_l == needed:
                break
        winner = higher_seed if wins_h > wins_l else lower_seed
        return SeriesResult(home=higher_seed, away=lower_seed, wins_home=wins_h, wins_away=wins_l, winner=winner, games=games)

    def champion_probabilities(self, seeds: Sequence[str], simulations: int, best_of: int = 7) -> list[dict[str, Any]]:
        if simulations <= 0:
            raise ValueError("simulations must be positive")
        teams = list(seeds)
        counts = {t: 0 for t in teams}
        for _ in range(simulations):
            remaining = list(teams)
            while len(remaining) > 1:
                nxt = []
                for i in range(0, len(remaining), 2):
                    if i + 1 >= len(remaining):
                        nxt.append(remaining[i])
                        continue
                    a, b = remaining[i], remaining[i + 1]
                    series = self.simulate_series(a, b, best_of=best_of)
                    nxt.append(series.winner)
                remaining = nxt
            counts[remaining[0]] += 1
        return [{"team": t, "champion_probability": counts[t] / simulations, "wins": counts[t]} for t in sorted(teams, key=lambda x: counts[x], reverse=True)]
