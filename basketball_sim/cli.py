from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from .config import DEFAULT_RULESET, RULESETS, get_ruleset
from .data.csv_source import load_teams_csv
from .data.models import Player, Team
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
    common.add_argument("--state", help="JSON season/team state file (loads progressed player form/fitness/minutes)")
    common.add_argument("--ruleset", default=DEFAULT_RULESET, choices=sorted(RULESETS.keys()), help="Ruleset: nba, fiba, euroleague")
    common.add_argument("--seed", type=int, default=None)

    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("packs", help="list bundled league data packs")
    p.add_argument("--data-dir", help="Base directory containing league data packs")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_packs)

    p = sub.add_parser("career", help="simulate multi-season NBA careers")
    p.add_argument("--pack", help="Data pack id (defaults to the latest bundled pack)")
    p.add_argument("--data-dir", help="Base directory containing league data packs")
    p.add_argument("--seasons", type=int, default=1, help="Seasons to play")
    p.add_argument("--seed", type=int, default=2027)
    p.add_argument("--state", help="Career JSON to load and save")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_career)

    p = sub.add_parser("teams", parents=[common], help="list teams")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_teams)

    p = sub.add_parser("squad", parents=[common], help="show a team's squad")
    p.add_argument("team", nargs="?")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_squad)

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
    p.add_argument("--all-events", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_play)

    p = sub.add_parser("season", parents=[common], help="simulate a season")
    p.add_argument("--sims", type=int, default=1000)
    p.add_argument("--playoff-spots", type=int, default=4)
    p.add_argument("--single", action="store_true")
    p.add_argument("--no-table", action="store_true")
    p.add_argument("--progress", action="store_true", help="show Monte Carlo progress")
    p.add_argument("--fast", action="store_true", help="fast scoreline simulation (no player progression)")
    p.add_argument("--save-state", help="save season result + player progression to JSON")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_season)

    p = sub.add_parser("playoffs", parents=[common], help="simulate playoffs")
    p.add_argument("--teams", help="comma-separated seeded team names (best seed first)")
    p.add_argument("--best-of", type=int, default=7)
    p.add_argument("--sims", type=int, default=1000)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_playoffs)

    p = sub.add_parser("cup", parents=[common], help="alias for playoffs (football-sim style command name)")
    p.add_argument("--teams", help="comma-separated seeded team names (best seed first)")
    p.add_argument("--best-of", type=int, default=7)
    p.add_argument("--sims", type=int, default=1000)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_playoffs)

    p = sub.add_parser("serve", help="start local web UI")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8002)
    p.add_argument("--open", action="store_true")
    p.set_defaults(func=cmd_serve)

    p = sub.add_parser("ui", help="start local web UI and open browser")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8002)
    p.add_argument("--no-open", action="store_true")
    p.set_defaults(func=cmd_ui)

    return parser


def _load_teams(args: argparse.Namespace) -> list[Team]:
    if getattr(args, "teams_csv", None):
        players = getattr(args, "players_csv", None)
        if not players:
            candidate = Path(args.teams_csv).with_name("players.csv")
            players = str(candidate) if candidate.exists() else None
        teams = load_teams_csv(args.teams_csv, players)
    else:
        teams = build_sample_teams()
    state = getattr(args, "state", None)
    if state:
        _apply_state_file(teams, state)
    return teams


def _model(teams: list[Team], ruleset_name: str) -> GameModel:
    return GameModel.from_teams({t.name: t for t in teams}, ruleset=get_ruleset(ruleset_name))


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
    rs = get_ruleset(args.ruleset)
    if args.json:
        print(json.dumps({"ruleset": rs.name, "teams": [{"name": t.name, "offense": t.offense, "defense": t.defense, "pace": t.pace, "roster_size": len(t.players)} for t in teams]}, indent=2))
        return 0
    print(f"Ruleset: {rs.label}")
    rows = [[t.name, f"{t.offense:.1f}", f"{t.defense:.1f}", f"{t.pace:.1f}", len(t.players)] for t in teams]
    print(_table(["Team", "OffRtg", "DefRtg", "Pace", "Roster"], rows, right={1, 2, 3, 4}))
    return 0


