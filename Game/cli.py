"""Command line interface for the NBA manager career mode."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from .career import ManagerCareer

DEFAULT_SAVE = str(Path(__file__).resolve().parent / "saves" / "career.json")


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (ValueError, FileNotFoundError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m Game",
        description="NBA 27 manager career: real 2026-27 rosters, trades, draft and playoffs.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    teams = sub.add_parser("teams", help="List playable teams")
    teams.add_argument("--conference", help="Filter by conference (East/West)")
    teams.add_argument("--search", help="Search team name")
    teams.add_argument("--json", action="store_true")
    teams.set_defaults(func=cmd_teams)

    new = sub.add_parser("new", help="Start a new manager career")
    new.add_argument("--manager", required=True)
    new.add_argument("--team", required=True)
    new.add_argument("--seed", type=int, default=2027)
    new.add_argument("--save", default=DEFAULT_SAVE)
    new.set_defaults(func=cmd_new)

    show = sub.add_parser("show", help="Show the career dashboard")
    show.add_argument("--save", default=DEFAULT_SAVE)
    show.add_argument("--json", action="store_true")
    show.set_defaults(func=cmd_show)

    sim = sub.add_parser("sim", help="Advance the career")
    sim.add_argument("--save", default=DEFAULT_SAVE)
    sim.add_argument("--matchdays", type=int, default=0, help="Simulate N matchdays")
    sim.add_argument("--season", action="store_true", help="Finish the regular season")
    sim.add_argument("--playoffs", action="store_true", help="Run the playoffs")
    sim.add_argument("--offseason", action="store_true", help="Run the offseason")
    sim.add_argument("--json", action="store_true")
    sim.set_defaults(func=cmd_sim)

    sign = sub.add_parser("sign", help="Sign a free agent")
    sign.add_argument("--save", default=DEFAULT_SAVE)
    sign.add_argument("--player", required=True)
    sign.add_argument("--salary", type=int)
    sign.set_defaults(func=cmd_sign)

    release = sub.add_parser("release", help="Release a player")
    release.add_argument("--save", default=DEFAULT_SAVE)
    release.add_argument("--player", required=True)
    release.set_defaults(func=cmd_release)

    trade = sub.add_parser("trade", help="Propose a trade")
    trade.add_argument("--save", default=DEFAULT_SAVE)
    trade.add_argument("--partner", required=True)
    trade.add_argument("--out", default="", help="Comma-separated outgoing players")
    trade.add_argument("--in", dest="incoming", default="", help="Comma-separated incoming players")
    trade.set_defaults(func=cmd_trade)

    serve = sub.add_parser("serve", help="Start the local web UI")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8128)
    serve.add_argument("--open", action="store_true")
    serve.set_defaults(func=cmd_serve)

    return parser


def _load(path: str, seed: int | None = None) -> ManagerCareer:
    return ManagerCareer.load(path, seed=seed)


def _names(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def _print_record(row: dict[str, Any]) -> str:
    return f"{row.get('wins', 0)}-{row.get('losses', 0)}"


def cmd_teams(args: argparse.Namespace) -> int:
    from .data import load_world

    world = load_world(seed=2027)
    rows = []
    for name in sorted(world.career.teams):
        team = world.career.teams[name]
        if args.conference and team.conference.lower() != args.conference.lower():
            continue
        if args.search and args.search.lower() not in name.lower():
            continue
        rows.append(
            {
                "team": name,
                "abbreviation": team.abbreviation,
                "conference": team.conference,
                "division": team.division,
                "roster_size": len(team.players),
                "logo": world.team_logos.get(name),
            }
        )
    if args.json:
        print(json.dumps(rows, indent=2))
        return 0
    if not rows:
        print("No teams matched.")
        return 0
    print(f"{'Team':<26} {'Abbr':<5} {'Conf':<5} {'Division':<12} Roster")
    for row in rows:
        print(
            f"{row['team']:<26} {row['abbreviation']:<5} {row['conference']:<5} "
            f"{row['division']:<12} {row['roster_size']}"
        )
    return 0


def cmd_new(args: argparse.Namespace) -> int:
    career = ManagerCareer.create(
        manager_name=args.manager,
        team_name=args.team,
        seed=args.seed,
    )
    career.save(args.save)
    print(f"Created career: {career.manager.name} at {career.team} ({career.season}).")
    print(f"Saved to {args.save}")
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    career = _load(args.save)
    data = career.dashboard()
    if args.json:
        print(json.dumps(data, indent=2))
        return 0
    team = data["team"]
    record = team["record"]
    finances = data["finances"]
    print(f"{team['name']} ({team['abbreviation']}) · {team['conference']} {team['division']}")
    print(f"Manager: {data['manager']['name']} · Reputation {data['manager']['reputation']}")
    print(f"Season: {data['season']} · Phase: {data['phase']} · Games: {data['games_played']}/{data['games_total']}")
    print(f"Record: {record['wins']}-{record['losses']} (conference seed {team.get('position')})")
    print(
        f"Payroll: {_money(finances['payroll'])} / cap {_money(finances['salary_cap'])} "
        f"/ tax {_money(finances['luxury_tax'])}"
    )
    print(f"Roster: {team['roster_size']} players · average overall {team['average_overall']:.3f}")
    print()
    print("Conference table")
    for row in data["conference_table"]:
        print(f"{row['position']:>2}. {row['team']:<26} {_print_record(row):>7}  {row['win_pct']:.3f}")
    if data["next_fixtures"]:
        print()
        print("Next fixtures")
        for row in data["next_fixtures"]:
            print(f"  MD{row['matchday']:<3} {row['away']} at {row['home']}")
    if data["inbox"]:
        print()
        print("Inbox")
        for message in data["inbox"][:5]:
            print(f"  [{message['from']}] {message['subject']}: {message['body'][:100]}")
    return 0


def cmd_sim(args: argparse.Namespace) -> int:
    career = _load(args.save)
    steps: list[dict[str, Any]] = []
    matchdays = args.matchdays
    if not any((matchdays, args.season, args.playoffs, args.offseason)):
        matchdays = 1
    if matchdays:
        for _ in range(matchdays):
            if career.world.phase != "regular":
                break
            steps.append(career.advance_matchday(1))
    if args.season:
        steps.append(career.advance_phase())  # regular -> playoffs
    if args.playoffs:
        if career.world.phase == "regular":
            steps.append(career.advance_phase())
        if career.world.phase == "playoffs":
            steps.append(career.advance_phase())
    if args.offseason:
        while career.world.phase in {"regular", "playoffs", "offseason"}:
            if career.world.phase == "offseason":
                steps.append(career.advance_phase())
                break
            steps.append(career.advance_phase())
    career.save(args.save)
    if args.json:
        print(json.dumps({"steps": steps, "dashboard": career.dashboard()}, indent=2))
        return 0
    for step in steps:
        print(step.get("message", step))
    record = career.world.record(career.team)
    print()
    print(f"{career.season} · {career.world.phase} · {career.team} {record['wins']}-{record['losses']}")
    return 0


def cmd_sign(args: argparse.Namespace) -> int:
    career = _load(args.save)
    record = career.sign_free_agent(args.player, args.salary)
    career.save(args.save)
    print(f"Signed {record['player']} for {_money(record['salary'])}.")
    return 0


def cmd_release(args: argparse.Namespace) -> int:
    career = _load(args.save)
    record = career.release_player(args.player)
    career.save(args.save)
    print(f"Released {record['player']}.")
    return 0


def cmd_trade(args: argparse.Namespace) -> int:
    career = _load(args.save)
    record = career.propose_trade(args.partner, _names(args.out), _names(args.incoming))
    career.save(args.save)
    outgoing = ", ".join(item["player"] for item in record["outgoing"]) or "nothing"
    incoming = ", ".join(item["player"] for item in record["incoming"]) or "nothing"
    print(f"Trade completed. Sent: {outgoing}. Received: {incoming}.")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    from .web import serve

    serve(host=args.host, port=args.port, open_browser=args.open)
    return 0


def _money(value: int | float | None) -> str:
    if value is None:
        return "—"
    value = float(value)
    if value >= 1e9:
        return f"${value / 1e9:.2f}B"
    if value >= 1e6:
        return f"${value / 1e6:.1f}M"
    if value >= 1e3:
        return f"${value / 1e3:.0f}k"
    return f"${value:.0f}"


if __name__ == "__main__":
    raise SystemExit(main())
