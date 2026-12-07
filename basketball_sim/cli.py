from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from .data.csv_source import load_matches_csv, load_teams_csv
from .data.models import Team
from .data.sample import build_sample_teams
from .ratings.models import GameModel
from .sim.game import GameSimulator
from .sim.playbyplay import PlayByPlaySimulator
from .sim.playoffs import PlayoffSimulator
from .sim.season import SeasonSimulator
from .utils.rng import make_rng


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (ValueError, FileNotFoundError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="basketball-sim", description="Basketball game, season and playoff simulator.")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--teams-csv", help="CSV with team ratings (name,offense,defense,pace)")
    common.add_argument("--players-csv", help="CSV with player rosters")
    common.add_argument("--seed", type=int, default=None)

    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("teams", parents=[common], help="list teams")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_teams)

    p = sub.add_parser("match", parents=[common], help="forecast and simulate a game")
    p.add_argument("home", nargs="?")
    p.add_argument("away", nargs="?")
    p.add_argument("--sims", type=int, default=5000)
    p.add_argument("--neutral", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_match)

    p = sub.add_parser("play", parents=[common], help="play-by-play game simulation")
    p.add_argument("home", nargs="?")
    p.add_argument("away", nargs="?")
    p.add_argument("--neutral", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_play)

    p = sub.add_parser("season", parents=[common], help="simulate a season")
    p.add_argument("--sims", type=int, default=1000)
    p.add_argument("--playoff-spots", type=int, default=4)
    p.add_argument("--single", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_season)

    p = sub.add_parser("playoffs", parents=[common], help="simulate playoffs")
    p.add_argument("--teams", help="comma-separated seeded team names (best seed first)")
    p.add_argument("--best-of", type=int, default=7)
    p.add_argument("--sims", type=int, default=1000)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_playoffs)

    p = sub.add_parser("serve", help="start local web UI")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--open", action="store_true")
    p.set_defaults(func=cmd_serve)

    p = sub.add_parser("ui", help="start local web UI and open browser")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--no-open", action="store_true")
    p.set_defaults(func=cmd_ui)

    return parser


def _load_teams(args: argparse.Namespace) -> list[Team]:
    if getattr(args, "teams_csv", None):
        players = getattr(args, "players_csv", None)
        if not players:
            candidate = Path(args.teams_csv).with_name("players.csv")
            players = str(candidate) if candidate.exists() else None
        return load_teams_csv(args.teams_csv, players)
    return build_sample_teams()


def _model(teams: list[Team]) -> GameModel:
    return GameModel({t.name: t for t in teams})


def _resolve_team(name: str, names: Sequence[str]) -> str:
    raw = name.strip()
    if raw.isdigit():
        i = int(raw) - 1
        if 0 <= i < len(names):
            return names[i]
    for n in names:
        if n.lower() == raw.lower():
            return n
    matches = [n for n in names if raw.lower() in n.lower()]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise ValueError(f"ambiguous team {name!r}; matches: {', '.join(matches[:5])}")
    import difflib
    close = difflib.get_close_matches(raw, list(names), n=1, cutoff=0.45)
    if close:
        raise ValueError(f"unknown team {name!r}. Did you mean {close[0]!r}?")
    raise ValueError(f"unknown team {name!r}")


def _pick_two(args: argparse.Namespace, names: Sequence[str]) -> tuple[str, str]:
    home = getattr(args, "home", None)
    away = getattr(args, "away", None)
    if home and away:
        return _resolve_team(home, names), _resolve_team(away, names)
    if len(names) < 2:
        raise ValueError("need at least two teams")
    return names[0], names[1]


def cmd_teams(args: argparse.Namespace) -> int:
    teams = _load_teams(args)
    if args.json:
        print(json.dumps([{"name": t.name, "offense": t.offense, "defense": t.defense, "pace": t.pace, "roster_size": len(t.players)} for t in teams], indent=2))
        return 0
    rows = [[t.name, f"{t.offense:.1f}", f"{t.defense:.1f}", f"{t.pace:.1f}", len(t.players)] for t in teams]
    print(_table(["Team", "OffRtg", "DefRtg", "Pace", "Roster"], rows, right={1,2,3,4}))
    return 0


def cmd_match(args: argparse.Namespace) -> int:
    teams = _load_teams(args)
    names = [t.name for t in teams]
    home, away = _pick_two(args, names)
    sim = GameSimulator(_model(teams), rng=make_rng(args.seed))
    forecast = sim.forecast(home, away, neutral=args.neutral, samples=min(max(args.sims, 1000), 20000))
    summary = sim.simulate_many(home, away, args.sims, neutral=args.neutral) if args.sims > 0 else None
    if args.json:
        payload = {"forecast": forecast.as_dict()}
        if summary:
            payload["monte_carlo"] = summary.as_dict()
        print(json.dumps(payload, indent=2))
        return 0
    print(f"{home} vs {away}" + (" (neutral)" if args.neutral else ""))
    print()
    print(f"Expected score: {home} {forecast.expected_home_points:.1f} - {forecast.expected_away_points:.1f} {away}")
    print(f"Spread: {home} {forecast.expected_spread:+.1f}   Total: {forecast.expected_total:.1f}")
    print(f"Win prob: {home} {_pct(forecast.home_win)}   {away} {_pct(forecast.away_win)}")
    print()
    print("Most likely scorelines")
    print(_table(["Score", "Prob"], [[s, _pct(p)] for s, p in forecast.top_scorelines], right={1}))
    if summary:
        print()
        print(f"Monte Carlo ({summary.n:,} sims): {home} {_pct(summary.home_win_probability)} / {away} {_pct(summary.away_win_probability)} | avg {summary.average_home_points:.1f}-{summary.average_away_points:.1f}")
    return 0