def cmd_squad(args: argparse.Namespace) -> int:
    teams = _load_teams(args)
    names = [t.name for t in teams]
    if not args.team:
        raise ValueError("team name is required (or pass a number from `teams`)")
    name = _resolve_team(args.team, names)
    team = next(t for t in teams if t.name == name)
    if args.json:
        print(json.dumps({"team": team.name, "players": [p.as_dict() for p in team.players]}, indent=2))
        return 0
    print(name)
    if not team.players:
        print("No players loaded. Pass --players-csv or use demo teams.")
        return 0
    rows = [[p.name, p.position, f"{p.overall:.2f}", f"{p.offense:.2f}", f"{p.defense:.2f}", f"{p.shooting:.2f}", f"{p.form:.2f}", f"{p.fitness:.2f}", "Y" if p.injured else ""] for p in sorted(team.players, key=lambda x: (-x.overall, x.name))]
    print(_table(["Player", "Pos", "Ovr", "Off", "Def", "Shot", "Form", "Fit", "Inj"], rows, right={2,3,4,5,6,7}))
    return 0


def cmd_match(args: argparse.Namespace) -> int:
    teams = _load_teams(args)
    rs = get_ruleset(args.ruleset)
    names = [t.name for t in teams]
    home, away = _pick_two(args, names)
    sim = GameSimulator(_model(teams, rs.name), rng=make_rng(args.seed), ruleset=rs)
    forecast = sim.forecast(home, away, neutral=args.neutral, samples=min(max(args.sims, 1000), 20000))
    summary = sim.simulate_many(home, away, args.sims, neutral=args.neutral) if args.sims > 0 else None
    if args.json:
        payload = {"ruleset": rs.name, "forecast": forecast.as_dict()}
        if summary:
            payload["monte_carlo"] = summary.as_dict()
        print(json.dumps(payload, indent=2))
        return 0
    print(f"{home} vs {away} ({rs.label})" + (" [neutral]" if args.neutral else ""))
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
    rs = get_ruleset(args.ruleset)
    names = [t.name for t in teams]
    home, away = _pick_two(args, names)
    team_map = {t.name: t for t in teams}
    result = PlayByPlaySimulator(_model(teams, rs.name), team_map, rng=make_rng(args.seed), ruleset=rs).simulate(home, away, neutral=args.neutral)
    if args.json:
        print(json.dumps(_result_dict(result, ruleset=rs.name), indent=2))
        return 0
    print(f"{result.home} {result.home_points}-{result.away_points} {result.away}{' (OT)' if result.overtime_periods else ''}  [{rs.label}]")
    print()
    for side in ("home", "away"):
        team_stats = result.stats.get(side, {})
        totals = team_stats.get("totals", {})
        print(f"{team_stats.get('team', side)} totals: {totals.get('points', 0)} pts, {totals.get('rebounds', 0)} reb, {totals.get('assists', 0)} ast, {totals.get('turnovers', 0)} tov, {totals.get('fouls', 0)} fouls")
        rows = []
        for p in team_stats.get("players", [])[:8]:
            if p.get("points") or p.get("rebounds") or p.get("assists") or p.get("minutes"):
                rows.append([p["name"], p["position"], p.get("minutes", 0), p["points"], p["rebounds"], p["assists"], p["fg"], p["tp"], p["ft"], p.get("fouls", 0)])
        if rows:
            print(_table(["Player", "Pos", "Min", "Pts", "Reb", "Ast", "FG", "3P", "FT", "PF"], rows, right={2, 3, 4, 5, 9}))
        print()
    print("Key events")
    interesting = {"three", "two", "free_throws", "period_end", "final", "foul_out", "block", "substitution"}
    for e in result.events:
        if args.all_events or (e.kind in interesting and (e.points or e.kind in {"period_end", "final", "foul_out", "block", "substitution"})):
            who = f" {e.player}" if e.player else ""
            detail = f" — {e.detail}" if e.detail else ""
            print(f"{e.minute:>3}' {e.team:<22} {e.kind:<12}{who}{detail}")
    return 0


