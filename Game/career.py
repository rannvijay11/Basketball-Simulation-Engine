"""NBA manager-career wrapper around :class:`basketball_sim.sim.career.Career`.

The wrapper adds the human-facing layer: a manager profile, a club dashboard,
finances, inbox, tactical identity, job offers and a save format that keeps the
engine's RNG stream intact.  The simulation world itself lives in
``basketball_sim`` and is never written back to the bundled ``data/`` packs.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from basketball_sim.sim.career import (
    ELO_BASE,
    MAX_ROSTER,
    MIN_ROSTER,
    PAYROLL_LIMIT,
    Career,
    roster_strength,
    salary_for,
    team_payroll,
)

from .data import load_world
from .logos import league_logo, team_logo

OFFENSE_STYLES: dict[str, float] = {
    "Balanced": 0.0,
    "Pace & Space": 9.0,
    "Inside": 7.0,
    "Perimeter": 5.0,
}
DEFENSE_STYLES: dict[str, float] = {
    "Man": 0.0,
    "Switch": 8.0,
    "Drop": 5.0,
    "Zone": 3.0,
}


def _default_inbox() -> list[dict[str, Any]]:
    return [
        {
            "from": "Front Office",
            "subject": "Welcome to the job",
            "body": (
                "The board wants a competitive team and a sustainable payroll. "
                "Use the roster, free agency and trade desk to build around your "
                "best players, then guide the club through the regular season, "
                "the play-in and the playoffs."
            ),
            "read": False,
        }
    ]


@dataclass
class ManagerProfile:
    name: str
    team: str
    nationality: str = "International"
    reputation: int = 50

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "team": self.team,
            "nationality": self.nationality,
            "reputation": self.reputation,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "ManagerProfile":
        return cls(
            name=str(payload.get("name", "Manager")),
            team=str(payload.get("team", "")),
            nationality=str(payload.get("nationality", "International")),
            reputation=int(payload.get("reputation", 50)),
        )


@dataclass
class JobOffer:
    team: str
    conference: str
    reason: str
    logo: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "team": self.team,
            "conference": self.conference,
            "reason": self.reason,
            "logo": self.logo,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "JobOffer":
        return cls(
            team=str(payload.get("team", "")),
            conference=str(payload.get("conference", "")),
            reason=str(payload.get("reason", "")),
            logo=payload.get("logo"),
        )


def _player_row(player: Any) -> dict[str, Any]:
    return {
        "name": player.name,
        "player_id": player.player_id,
        "position": player.position,
        "age": player.age,
        "jersey": player.jersey,
        "overall": round(player.overall, 3),
        "potential": round(player.potential, 3),
        "offense": round(player.offense, 3),
        "defense": round(player.defense, 3),
        "shooting": round(player.shooting, 3),
        "rebounding": round(player.rebounding, 3),
        "playmaking": round(player.playmaking, 3),
        "stamina": round(player.stamina, 3),
        "form": round(player.form, 3),
        "fitness": round(player.fitness, 3),
        "injured": bool(player.injured),
        "injury_games": int(player.injury_games),
        "salary": int(player.salary),
        "contract_years": int(player.contract_years),
        "points_per_game": round(player.points_per_game, 1),
        "rebounds_per_game": round(player.rebounds_per_game, 1),
        "assists_per_game": round(player.assists_per_game, 1),
        "games_played": int(player.games_played),
    }


class ManagerCareer:
    """A playable NBA career for one manager and one club."""

    def __init__(
        self,
        world: Career,
        manager: ManagerProfile,
        *,
        team_logos: dict[str, str | None] | None = None,
        league_logos: dict[str, str | None] | None = None,
        inbox: list[dict[str, Any]] | None = None,
        tactics: dict[str, str] | None = None,
        applied_tactics_bonus: float = 0.0,
        seed: int = 2027,
    ) -> None:
        self.world = world
        self.manager = manager
        self.team_logos = dict(team_logos or {name: team_logo(name) for name in world.teams})
        self.league_logos = dict(league_logos or {world.league.id: league_logo(world.league.id)})
        self.inbox: list[dict[str, Any]] = list(inbox or _default_inbox())
        self.tactics = dict(tactics or {"offense": "Balanced", "defense": "Man"})
        self._applied_tactics_bonus = float(applied_tactics_bonus)
        self.seed = int(seed)
        self.job_offers: list[JobOffer] = []

    # ------------------------------------------------------------------
    # construction
    # ------------------------------------------------------------------
    @classmethod
    def create(
        cls,
        *,
        manager_name: str,
        team_name: str,
        pack: str | None = None,
        data_dir: str | Path | None = None,
        seed: int | None = None,
    ) -> "ManagerCareer":
        pack_world = load_world(pack=pack, data_dir=data_dir, seed=seed if seed is not None else 2027)
        world = pack_world.career
        resolved = world.resolve_team(team_name)
        career = cls(
            world=world,
            manager=ManagerProfile(name=manager_name.strip() or "Manager", team=resolved),
            team_logos=pack_world.team_logos,
            league_logos=pack_world.league_logos,
            seed=int(seed if seed is not None else 2027),
        )
        career._attach_tactics_bonus()
        career._message(
            "Board",
            f"Welcome to {resolved}",
            f"{career.manager.name} takes charge of {resolved} for the {world.season_label} season. "
            f"The payroll is ${team_payroll(world.team(resolved)):,} against a ${PAYROLL_LIMIT:,} limit.",
        )
        return career

    @property
    def team(self) -> str:
        return self.manager.team

    @property
    def season(self) -> str:
        return self.world.season_label

    @property
    def phase(self) -> str:
        return self.world.phase

    # ------------------------------------------------------------------
    # tactics
    # ------------------------------------------------------------------
    def _tactics_bonus(self) -> float:
        offense = OFFENSE_STYLES.get(self.tactics.get("offense", "Balanced"), 0.0)
        defense = DEFENSE_STYLES.get(self.tactics.get("defense", "Man"), 0.0)
        return offense + defense

    def _detach_tactics_bonus(self) -> None:
        if self._applied_tactics_bonus:
            current = self.world.power.get(self.team, ELO_BASE)
            self.world.power[self.team] = current - self._applied_tactics_bonus
            self._applied_tactics_bonus = 0.0

    def _attach_tactics_bonus(self) -> None:
        bonus = self._tactics_bonus()
        if bonus:
            current = self.world.power.get(self.team, ELO_BASE)
            self.world.power[self.team] = current + bonus
        self._applied_tactics_bonus = bonus

    def set_tactics(self, offense: str, defense: str) -> dict[str, Any]:
        if offense not in OFFENSE_STYLES:
            raise ValueError(f"unknown offense style {offense!r}")
        if defense not in DEFENSE_STYLES:
            raise ValueError(f"unknown defense style {defense!r}")
        self._detach_tactics_bonus()
        self.tactics = {"offense": offense, "defense": defense}
        self._attach_tactics_bonus()
        self._message(
            "Assistant Coach",
            "Tactics updated",
            f"New identity: {offense} offense with a {defense} defense.",
        )
        return dict(self.tactics)

    # ------------------------------------------------------------------
    # roster and finances
    # ------------------------------------------------------------------
    def _team(self, team_name: str | None = None) -> Any:
        return self.world.team(self.world.resolve_team(team_name or self.team))

    def finances(self, team_name: str | None = None) -> dict[str, Any]:
        name = self.world.resolve_team(team_name or self.team)
        team = self.world.team(name)
        info = self.world.payroll(name)
        contracts = sorted(team.players, key=lambda p: -p.salary)
        return {
            **info,
            "team": name,
            "average_salary": int(info["payroll"] / len(team.players)) if team.players else 0,
            "top_contracts": [
                {"player": p.name, "salary": p.salary, "years": p.contract_years}
                for p in contracts[:8]
            ],
            "taxpayer": info["payroll"] > info["luxury_tax"],
            "over_cap": info["payroll"] > info["salary_cap"],
        }

    def roster(self, team_name: str | None = None) -> dict[str, Any]:
        team = self._team(team_name)
        players = sorted(team.players, key=lambda p: (-p.overall, p.name))
        return {
            "team": team.name,
            "abbreviation": team.abbreviation,
            "conference": team.conference,
            "division": team.division,
            "logo": self.team_logos.get(team.name),
            "players": [_player_row(p) for p in players],
            "average_overall": round(sum(p.overall for p in team.players) / len(team.players), 3) if team.players else 0.0,
            "average_age": round(sum(p.age or 26 for p in team.players) / len(team.players), 1) if team.players else 0.0,
            "payroll": team_payroll(team),
            "roster_size": len(team.players),
            "min_roster": MIN_ROSTER,
            "max_roster": MAX_ROSTER,
        }

    def leaders(self, limit: int = 8) -> list[dict[str, Any]]:
        team = self._team()
        return [_player_row(p) for p in sorted(team.players, key=lambda p: -p.overall)[:limit]]

    def free_agents(
        self,
        *,
        query: str = "",
        position: str = "",
        limit: int = 80,
    ) -> list[dict[str, Any]]:
        needle = query.strip().lower()
        rows: list[dict[str, Any]] = []
        for player in sorted(self.world.free_agents, key=lambda p: -p.overall):
            if needle and needle not in player.name.lower():
                continue
            if position and player.position != position.upper():
                continue
            row = _player_row(player)
            row["asking_salary"] = max(player.salary, salary_for(player))
            rows.append(row)
            if len(rows) >= limit:
                break
        return rows

    def sign_free_agent(self, player_name: str, salary: int | None = None) -> dict[str, Any]:
        record = self.world.sign_free_agent(self.team, player_name, salary)
        self._message(
            "General Manager",
            f"Signed {record['player']}",
            f"{record['player']} joins on a ${record['salary']:,} deal.",
        )
        return record

    def release_player(self, player_name: str) -> dict[str, Any]:
        record = self.world.release_player(self.team, player_name)
        self._message("General Manager", f"Released {record['player']}", f"{record['player']} becomes a free agent.")
        return record

    # ------------------------------------------------------------------
    # trades
    # ------------------------------------------------------------------
    def trade_partners(self) -> list[dict[str, Any]]:
        rows = []
        for name, team in self.world.teams.items():
            if name == self.team:
                continue
            record = self.world.record(name)
            rows.append(
                {
                    "team": name,
                    "abbreviation": team.abbreviation,
                    "conference": team.conference,
                    "logo": self.team_logos.get(name),
                    "wins": record["wins"],
                    "losses": record["losses"],
                    "payroll": team_payroll(team),
                    "roster_size": len(team.players),
                    "strength": round(roster_strength(team), 3),
                }
            )
        rows.sort(key=lambda row: (-row["strength"], row["team"]))
        return rows

    def trade_assets(self, team_name: str) -> list[dict[str, Any]]:
        team = self._team(team_name)
        return [_player_row(p) for p in sorted(team.players, key=lambda p: (-p.overall, p.name))]

    def propose_trade(
        self,
        partner: str,
        outgoing: Iterable[str],
        incoming: Iterable[str],
    ) -> dict[str, Any]:
        partner_name = self.world.resolve_team(partner)
        outgoing_names = list(outgoing)
        incoming_names = list(incoming)
        record = self.world.trade(self.team, partner_name, outgoing_names, incoming_names)
        outgoing_text = ", ".join(item["player"] for item in record["outgoing"]) or "nothing"
        incoming_text = ", ".join(item["player"] for item in record["incoming"]) or "nothing"
        self._message(
            "General Manager",
            f"Trade completed with {partner_name}",
            f"Sent: {outgoing_text}. Received: {incoming_text}.",
        )
        return record

    # ------------------------------------------------------------------
    # scheduling and results
    # ------------------------------------------------------------------
    def next_fixtures(self, limit: int = 6) -> list[dict[str, Any]]:
        rows = self.world.schedule_view(self.team, limit=limit, include_results=False)
        for row in rows:
            row["home_logo"] = self.team_logos.get(row["home"])
            row["away_logo"] = self.team_logos.get(row["away"])
        return rows

    def recent_results(self, limit: int = 6) -> list[dict[str, Any]]:
        rows = self.world.results_view(self.team, limit=limit)
        for row in rows:
            row["home_logo"] = self.team_logos.get(row["home"])
            row["away_logo"] = self.team_logos.get(row["away"])
            row["won"] = (
                row["home"] == self.team and row["home_points"] > row["away_points"]
            ) or (
                row["away"] == self.team and row["away_points"] > row["home_points"]
            )
        return rows

    def full_schedule(self, limit: int = 82) -> list[dict[str, Any]]:
        rows = self.world.schedule_view(self.team, limit=limit, include_results=True)
        for row in rows:
            row["home_logo"] = self.team_logos.get(row["home"])
            row["away_logo"] = self.team_logos.get(row["away"])
            row["is_home"] = row["home"] == self.team
        return rows

    # ------------------------------------------------------------------
    # progression
    # ------------------------------------------------------------------
    def _trim_box_scores(self, keep: int = 8) -> None:
        seen = 0
        for row in reversed(self.world.results):
            if "box_score" not in row:
                continue
            seen += 1
            if seen > keep:
                row.pop("box_score", None)

    def advance_game(self) -> dict[str, Any]:
        """Simulate league fixtures until the manager's team has played once."""
        if self.world.phase != "regular":
            raise ValueError(f"cannot play a regular-season game in phase {self.world.phase!r}")
        team_result: dict[str, Any] | None = None
        played = 0
        while self.world.phase == "regular" and self.world.game_index < len(self.world.schedule):
            fixture = self.world.schedule[self.world.game_index]
            involved = self.team in {fixture.home, fixture.away}
            result = self.world.play_next_game(
                focus_team=self.team if involved else None,
                use_playbyplay=involved,
            )
            played += 1
            if involved:
                team_result = result
                break
        self._trim_box_scores()
        if team_result is None:
            return {"phase": self.world.phase, "game": None, "games": played, "message": "No game available."}
        return {
            "phase": self.world.phase,
            "game": team_result,
            "games": played,
            "message": (
                f"{team_result['away']} {team_result['away_points']} - {team_result['home_points']} {team_result['home']}"
                + (" (OT)" if team_result.get("overtime") else "")
            ),
        }

    def advance_matchday(self, count: int = 1) -> dict[str, Any]:
        count = max(1, int(count))
        played: list[dict[str, Any]] = []
        for _ in range(count):
            if self.world.phase != "regular":
                break
            played.extend(
                self.world.play_next_matchday(
                    focus_team=self.team,
                    use_playbyplay=True,
                )
            )
        self._trim_box_scores()
        mine = [r for r in played if self.team in {r["home"], r["away"]}]
        return {
            "phase": self.world.phase,
            "games": len(played),
            "team_games": len(mine),
            "message": f"Simulated {len(played)} game(s), {len(mine)} involving {self.team}.",
        }

    def advance_phase(self) -> dict[str, Any]:
        if self.world.phase == "regular":
            remaining = max(0, len(self.world.schedule) - self.world.game_index)
            self.world.play_regular_season(focus_team=self.team)
            self._trim_box_scores()
            record = self.world.record(self.team)
            rows = self.world.conference_standings().get(self._team().conference, [])
            position = next((row["position"] for row in rows if row["team"] == self.team), None)
            message = (
                f"Regular season complete: {record['wins']}-{record['losses']}"
                + (f", seed {position} in the {self._team().conference}" if position else "")
                + f". ({remaining} games simulated)"
            )
            self._message("Board", "Regular season review", message)
            return {"phase": self.world.phase, "message": message}
        if self.world.phase == "playoffs":
            playoffs = self.world.run_playoffs()
            champion = playoffs.get("champion")
            runner_up = playoffs.get("runner_up")
            if champion == self.team:
                message = f"{self.team} won the {self.season} championship!"
                self.manager.reputation = min(100, self.manager.reputation + 12)
            elif runner_up == self.team:
                message = f"{self.team} reached the Finals but lost to {champion}."
                self.manager.reputation = min(100, self.manager.reputation + 5)
            else:
                message = f"{self.team}'s season ended in the playoffs. {champion} won the title."
            self._message("Board", "Playoff review", message)
            return {"phase": self.world.phase, "message": message, "champion": champion}
        if self.world.phase == "offseason":
            report = self.world.run_offseason()
            draft = report.get("draft") or {}
            picks = [row for row in draft.get("picks", []) if row.get("team") == self.team]
            pick_text = ", ".join(f"{row['player']} ({row['position']})" for row in picks) or "no picks"
            message = f"Offseason complete. {self.season} is underway. Draft haul: {pick_text}."
            self._message("Board", "New season", message)
            return {
                "phase": self.world.phase,
                "message": message,
                "season": self.season,
            }
        raise ValueError(f"unknown career phase {self.world.phase!r}")

    def advance_season(self) -> list[dict[str, Any]]:
        steps = [self.advance_phase()]
        while self.world.phase in {"playoffs", "offseason"}:
            steps.append(self.advance_phase())
        return steps

    # ------------------------------------------------------------------
    # league views
    # ------------------------------------------------------------------
    def league(self) -> dict[str, Any]:
        conferences = self.world.conference_standings()
        return {
            "id": self.world.league.id,
            "name": self.world.league.name,
            "logo": self.league_logos.get(self.world.league.id),
            "conferences": conferences,
            "playoffs": self.world.playoffs,
            "draft": self.world.draft,
            "season": self.season,
            "phase": self.world.phase,
            "team_logos": self.team_logos,
        }

    def current_position(self) -> int | None:
        rows = self.world.conference_standings().get(self._team().conference, [])
        for row in rows:
            if row["team"] == self.team:
                return int(row["position"])
        return None

    def manager_history(self) -> list[dict[str, Any]]:
        history: list[dict[str, Any]] = []
        for report in self.world.history:
            row = None
            for rows in (report.get("conferences") or {}).values():
                for entry in rows:
                    if entry.get("team") == self.team:
                        row = entry
                        break
                if row:
                    break
            playoffs = report.get("playoffs") or {}
            champion = playoffs.get("champion")
            history.append(
                {
                    "season": report.get("season"),
                    "wins": (row or {}).get("wins"),
                    "losses": (row or {}).get("losses"),
                    "win_pct": (row or {}).get("win_pct"),
                    "position": (row or {}).get("position"),
                    "champion": champion,
                    "won_title": champion == self.team,
                    "playoffs": bool(playoffs),
                    "draft": [
                        {"player": p.get("player"), "pick": p.get("pick")}
                        for p in (report.get("draft") or {}).get("picks", [])
                        if p.get("team") == self.team
                    ],
                }
            )
        return history

    # ------------------------------------------------------------------
    # jobs and inbox
    # ------------------------------------------------------------------
    def _refresh_job_offers(self) -> None:
        offers: list[JobOffer] = []
        if self.world.phase != "regular" or self.world.game_index < 10:
            self.job_offers = offers
            return
        rows = self.world.standings()
        candidates = [
            row for row in rows
            if row["team"] != self.team and row["win_pct"] <= 0.38
        ]
        if len(candidates) < 3:
            candidates = [row for row in rows if row["team"] != self.team][-4:]
        for row in candidates[:5]:
            team = self._team(row["team"])
            offers.append(
                JobOffer(
                    team=team.name,
                    conference=team.conference,
                    reason="The front office is rebuilding and wants a new voice.",
                    logo=self.team_logos.get(team.name),
                )
            )
        self.job_offers = offers

    def accept_job(self, team_name: str) -> dict[str, Any]:
        resolved = self.world.resolve_team(team_name)
        if resolved == self.team:
            raise ValueError("you already manage that team")
        old = self.team
        self._detach_tactics_bonus()
        self.manager.team = resolved
        self._attach_tactics_bonus()
        self._message(
            "Board",
            f"Welcome to {resolved}",
            f"You have left {old} to take charge of {resolved}.",
        )
        self.job_offers = []
        return {"from": old, "to": resolved}

    def _message(self, sender: str, subject: str, body: str) -> None:
        self.inbox.insert(0, {"from": sender, "subject": subject, "body": body, "read": False})
        del self.inbox[40:]

    def inbox_view(self) -> list[dict[str, Any]]:
        return list(self.inbox)

    # ------------------------------------------------------------------
    # dashboard / persistence
    # ------------------------------------------------------------------
    def dashboard(self) -> dict[str, Any]:
        team = self._team()
        record = self.world.record(self.team)
        team_games = sum(
            1 for fixture in self.world.schedule
            if self.team in {fixture.home, fixture.away}
        )
        conference_rows = self.world.conference_standings().get(team.conference, [])
        position = next((row["position"] for row in conference_rows if row["team"] == self.team), None)
        finances = self.finances()
        self._refresh_job_offers()
        return {
            "season": self.season,
            "year": self.world.season,
            "phase": self.world.phase,
            "games_played": record["played"],
            "games_total": team_games,
            "manager": self.manager.as_dict(),
            "team": {
                "name": team.name,
                "abbreviation": team.abbreviation,
                "conference": team.conference,
                "division": team.division,
                "color": team.color,
                "logo": self.team_logos.get(team.name),
                "record": record,
                "position": position,
                "roster_size": len(team.players),
                "min_roster": MIN_ROSTER,
                "max_roster": MAX_ROSTER,
                "average_overall": round(
                    sum(p.overall for p in team.players) / len(team.players), 3
                ) if team.players else 0.0,
            },
            "league": {
                "id": self.world.league.id,
                "name": self.world.league.name,
                "logo": self.league_logos.get(self.world.league.id),
            },
            "conference_table": conference_rows,
            "next_fixtures": self.next_fixtures(6),
            "recent_results": self.recent_results(6),
            "leaders": self.leaders(8),
            "inbox": self.inbox[:10],
            "job_offers": [offer.as_dict() for offer in self.job_offers],
            "history": self.manager_history()[-10:],
            "tactics": dict(self.tactics),
            "tactics_options": {
                "offense": sorted(OFFENSE_STYLES),
                "defense": sorted(DEFENSE_STYLES),
            },
            "finances": finances,
            "transactions": self.world.transactions[:12],
            "free_agent_count": len(self.world.free_agents),
            "playoffs": self.world.playoffs,
            "draft": self.world.draft,
            "logos": {"teams": self.team_logos, "leagues": self.league_logos},
            "seed": self.seed,
        }

    def save(self, path: str | Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "type": "nba27_manager_career",
            "version": 1,
            "manager": self.manager.as_dict(),
            "world": self.world.to_dict(),
            "team_logos": self.team_logos,
            "league_logos": self.league_logos,
            "inbox": self.inbox,
            "tactics": self.tactics,
            "applied_tactics_bonus": self._applied_tactics_bonus,
            "seed": self.seed,
        }
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path, *, seed: int | None = None) -> "ManagerCareer":
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        if payload.get("type") != "nba27_manager_career":
            raise ValueError("not an NBA manager career save")
        world = Career.from_dict(payload["world"])
        career = cls(
            world=world,
            manager=ManagerProfile.from_dict(payload.get("manager", {})),
            team_logos=dict(payload.get("team_logos", {})),
            league_logos=dict(payload.get("league_logos", {})),
            inbox=list(payload.get("inbox", [])),
            tactics=dict(payload.get("tactics", {"offense": "Balanced", "defense": "Man"})),
            applied_tactics_bonus=float(payload.get("applied_tactics_bonus", 0.0)),
            seed=int(payload.get("seed", seed if seed is not None else 2027)),
        )
        career._refresh_job_offers()
        return career