def cmd_play(args: argparse.Namespace) -> int:
    teams = _load_teams(args)
    names = [t.name for t in teams]
    home, away = _pick_two(args, names)
    team_map = {t.name: t for t in teams}
    result = PlayByPlaySimulator(_model(teams), team_map, rng=make_rng(args.seed)).simulate(home, away, neutral=args.neutral)
    if args.json:
        print(json.dumps(_result_dict(result), indent=2))
        return 0
    print(f"{result.home} {result.home_points}-{result.away_points} {result.away}{' (OT)' if result.overtime_periods else ''}")
    print()
    for side in ("home", "away"):
        team_stats = result.stats.get(side, {})
        totals = team_stats.get("totals", {})
        print(f"{team_stats.get('team', side)} totals: {totals.get('points',0)} pts, {totals.get('rebounds',0)} reb, {totals.get('assists',0)} ast, {totals.get('turnovers',0)} tov")
        rows = []
        for p in team_stats.get("players", [])[:8]:
            if p.get("points") or p.get("rebounds") or p.get("assists"):
                rows.append([p["name"], p["position"], p["points"], p["rebounds"], p["assists"], p["fg"], p["tp"], p["ft"]])
        if rows:
            print(_table(["Player","Pos","Pts","Reb","Ast","FG","3P","FT"], rows, right={2,3,4}))
        print()
    print("Key events")
    interesting = {"three","two","free_throws","period_end","final"}
    for e in result.events:
        if e.kind in interesting and (e.points or e.kind in {"period_end","final"}):
            who = f" {e.player}" if e.player else ""
            detail = f" — {e.detail}" if e.detail else ""
            print(f"{e.minute:>3}' {e.team:<22} {e.kind:<12}{who}{detail}")
    return 0


def cmd_season(args: argparse.Namespace) -> int:
    teams = _load_teams(args)
    sim = SeasonSimulator(_model(teams), teams, rng=make_rng(args.seed), double=not args.single)
    result = sim.simulate(include_results=False)
    projections = sim.monte_carlo(args.sims, playoff_spots=args.playoff_spots) if args.sims > 0 else []
    if args.json:
        print(json.dumps({"season": result.as_dict(), "projections": [p.as_dict() for p in projections], "simulations": args.sims}, indent=2))
        return 0
    print("Standings")
    rows = [[i+1, r.team, r.won, r.lost, f"{r.win_pct:.3f}", r.points_for, r.points_against, f"{r.point_diff:+d}"] for i, r in enumerate(result.table)]
    print(_table(["#","Team","W","L","PCT","PF","PA","Diff"], rows, right={0,2,3,4,5,6,7}))
    print()
    if projections:
        print(f"Projections ({args.sims:,} sims)")
        rows = [[i+1, p.team, _pct(p.title_probability), _pct(p.playoff_probability), f"{p.average_wins:.1f}", f"{p.average_losses:.1f}", f"{p.average_point_diff:+.1f}"] for i,p in enumerate(projections)]
        print(_table(["#","Team","Title","Playoffs","Avg W","Avg L","Avg Diff"], rows, right={0,2,3,4,5,6}))
    return 0


def cmd_playoffs(args: argparse.Namespace) -> int:
    teams = _load_teams(args)
    names = [n.strip() for n in args.teams.split(",") if n.strip()] if args.teams else [t.name for t in teams]
    ps = PlayoffSimulator(_model(teams), rng=make_rng(args.seed))
    # Sim one sample bracket and probabilities.
    probs = ps.champion_probabilities(names, args.sims, best_of=args.best_of) if args.sims > 0 else []
    if args.json:
        print(json.dumps({"teams": names, "best_of": args.best_of, "champion_probabilities": probs}, indent=2))
        return 0
    print(f"Playoff bracket ({len(names)} teams, best-of-{args.best_of})")
    print()
    for row in probs:
        print(f"{row['team']:<24} title {_pct(row['champion_probability'])}  wins {row['wins']}")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    from .web import serve
    serve(host=args.host, port=args.port, open_browser=args.open)
    return 0


def cmd_ui(args: argparse.Namespace) -> int:
    from .web import serve
    serve(host=args.host, port=args.port, open_browser=not args.no_open)
    return 0


def _result_dict(result) -> dict[str, Any]:
    return {
        "home": result.home,
        "away": result.away,
        "home_points": result.home_points,
        "away_points": result.away_points,
        "overtime_periods": result.overtime_periods,
        "events": [{"minute": e.minute, "team": e.team, "kind": e.kind, "player": e.player, "points": e.points, "detail": e.detail} for e in result.events],
        "stats": result.stats,
    }


def _table(headers: Sequence[str], rows: Sequence[Sequence[Any]], right: set[int] | None = None) -> str:
    right = right or set()
    widths = [len(str(h)) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(str(cell)))
    def fmt(row):
        out = []
        for i, cell in enumerate(row):
            s = str(cell)
            out.append(s.rjust(widths[i]) if i in right else s.ljust(widths[i]))
        return "  ".join(out).rstrip()
    lines = [fmt(headers), "  ".join("-" * w for w in widths)]
    lines.extend(fmt(r) for r in rows)
    return "\n".join(lines)


def _pct(x: float) -> str:
    return f"{100*x:.1f}%"


if __name__ == "__main__":
    raise SystemExit(main())