def cmd_season(args: argparse.Namespace) -> int:
    teams = _load_teams(args)
    rs = get_ruleset(args.ruleset)
    sim = SeasonSimulator(_model(teams, rs.name), teams, rng=make_rng(args.seed), double=not args.single, ruleset=rs)
    result = sim.simulate(include_results=False, use_playbyplay=not args.fast)
    progress = _progress_printer if getattr(args, 'progress', False) else None
    projections = sim.monte_carlo(args.sims, playoff_spots=args.playoff_spots, progress=progress) if args.sims > 0 else []
    if args.save_state:
        _save_season_state(args.save_state, result, ruleset=rs.name)
    if args.json:
        payload = {"ruleset": rs.name, "season": result.as_dict(), "projections": [p.as_dict() for p in projections], "simulations": args.sims}
        if args.save_state:
            payload["saved_state"] = args.save_state
        print(json.dumps(payload, indent=2))
        return 0
    print(f"Ruleset: {rs.label}")
    if not args.no_table:
        print("Standings")
        rows = [[i + 1, r.team, r.won, r.lost, f"{r.win_pct:.3f}", r.points_for, r.points_against, f"{r.point_diff:+d}"] for i, r in enumerate(result.table)]
        print(_table(["#", "Team", "W", "L", "PCT", "PF", "PA", "Diff"], rows, right={0, 2, 3, 4, 5, 6, 7}))
        print()
        _print_player_leaders(result)
        print()
    if projections:
        print(f"Projections ({args.sims:,} sims)")
        rows = [[i + 1, p.team, _pct(p.title_probability), _pct(p.playoff_probability), f"{p.average_wins:.1f}", f"{p.average_losses:.1f}", f"{p.average_point_diff:+.1f}"] for i, p in enumerate(projections)]
        print(_table(["#", "Team", "Title", "Playoffs", "Avg W", "Avg L", "Avg Diff"], rows, right={0, 2, 3, 4, 5, 6}))
    if args.save_state:
        print()
        print(f"Saved season state to {args.save_state}")
    return 0


def cmd_playoffs(args: argparse.Namespace) -> int:
    teams = _load_teams(args)
    rs = get_ruleset(args.ruleset)
    names = [n.strip() for n in args.teams.split(",") if n.strip()] if args.teams else [t.name for t in teams]
    ps = PlayoffSimulator(_model(teams, rs.name), rng=make_rng(args.seed), ruleset=rs)
    probs = ps.champion_probabilities(names, args.sims, best_of=args.best_of) if args.sims > 0 else []
    if args.json:
        print(json.dumps({"ruleset": rs.name, "teams": names, "best_of": args.best_of, "champion_probabilities": probs}, indent=2))
        return 0
    print(f"Playoff bracket ({len(names)} teams, best-of-{args.best_of}, {rs.label})")
    print()
    for row in probs:
        print(f"{row['team']:<24} title {_pct(row['champion_probability'])}  wins {row['wins']}")
    return 0


def cmd_career(args: argparse.Namespace) -> int:
    from .sim.career import Career

    if args.state and Path(args.state).exists():
        career = Career.load(args.state, rng=make_rng(args.seed))
    else:
        career = Career.from_packs(
            pack=args.pack,
            data_dir=getattr(args, "data_dir", None),
            rng=make_rng(args.seed),
        )
    reports: list[dict[str, Any]] = []
    for _ in range(max(1, int(args.seasons))):
        label = career.season_label
        if career.phase == "regular":
            career.play_regular_season()
        leader = career.standings()[0]
        if career.phase == "playoffs":
            playoffs = career.run_playoffs()
        else:
            playoffs = career.playoffs or {}
        report = {
            "season": label,
            "best_record": leader["team"],
            "best_wins": leader["wins"],
            "best_losses": leader["losses"],
            "champion": playoffs.get("champion"),
            "runner_up": playoffs.get("runner_up"),
            "finals_mvp": playoffs.get("finals_mvp"),
        }
        if career.phase == "offseason":
            career.run_offseason()
        reports.append(report)
    if args.state:
        career.save(args.state)
    if args.json:
        print(json.dumps({"seasons": reports, "summary": career.summary()}, indent=2))
        return 0
    if reports:
        rows = [
            [
                row["season"],
                row["champion"] or "",
                row["runner_up"] or "",
                row["finals_mvp"] or "",
                f"{row['best_record']} {row['best_wins']}-{row['best_losses']}",
            ]
            for row in reports
        ]
        print(_table(["Season", "Champion", "Runner-up", "Finals MVP", "Best record"], rows))
    if args.state:
        print()
        print(f"Saved career to {args.state}")
    return 0


