from __future__ import annotations

import random
from dataclasses import dataclass
from dataclasses import replace
from typing import Any

from ..config import PLAYBYPLAY_SCORE_CALIBRATION, Ruleset, get_ruleset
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

    def fatigue(self) -> float:
        # 1.0 fresh -> lower as minutes pile up relative to stamina.
        stamina = max(0.6, self.player.stamina)
        load = self.minutes / (28 * stamina)
        return max(0.72, 1.0 - 0.18 * load)


class PlayByPlaySimulator:
    """Simple possession-based basketball play-by-play.

    It aims for realistic box-score style stats and a plausible narrative,
    while keeping the total score close to the GameModel expectation.
    """

    def __init__(self, model: GameModel, teams: dict[str, Team], rng: random.Random | None = None, ruleset: Ruleset | str | None = None) -> None:
        self.model = model
        self.teams = teams
        self.rng = rng or make_rng()
        self.ruleset = ruleset if isinstance(ruleset, Ruleset) else get_ruleset(ruleset or model.ruleset_name)

    def simulate(
        self,
        home: str,
        away: str,
        neutral: bool = False,
        preferred_lineups: dict[str, list[str]] | None = None,
    ) -> GameResult:
        home_team = self._team(home)
        away_team = self._team(away)
        exp_home, exp_away = self.model.expected_points(home, away, neutral=neutral)
        exp_home *= self.ruleset.scoring_scale
        exp_away *= self.ruleset.scoring_scale
        pace = ((home_team.pace + away_team.pace) / 2.0) * self.ruleset.pace_scale
        possessions = max(70, int(round(pace * PLAYBYPLAY_SCORE_CALIBRATION)))

        lineups = preferred_lineups or {}
        hs = self._init_state(home_team, lineups.get(home))
        as_ = self._init_state(away_team, lineups.get(away))
        score = {home: 0, away: 0}
        events: list[Event] = [Event(minute=0, team=home, kind="tipoff", detail="Tip-off")]

        total_periods = self.ruleset.quarters
        base_period_poss = possessions // total_periods
        extra = possessions % total_periods
        for q in range(1, total_periods + 1):
            q_poss = base_period_poss + (1 if q <= extra else 0)
            for _ in range(q_poss):
                self._maybe_sub(hs, events, q)
                self._maybe_sub(as_, events, q)
                self._possession(home, away, hs, as_, score, events, q, exp_home, possessions)
                self._possession(away, home, as_, hs, score, events, q, exp_away, possessions)
            self._add_minutes(hs, self.ruleset.quarter_minutes)
            self._add_minutes(as_, self.ruleset.quarter_minutes)
            minute = q * self.ruleset.quarter_minutes
            label = self._period_end_label(q)
            events.append(Event(minute=minute, team=home, kind="period_end", detail=f"{label}: {score[home]}-{score[away]}"))

        ot = 0
        max_ot = 6
        while score[home] == score[away] and ot < max_ot:
            ot += 1
            ot_poss = max(6, int(round(possessions * (self.ruleset.overtime_minutes / max(1, self.ruleset.regulation_minutes)) / 2)))
            for _ in range(ot_poss):
                self._maybe_sub(hs, events, total_periods + ot)
                self._maybe_sub(as_, events, total_periods + ot)
                self._possession(home, away, hs, as_, score, events, total_periods + ot, exp_home, possessions)
                self._possession(away, home, as_, hs, score, events, total_periods + ot, exp_away, possessions)
            self._add_minutes(hs, self.ruleset.overtime_minutes)
            self._add_minutes(as_, self.ruleset.overtime_minutes)
            minute = self.ruleset.regulation_minutes + ot * self.ruleset.overtime_minutes
            events.append(Event(minute=minute, team=home, kind="period_end", detail=f"End OT{'' if ot == 1 else ot}: {score[home]}-{score[away]}"))
            if score[home] != score[away]:
                break
        if score[home] == score[away]:
            score[home] += 1

        final_minute = self.ruleset.regulation_minutes + ot * self.ruleset.overtime_minutes
        events.append(Event(minute=final_minute, team=home, kind="final", detail=f"Final: {score[home]}-{score[away]}"))
        events.sort(key=lambda e: (e.minute, 0 if e.kind == "tipoff" else 1))
        plays: list[dict[str, Any]] = []
        traced: list[Event] = []
        trace_kinds = {"three", "two", "free_throws", "miss_three", "miss_two", "turnover"}
        for event_index, event in enumerate(events):
            if event.kind not in trace_kinds:
                traced.append(event)
                continue
            play = self._build_play_trace(event, event_index, home, away)
            plays.append(play)
            traced.append(replace(event, play_id=play["id"]))
        events = traced

        stats = {
            "home": self._team_stats(home, hs),
            "away": self._team_stats(away, as_),
            "score_by_period": self._score_by_period(events, home, away),
            "pace_estimate": possessions,
            "ruleset": self.ruleset.name,
            "plays": plays,
        }
        stats["points"] = {home: score[home], away: score[away]}
        return GameResult(home=home, away=away, home_points=score[home], away_points=score[away], overtime_periods=ot, events=events, stats=stats)

    def _period_end_label(self, quarter: int) -> str:
        if quarter == 1:
            return "End Q1"
        if quarter == 2:
            return "Halftime"
        if quarter == 3:
            return "End Q3"
        if quarter == self.ruleset.quarters:
            return "End regulation"
        return f"End Q{quarter}"

    def _team(self, name: str) -> Team:
        try:
            return self.teams[name]
        except KeyError as exc:
            raise KeyError(f"unknown team {name!r}") from exc

    def _init_state(self, team: Team, preferred: list[str] | None = None) -> dict[str, Any]:
        roster = list(team.players or [])
        if preferred:
            by_name = {p.name: p for p in roster}
            starters = [by_name[name] for name in preferred if name in by_name and by_name[name].available]
            used = {p.name for p in starters}
            starters.extend(p for p in sorted(roster, key=lambda row: -row.overall) if p.available and p.name not in used)
            roster = starters + [p for p in roster if p not in starters]
        players = [ActivePlayer(p) for p in roster]
        for p in players[:5]:
            p.on_court = True
        return {"team": team, "players": players}

    def _on_court(self, state: dict[str, Any]) -> list[ActivePlayer]:
        ps = [p for p in state["players"] if p.on_court and p.fouls < self.ruleset.foul_limit]
        if ps:
            return ps
        ps = [p for p in state["players"] if p.on_court]
        if ps:
            return ps
        return state["players"][:5] or []

    def _bench(self, state: dict[str, Any]) -> list[ActivePlayer]:
        return [p for p in state["players"] if not p.on_court and p.fouls < self.ruleset.foul_limit]

    def _maybe_sub(self, state: dict[str, Any], events: list[Event], period: int) -> None:
        bench = self._bench(state)
        on_court = self._on_court(state)
        if not bench or not on_court:
            return
        # Substitute tired or foul-trouble players occasionally.
        tired = [p for p in on_court if p.fatigue() < 0.86 or (p.fouls >= self.ruleset.foul_limit - 1 and period <= self.ruleset.quarters)]
        if not tired and self.rng.random() > 0.04:
            return
        out_p = tired[0] if tired else min(on_court, key=lambda p: p.fatigue())
        in_p = max(bench, key=lambda p: (p.player.overall, -p.minutes))
        if in_p is out_p:
            return
        out_p.on_court = False
        in_p.on_court = True
        minute = min(self.ruleset.regulation_minutes + max(0, period - self.ruleset.quarters) * self.ruleset.overtime_minutes,
                     (min(period, self.ruleset.quarters) - 1) * self.ruleset.quarter_minutes + (0 if period <= self.ruleset.quarters else self.ruleset.regulation_minutes) + self.rng.randint(0, self.ruleset.quarter_minutes - 1))
        events.append(Event(minute=max(0, minute), team=state["team"].name, kind="substitution", player=in_p.player.name, detail=f"Sub in for {out_p.player.name}"))

    def _add_minutes(self, state: dict[str, Any], minutes: int) -> None:
        for p in self._on_court(state):
            p.minutes += minutes

    def _pick(self, players: list[ActivePlayer], key: str) -> ActivePlayer | None:
        if not players:
            return None
        weights = []
        for p in players:
            val = getattr(p.player, key, 1.0)
            if key == "rebounding" and p.player.position in {"PF", "C"}:
                val *= 1.25
            if key == "playmaking" and p.player.position in {"PG", "SG"}:
                val *= 1.2
            persona = p.player.personality
            if key == "playmaking" and persona == "Floor general":
                val *= 1.08
            elif key == "shooting" and persona == "Shot creator":
                val *= 1.08
            elif key == "defense" and persona == "3-and-D":
                val *= 1.08
            elif key == "rebounding" and persona in {"Rim runner", "Glass cleaner"}:
                val *= 1.08
            weights.append(max(0.1, val * (0.8 + 0.2 * p.player.form) * p.fatigue()))
        return weighted_choice(players, weights, self.rng)

    def _possession(self, off_name: str, def_name: str, off: dict[str, Any], deff: dict[str, Any], score: dict[str, int], events: list[Event], period: int, expected_points: float, possessions: int) -> None:
        minute = self._minute_for_period(period)
        off_players = self._on_court(off)
        def_players = self._on_court(deff)
        shooter = self._pick(off_players, "shooting")
        assister = self._pick([p for p in off_players if p is not shooter], "playmaking")
        rebounder_d = self._pick(def_players, "rebounding")
        stealer = self._pick(def_players, "defense")
        blocker = self._pick(def_players, "defense")
        scorer = shooter.player.name if shooter else None

        target_ppp = expected_points / max(1, possessions)
        style = off["team"].offense_style
        defense_style = deff["team"].defense_style
        three_prob = self.ruleset.three_point_weight
        three_prob *= {"Pace & Space": 1.28, "Perimeter": 1.18, "Inside": 0.72, "Motion": 1.06, "Transition": 1.12}.get(style, 1.0)
        turnover_prob = 0.13 * {"Pressure": 1.17, "Zone": 1.04, "Switch": 1.02, "Drop": 0.95, "Man": 1.0}.get(defense_style, 1.0)
        foul_prob = 0.18

        if self.rng.random() < turnover_prob:
            if shooter:
                shooter.turnovers += 1
            if stealer and self.rng.random() < 0.55:
                stealer.steals += 1
            events.append(Event(minute=minute, team=off_name, kind="turnover", player=scorer, detail="Turnover"))
            return

        if self.rng.random() < foul_prob:
            defender = self._pick(def_players, "defense")
            if defender:
                defender.fouls += 1
                if defender.fouls >= self.ruleset.foul_limit:
                    events.append(Event(minute=minute, team=def_name, kind="foul_out", player=defender.player.name, detail=f"Fouled out ({defender.fouls})"))
                    defender.on_court = False
                    self._replace_fouled_out(deff)
            if shooter:
                shots = 2
                shooter.fta += shots
                made = sum(1 for _ in range(shots) if self.rng.random() < 0.76 * min(1.2, shooter.player.shooting) * shooter.fatigue())
                shooter.ftm += made
                shooter.points += made
                score[off_name] += made
                if made:
                    events.append(Event(minute=minute, team=off_name, kind="free_throws", player=scorer, points=made, detail=f"{made}/{shots} FT"))
            return

        if self.rng.random() < three_prob:
            if shooter:
                shooter.tpa += 1
                shooter.fga += 1
                make_prob = 0.34 * min(1.3, shooter.player.shooting) * min(1.2, shooter.player.offense) * shooter.fatigue()
                if self.rng.random() < make_prob:
                    shooter.tpm += 1
                    shooter.fgm += 1
                    shooter.points += 3
                    score[off_name] += 3
                    if assister and self.rng.random() < 0.72:
                        assister.assists += 1
                        detail = f"Assist: {assister.player.name}"
                    else:
                        detail = "Three-pointer"
                    events.append(Event(minute=minute, team=off_name, kind="three", player=scorer, points=3, detail=detail))
                    return
            if blocker and self.rng.random() < 0.07:
                blocker.blocks += 1
                events.append(Event(minute=minute, team=def_name, kind="block", player=blocker.player.name, detail="Blocked 3PT"))
            if rebounder_d:
                rebounder_d.rebounds += 1
            events.append(Event(minute=minute, team=off_name, kind="miss_three", player=scorer, detail="Missed 3PT"))
            return

        if shooter:
            shooter.fga += 1
            make_prob = 0.51 * min(1.3, shooter.player.offense) * shooter.fatigue()
            make_prob *= max(0.85, min(1.15, target_ppp / 1.1))
            if self.rng.random() < min(0.76, make_prob):
                shooter.fgm += 1
                shooter.points += 2
                score[off_name] += 2
                if assister and self.rng.random() < 0.56:
                    assister.assists += 1
                    detail = f"Assist: {assister.player.name}"
                else:
                    detail = "Two-pointer"
                events.append(Event(minute=minute, team=off_name, kind="two", player=scorer, points=2, detail=detail))
                return
        if blocker and self.rng.random() < 0.08:
            blocker.blocks += 1
            events.append(Event(minute=minute, team=def_name, kind="block", player=blocker.player.name, detail="Blocked 2PT"))
        if rebounder_d:
            rebounder_d.rebounds += 1
        events.append(Event(minute=minute, team=off_name, kind="miss_two", player=scorer, detail="Missed 2PT"))

    def _build_play_trace(self, event: Event, index: int, home: str, away: str) -> dict[str, Any]:
        """Create a varied, seeded possession trace in half-court coordinates."""
        team = self.teams[event.team]
        style = team.offense_style
        weights = {
            "Pace & Space": {"Swing pass": 24, "Drive": 17, "Kick-out": 20, "Screen": 13, "Cut": 10, "Transition": 12, "Post touch": 4},
            "Inside": {"Post entry": 25, "Cut": 16, "Screen": 11, "Drive": 12, "Kick-out": 9, "Offensive rebound": 11, "Transition": 8, "Swing pass": 8},
            "Perimeter": {"Swing pass": 25, "Screen": 18, "Drive": 12, "Kick-out": 20, "Cut": 9, "Transition": 7, "Post touch": 9},
            "Motion": {"Cut": 18, "Screen": 21, "Swing pass": 22, "Drive": 12, "Kick-out": 14, "Post touch": 7, "Transition": 6},
            "Transition": {"Outlet": 24, "Transition": 28, "Drive": 15, "Cut": 10, "Kick-out": 9, "Screen": 7, "Post touch": 7},
        }.get(style, {"Swing pass": 20, "Drive": 16, "Screen": 15, "Kick-out": 16, "Cut": 10, "Transition": 9, "Post touch": 8, "Outlet": 6})
        roster = team.players or [Player(event.player or event.team)]
        count = self.rng.randint(3, 10)
        actions: list[str] = []
        previous = ""
        for _ in range(count):
            local = dict(weights)
            if previous == "Screen":
                local["Drive"] = local.get("Drive", 1) * 1.7
                local["Kick-out"] = local.get("Kick-out", 1) * 1.5
            elif previous in {"Outlet", "Transition"}:
                local["Cut"] = local.get("Cut", 1) * 1.7
                local["Post touch"] = local.get("Post touch", 1) * 0.5
            actions.append(self.rng.choices(list(local), weights=list(local.values()), k=1)[0])
            previous = actions[-1]
        toward = 82 if event.team == home else 12
        start = self.rng.randint(10, 24) if event.team == home else self.rng.randint(70, 84)
        x, y = start, self.rng.randint(8, 42)
        movements: list[dict[str, Any]] = []
        for action in actions:
            player = self.rng.choice(roster)
            progress = self.rng.uniform(0.035, 0.24)
            x += round((toward - x) * progress)
            y = max(3, min(47, y + self.rng.randint(-12, 12)))
            movements.append({
                "x": max(2, min(92, x)),
                "y": y,
                "action": action,
                "player": player.name,
            })
        shooter = event.player or self.rng.choice(roster).name
        shot_x = max(3, min(92, toward + self.rng.randint(-14, -4) * (1 if toward > 50 else -1)))
        shot_y = self.rng.randint(15, 35)
        outcome = {
            "three": ("3PT", 3), "miss_three": ("3PT", 3),
            "two": ("2PT", 2), "miss_two": ("2PT", 2),
            "free_throws": ("Free throws", 2), "turnover": ("Turnover", 0),
        }[event.kind]
        movements.append({"x": shot_x, "y": shot_y, "action": outcome[0], "player": shooter})
        quality = 0.36 if outcome[1] == 3 else (0.54 if outcome[1] == 2 else 0.0)
        if outcome[1]:
            quality += self.rng.uniform(-0.10, 0.12)
            quality = max(0.12, min(0.88, quality))
        participants = list(dict.fromkeys([m["player"] for m in movements]))
        return {
            "id": f"pbp-{index}-{event.minute}-{event.team}",
            "minute": event.minute,
            "period": min(self.ruleset.quarters, event.minute // self.ruleset.quarter_minutes + 1),
            "team": event.team,
            "opponent": away if event.team == home else home,
            "outcome": event.kind,
            "points": event.points,
            "expected_points": round(quality * outcome[1], 2),
            "shot_quality": round(quality, 3),
            "shot_type": outcome[0],
            "movements": movements,
            "players": participants,
            "primary_player": shooter,
            "assist": event.detail.split(": ", 1)[1] if event.detail and event.detail.startswith("Assist: ") else None,
            "tags": [style or "Balanced", outcome[0], event.kind.replace("_", " ")],
        }

    def _replace_fouled_out(self, state: dict[str, Any]) -> None:
        bench = self._bench(state)
        if bench:
            sub = max(bench, key=lambda p: (p.player.overall, -p.minutes))
            sub.on_court = True

    def _minute_for_period(self, period: int) -> int:
        if period <= self.ruleset.quarters:
            start = (period - 1) * self.ruleset.quarter_minutes
            return min(self.ruleset.regulation_minutes, start + self.rng.randint(0, max(0, self.ruleset.quarter_minutes - 1)))
        ot_index = period - self.ruleset.quarters - 1
        start = self.ruleset.regulation_minutes + ot_index * self.ruleset.overtime_minutes
        return start + self.rng.randint(0, max(0, self.ruleset.overtime_minutes - 1))

    def _team_stats(self, team_name: str, state: dict[str, Any]) -> dict[str, Any]:
        players = []
        totals = {"points": 0, "rebounds": 0, "assists": 0, "steals": 0, "blocks": 0, "turnovers": 0, "fouls": 0, "fgm": 0, "fga": 0, "tpm": 0, "tpa": 0, "ftm": 0, "fta": 0, "minutes": 0}
        for ap in state["players"]:
            row = {
                "name": ap.player.name,
                "position": ap.player.position,
                "minutes": ap.minutes,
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
                "form": round(ap.player.form, 3),
                "fitness": round(ap.player.fitness, 3),
            }
            players.append(row)
            for k in ("points", "rebounds", "assists", "steals", "blocks", "turnovers", "fouls", "fgm", "fga", "tpm", "tpa", "ftm", "fta", "minutes"):
                totals[k] += getattr(ap, k)
        players.sort(key=lambda r: (-r["points"], -r["assists"], -r["rebounds"]))
        return {"team": team_name, "totals": totals, "players": players}

    def _score_by_period(self, events: list[Event], home: str, away: str) -> dict[str, list[int]]:
        # Minimal period summary from period_end labels is possible, but totals are the source of truth.
        return {home: [], away: []}
