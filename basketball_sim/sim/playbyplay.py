from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any

from ..config import PLAYBYPLAY_SCORE_CALIBRATION
from ..data.models import Event, GameResult, Player, Team
from ..ratings.models import GameModel
from ..utils.rng import make_rng, weighted_choice


@dataclass
class ActivePlayer:
    player: Player
    on_court: bool = False
    minutes: int = 0
    points: int = 0
    rebounds: int = 0
    assists: int = 0
    steals: int = 0
    blocks: int = 0
    turnovers: int = 0
    fouls: int = 0
    fgm: int = 0
    fga: int = 0
    tpm: int = 0
    tpa: int = 0
    ftm: int = 0
    fta: int = 0


class PlayByPlaySimulator:
    """Simple possession-based basketball play-by-play.

    It aims for realistic box-score style stats and a plausible narrative,
    while keeping the total score close to the GameModel expectation.
    """

    def __init__(self, model: GameModel, teams: dict[str, Team], rng: random.Random | None = None) -> None:
        self.model = model
        self.teams = teams
        self.rng = rng or make_rng()

    def simulate(self, home: str, away: str, neutral: bool = False) -> GameResult:
        home_team = self._team(home)
        away_team = self._team(away)
        exp_home, exp_away = self.model.expected_points(home, away, neutral=neutral)
        pace = (home_team.pace + away_team.pace) / 2.0
        possessions = max(85, int(round(pace * PLAYBYPLAY_SCORE_CALIBRATION)))

        hs = self._init_state(home_team)
        as_ = self._init_state(away_team)
        score = {home: 0, away: 0}
        events: list[Event] = [Event(minute=0, team=home, kind="tipoff", detail="Tip-off")]

        # 4 quarters of possessions
        for q in range(1, 5):
            q_poss = possessions // 4 + (1 if q <= possessions % 4 else 0)
            for _ in range(q_poss):
                self._possession(home, away, hs, as_, score, events, q, exp_home, possessions)
                self._possession(away, home, as_, hs, score, events, q, exp_away, possessions)
            minute = q * 12
            label = "End Q1" if q == 1 else "Halftime" if q == 2 else "End Q3" if q == 3 else "End regulation"
            events.append(Event(minute=minute, team=home, kind="period_end", detail=f"{label}: {score[home]}-{score[away]}"))

        # OT if tied
        ot = 0
        while score[home] == score[away] and ot < 6:
            ot += 1
            ot_poss = max(8, int(round((possessions * (5/48)) / 2)))
            for _ in range(ot_poss):
                self._possession(home, away, hs, as_, score, events, 4 + ot, exp_home, possessions)
                self._possession(away, home, as_, hs, score, events, 4 + ot, exp_away, possessions)
            events.append(Event(minute=48 + ot*5, team=home, kind="period_end", detail=f"End OT{'' if ot==1 else ot}: {score[home]}-{score[away]}"))
            if score[home] != score[away]:
                break
        if score[home] == score[away]:
            score[home] += 1  # final fallback

        events.append(Event(minute=48 + ot*5, team=home, kind="final", detail=f"Final: {score[home]}-{score[away]}"))
        events.sort(key=lambda e: (e.minute, 0 if e.kind=="tipoff" else 1))

        stats = {
            "home": self._team_stats(home, hs),
            "away": self._team_stats(away, as_),
            "score_by_period": self._score_by_period(events, home, away),
            "pace_estimate": possessions,
        }
        # flat fields useful for UI
        stats["points"] = {home: score[home], away: score[away]}
        return GameResult(home=home, away=away, home_points=score[home], away_points=score[away], overtime_periods=ot, events=events, stats=stats)

    def _team(self, name: str) -> Team:
        try:
            return self.teams[name]
        except KeyError as exc:
            raise KeyError(f"unknown team {name!r}") from exc

    def _init_state(self, team: Team) -> dict[str, Any]:
        players = [ActivePlayer(p) for p in (team.players or [])]
        for p in players[:5]:
            p.on_court = True
        return {"team": team, "players": players}

    def _on_court(self, state: dict[str, Any]) -> list[ActivePlayer]:
        ps = [p for p in state["players"] if p.on_court]
        if ps:
            return ps
        return state["players"][:5] or []

    def _pick(self, players: list[ActivePlayer], key: str) -> ActivePlayer | None:
        if not players:
            return None
        weights = []
        for p in players:
            val = getattr(p.player, key, 1.0)
            if key == "rebounding" and p.player.position in {"PF","C"}:
                val *= 1.25
            if key == "playmaking" and p.player.position in {"PG","SG"}:
                val *= 1.2
            weights.append(max(0.1, val * (0.8 + 0.2 * p.player.form)))
        return weighted_choice(players, weights, self.rng)

    def _possession(self, off_name: str, def_name: str, off: dict[str, Any], deff: dict[str, Any], score: dict[str,int], events: list[Event], period: int, expected_points: float, possessions: int) -> None:
        minute = min(48 + max(0, period-4)*5, (period-1) * 12 + self.rng.randint(0, 11))
        off_players = self._on_court(off)
        def_players = self._on_court(deff)
        shooter = self._pick(off_players, "shooting")
        assister = self._pick([p for p in off_players if p is not shooter], "playmaking")
        rebounder_d = self._pick(def_players, "rebounding")
        stealer = self._pick(def_players, "defense")
        scorer = shooter.player.name if shooter else None

        # Rough per-possession scoring target.
        target_ppp = expected_points / max(1, possessions)
        three_prob = 0.42
        turnover_prob = 0.13
        foul_prob = 0.18

        if self.rng.random() < turnover_prob:
            if shooter:
                shooter.turnovers += 1
            if stealer and self.rng.random() < 0.5:
                stealer.steals += 1
            events.append(Event(minute=minute, team=off_name, kind="turnover", player=scorer, detail="Turnover"))
            return

        if self.rng.random() < foul_prob:
            # free throws
            if shooter:
                shooter.fta += 2
                made = sum(1 for _ in range(2) if self.rng.random() < 0.76 * min(1.2, shooter.player.shooting))
                shooter.ftm += made
                shooter.points += made
                score[off_name] += made
                if made:
                    events.append(Event(minute=minute, team=off_name, kind="free_throws", player=scorer, points=made, detail=f"{made}/2 FT"))
            return

        if self.rng.random() < three_prob:
            if shooter:
                shooter.tpa += 1
                shooter.fga += 1
                make_prob = 0.35 * min(1.3, shooter.player.shooting) * min(1.2, shooter.player.offense)
                if self.rng.random() < make_prob:
                    shooter.tpm += 1
                    shooter.fgm += 1
                    shooter.points += 3
                    score[off_name] += 3
                    if assister and self.rng.random() < 0.7:
                        assister.assists += 1
                        detail = f"Assist: {assister.player.name}"
                    else:
                        detail = "Three-pointer"
                    events.append(Event(minute=minute, team=off_name, kind="three", player=scorer, points=3, detail=detail))
                    return
            # miss -> rebound
            if rebounder_d:
                rebounder_d.rebounds += 1
            events.append(Event(minute=minute, team=off_name, kind="miss_three", player=scorer, detail="Missed 3PT"))
            return

        # two-point attempt
        if shooter:
            shooter.fga += 1
            make_prob = 0.50 * min(1.3, shooter.player.offense) / max(0.8, 0.95)
            # slight nudge toward target points
            make_prob *= max(0.85, min(1.15, target_ppp / 1.1))
            if self.rng.random() < min(0.75, make_prob):
                shooter.fgm += 1
                shooter.points += 2
                score[off_name] += 2
                if assister and self.rng.random() < 0.55:
                    assister.assists += 1
                    detail = f"Assist: {assister.player.name}"
                else:
                    detail = "Two-pointer"
                events.append(Event(minute=minute, team=off_name, kind="two", player=scorer, points=2, detail=detail))
                return
        if rebounder_d:
            rebounder_d.rebounds += 1
        events.append(Event(minute=minute, team=off_name, kind="miss_two", player=scorer, detail="Missed 2PT"))

    def _team_stats(self, team_name: str, state: dict[str, Any]) -> dict[str, Any]:
        players = []
        totals = {"points":0,"rebounds":0,"assists":0,"steals":0,"blocks":0,"turnovers":0,"fouls":0,"fgm":0,"fga":0,"tpm":0,"tpa":0,"ftm":0,"fta":0}
        for ap in state["players"]:
            row = {
                "name": ap.player.name,
                "position": ap.player.position,
                "points": ap.points,
                "rebounds": ap.rebounds,
                "assists": ap.assists,
                "steals": ap.steals,
                "blocks": ap.blocks,
                "turnovers": ap.turnovers,
                "fouls": ap.fouls,
                "fg": f"{ap.fgm}/{ap.fga}",
                "tp": f"{ap.tpm}/{ap.tpa}",
                "ft": f"{ap.ftm}/{ap.fta}",
            }
            players.append(row)
            for k in ("points","rebounds","assists","steals","blocks","turnovers","fouls","fgm","fga","tpm","tpa","ftm","fta"):
                totals[k] += getattr(ap, k)
        players.sort(key=lambda r: (-r["points"], -r["assists"], -r["rebounds"]))
        return {"team": team_name, "totals": totals, "players": players}

    def _score_by_period(self, events: list[Event], home: str, away: str) -> dict[str, list[int]]:
        # Simplified: not exact by period from events except totals; keep placeholder.
        return {home: [], away: []}