def cmd_packs(args: argparse.Namespace) -> int:
    from .data.packs import load_index

    index = load_index(getattr(args, "data_dir", None))
    if args.json:
        print(json.dumps(index, indent=2))
        return 0
    leagues = index.get("leagues", [])
    if not leagues:
        print("No bundled packs found.")
        return 0
    print("Leagues")
    rows = [
        [
            row.get("id", ""),
            row.get("name", ""),
            row.get("country", "") or "",
            row.get("level", "") or "",
            row.get("season", "") or "",
            row.get("teams", "") or "",
            row.get("players", "") or "",
        ]
        for row in leagues
    ]
    print(
        _table(
            ["ID", "Name", "Country", "Level", "Season", "Teams", "Players"],
            rows,
            right={3, 5, 6},
        )
    )
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    from .web import serve
    serve(host=args.host, port=args.port, open_browser=args.open)
    return 0


def cmd_ui(args: argparse.Namespace) -> int:
    from .web import serve
    serve(host=args.host, port=args.port, open_browser=not args.no_open)
    return 0


def _print_player_leaders(result) -> None:
    stats = getattr(result, "player_stats", []) or []
    if not stats:
        return
    top = sorted(stats, key=lambda p: (-p.points, -p.assists, p.minutes))[:10]
    rows = [[p.name, p.team, p.points, p.rebounds, p.assists, p.minutes, f"{p.form:.2f}", f"{p.fitness:.2f}"] for p in top if p.points or p.assists or p.rebounds]
    if rows:
        print("Top players (progression)")
        print(_table(["Player", "Team", "Pts", "Reb", "Ast", "Min", "Form", "Fit"], rows, right={2, 3, 4, 5, 6, 7}))


def _save_season_state(path: str | Path, result, ruleset: str) -> None:
    payload = {
        "type": "basketball_season_state",
        "ruleset": ruleset,
        "teams": [t.as_dict() for t in result.teams],
        "sample_season": result.as_dict(),
    }
    Path(path).write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _apply_state_file(teams: list[Team], state_path: str) -> list[Team]:
    payload = json.loads(Path(state_path).read_text(encoding="utf-8"))
    state_teams = payload.get("teams", [])
    by_name = {t.get("name"): t for t in state_teams}
    for team in teams:
        st = by_name.get(team.name)
        if not st:
            continue
        team.offense = float(st.get("offense", team.offense))
        team.defense = float(st.get("defense", team.defense))
        team.pace = float(st.get("pace", team.pace))
        players_state = {p.get("name"): p for p in st.get("players", [])}
        if players_state and team.players:
            for p in team.players:
                sp = players_state.get(p.name)
                if not sp:
                    continue
                p.form = float(sp.get("form", p.form))
                p.fitness = float(sp.get("fitness", p.fitness))
                p.injured = bool(sp.get("injured", p.injured))
                p.minutes = int(sp.get("minutes", p.minutes))
        elif st.get("players") and not team.players:
            team.players = [Player.from_dict(sp) for sp in st.get("players", [])]
    return teams


def _result_dict(result, ruleset: str) -> dict[str, Any]:
    return {
        "ruleset": ruleset,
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


def _progress_printer(done: int, total: int) -> None:
    pct = 100 * done / total if total else 100
    end = "\n" if done == total else ""
    print(f"\rSimulating seasons: {done}/{total} ({pct:5.1f}%)", end=end, flush=True)


def _pct(x: float) -> str:
    return f"{100 * x:.1f}%"


if __name__ == "__main__":
    raise SystemExit(main())
