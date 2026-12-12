"""Build the real NBA data pack from ESPN's public JSON endpoints.

The pack is a snapshot: teams, current-season standings, full rosters and each
player's current-season averages.  Ratings are derived deterministically from
those averages so the simulation stays dependency-free and reproducible.

Usage::

    python3 tools/build_nba_data.py
    python3 tools/build_nba_data.py --refresh --season 2027

Network payloads are cached under ``tools/cache/`` (git-ignored) so re-runs are
fast and offline-safe once the first build has completed.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = ROOT / "data"
DEFAULT_CACHE = Path(__file__).resolve().parent / "cache"

UA = {"User-Agent": "basketball-sim data builder (+https://github.com/rannvijay11)"}
BASE = "https://site.api.espn.com/apis"
COMMON = "https://site.api.espn.com/apis/common/v3"

# Stable NBA alignment (30 teams).  Used for conference/division labels and
# schedule construction; it is not fetched because ESPN's teams feed omits it.
DIVISIONS: dict[str, tuple[str, str]] = {
    "BOS": ("East", "Atlantic"), "BKN": ("East", "Atlantic"), "NY": ("East", "Atlantic"),
    "PHI": ("East", "Atlantic"), "TOR": ("East", "Atlantic"),
    "CHI": ("East", "Central"), "CLE": ("East", "Central"), "DET": ("East", "Central"),
    "IND": ("East", "Central"), "MIL": ("East", "Central"),
    "ATL": ("East", "Southeast"), "CHA": ("East", "Southeast"), "MIA": ("East", "Southeast"),
    "ORL": ("East", "Southeast"), "WSH": ("East", "Southeast"),
    "DEN": ("West", "Northwest"), "MIN": ("West", "Northwest"), "OKC": ("West", "Northwest"),
    "POR": ("West", "Northwest"), "UTAH": ("West", "Northwest"),
    "GS": ("West", "Pacific"), "LAC": ("West", "Pacific"), "LAL": ("West", "Pacific"),
    "PHX": ("West", "Pacific"), "SAC": ("West", "Pacific"),
    "DAL": ("West", "Southwest"), "HOU": ("West", "Southwest"), "MEM": ("West", "Southwest"),
    "NO": ("West", "Southwest"), "SA": ("West", "Southwest"),
}


def fetch_json(url: str, cache_key: str, cache_dir: Path, refresh: bool, optional: bool = False) -> Any:
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir / (re.sub(r"[^A-Za-z0-9_.-]+", "_", cache_key)[:180] + ".json")
    if path.exists() and not refresh:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    last_error: Exception | None = None
    for attempt in range(4):
        try:
            request = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(request, timeout=45) as response:
                payload = json.load(response)
            path.write_text(json.dumps(payload), encoding="utf-8")
            return payload
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code in {400, 403, 404}:
                if optional:
                    return {}
                raise RuntimeError(f"failed to fetch {url}: {exc}") from exc
            time.sleep(0.8 * (attempt + 1))
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            last_error = exc
            time.sleep(0.8 * (attempt + 1))
    if optional:
        return {}
    raise RuntimeError(f"failed to fetch {url}: {last_error}")


def stat_value(stats: list[dict[str, Any]], name: str, default: float = 0.0) -> float:
    for item in stats:
        if item.get("name") == name:
            try:
                return float(item.get("value", default))
            except (TypeError, ValueError):
                return default
    return default


def split_made_attempted(value: str | None) -> tuple[float, float]:
    if not value:
        return 0.0, 0.0
    match = re.match(r"\s*([0-9.]+)\s*-\s*([0-9.]+)\s*$", str(value))
    if not match:
        try:
            made = float(value)
        except (TypeError, ValueError):
            return 0.0, 0.0
        return made, 0.0
    return float(match.group(1)), float(match.group(2))


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def position_from(raw: str, height_inches: float, apg: float, rpg: float) -> str:
    raw = (raw or "").upper()
    has_g = "G" in raw
    has_f = "F" in raw
    has_c = "C" in raw
    if has_c and not has_g:
        return "C"
    if has_g and not has_f and not has_c:
        return "PG" if apg >= 4.4 else "SG"
    if has_f and not has_g and not has_c:
        if height_inches >= 82 or rpg >= 8.0:
            return "PF"
        return "SF"
    # Hybrids: use size then skill.
    if height_inches >= 83:
        return "C"
    if height_inches >= 80:
        return "PF" if rpg >= 5.5 else "SF"
    return "PG" if apg >= 4.5 else "SG"


def player_ratings(stats: dict[str, float], position: str, league: dict[str, float]) -> dict[str, float]:
    ppg = stats["ppg"]
    rpg = stats["rpg"]
    apg = stats["apg"]
    spg = stats["spg"]
    bpg = stats["bpg"]
    mpg = stats["mpg"]
    fg = stats["fg"]
    tp = stats["tp"]
    ft = stats["ft"]

    def ratio(value: float, mean: float, floor: float = 0.05) -> float:
        return value / max(floor, mean)

    offense = 0.62 + 0.38 * ratio(ppg, league["ppg"]) + 0.05 * ((fg - 0.45) / 0.05)
    shooting = (
        0.78
        + 0.15 * ((tp - 0.35) / 0.05)
        + 0.10 * ((ft - 0.78) / 0.08)
        + 0.06 * ((fg - 0.45) / 0.05)
    )
    rebounding = 0.72 + 0.28 * ratio(rpg, league["rpg"])
    playmaking = 0.72 + 0.26 * ratio(apg, league["apg"])
    defense = 0.80 + 0.08 * ((spg - league["spg"]) / 0.35) + 0.06 * ((bpg - league["bpg"]) / 0.32)
    stamina = 0.80 + 0.35 * clamp(mpg / 36.0, 0.0, 1.3)

    # Positional rebounding/playmaking nudges keep archetypes believable.
    if position in {"PF", "C"}:
        rebounding += 0.04
    if position in {"PG", "SG"}:
        playmaking += 0.04

    return {
        "offense": round(clamp(offense, 0.70, 1.60), 3),
        "defense": round(clamp(defense, 0.70, 1.30), 3),
        "shooting": round(clamp(shooting, 0.70, 1.50), 3),
        "rebounding": round(clamp(rebounding, 0.70, 1.45), 3),
        "playmaking": round(clamp(playmaking, 0.70, 1.55), 3),
        "stamina": round(clamp(stamina, 0.75, 1.30), 3),
    }


def overall_from(ratings: dict[str, float]) -> float:
    return (
        0.38 * ratings["offense"]
        + 0.22 * ratings["shooting"]
        + 0.18 * ratings["playmaking"]
        + 0.12 * ratings["defense"]
        + 0.10 * ratings["rebounding"]
    )


def salary_for(overall: float, age: int) -> int:
    base = overall
    if base >= 1.30:
        salary = 48_000_000
    elif base <= 0.80:
        salary = 1_100_000
    else:
        salary = int(1_100_000 + (base - 0.80) * 62_000_000)
    # Veterans get a small premium, teenagers a small discount.
    if 27 <= age <= 31:
        salary = int(salary * 1.05)
    elif age and age <= 21:
        salary = int(salary * 0.80)
    return int(clamp(salary, 1_100_000, 55_000_000))


def contract_years_for(player_id: str) -> int:
    return 1 + (sum(ord(c) for c in player_id) % 4)


def build(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    cache_dir = Path(args.cache_dir)
    season_year = int(args.season)
    season_label = args.season_label
    pack_id = args.pack_id
    workers = max(1, int(args.workers))

    print(f"Fetching NBA {season_label} teams...")
    teams_payload = fetch_json(
        f"{BASE}/site/v2/sports/basketball/nba/teams", "nba_teams", cache_dir, args.refresh
    )
    raw_teams = teams_payload["sports"][0]["leagues"][0]["teams"]
    teams: list[dict[str, Any]] = [row["team"] for row in raw_teams]
    print(f"  {len(teams)} teams")

    print("Fetching standings...")
    standings_payload = fetch_json(
        f"{BASE}/v2/sports/basketball/nba/standings?season={season_year}",
        f"nba_standings_{season_year}",
        cache_dir,
        args.refresh,
    )
    standings: dict[str, dict[str, float]] = {}
    conference_of: dict[str, str] = {}
    for conference in standings_payload.get("children", []):
        conf_name = str(conference.get("name", "")).replace(" Conference", "").strip()
        entries = conference.get("standings", {}).get("entries", [])
        for entry in entries:
            team_id = str(entry.get("team", {}).get("id", ""))
            stats = entry.get("stats", [])
            standings[team_id] = {
                "wins": stat_value(stats, "wins"),
                "losses": stat_value(stats, "losses"),
                "ppg": stat_value(stats, "avgPointsFor", 114.5),
                "opp_ppg": stat_value(stats, "avgPointsAgainst", 114.5),
                "diff": stat_value(stats, "differential"),
            }
            if conf_name:
                conference_of[team_id] = conf_name
    print(f"  {len(standings)} standings entries")

    def fetch_team_bundle(team: dict[str, Any]) -> tuple[str, dict[str, Any], dict[str, Any]]:
        team_id = str(team["id"])
        stats = fetch_json(
            f"{BASE}/site/v2/sports/basketball/nba/teams/{team_id}/statistics",
            f"nba_team_stats_{team_id}_{season_year}",
            cache_dir,
            args.refresh,
        )
        roster = fetch_json(
            f"{BASE}/site/v2/sports/basketball/nba/teams/{team_id}/roster?season={season_year}",
            f"nba_roster_{team_id}_{season_year}",
            cache_dir,
            args.refresh,
        )
        return team_id, stats, roster

    print("Fetching team statistics and rosters...")
    team_stats: dict[str, dict[str, float]] = {}
    rosters: dict[str, list[dict[str, Any]]] = {}
    with ThreadPoolExecutor(max_workers=min(workers, 10)) as pool:
        futures = {pool.submit(fetch_team_bundle, team): team for team in teams}
        for future in as_completed(futures):
            team = futures[future]
            team_id, stats_payload, roster_payload = future.result()
            categories = stats_payload.get("results", {}).get("stats", {}).get("categories", [])
            values: dict[str, float] = {}
            for category in categories:
                for item in category.get("stats", []):
                    try:
                        values[str(item.get("name"))] = float(item.get("value", 0.0))
                    except (TypeError, ValueError):
                        continue
            fga = values.get("avgFieldGoalsAttempted", 0.0)
            fta = values.get("avgFreeThrowsAttempted", 0.0)
            oreb = values.get("avgOffensiveRebounds", 0.0)
            tov = values.get("avgTurnovers", 0.0)
            pace = fga + 0.44 * fta - oreb + tov if fga else 99.5
            values["pace"] = pace if pace > 80 else 99.5
            team_stats[team_id] = values
            rosters[team_id] = list(roster_payload.get("athletes", []))
            print(f"  {team.get('abbreviation', team_id)}: {len(rosters[team_id])} players")

    athletes: list[tuple[str, str, dict[str, Any]]] = []
    for team in teams:
        team_id = str(team["id"])
        for athlete in rosters.get(team_id, []):
            athlete_id = str(athlete.get("id", ""))
            if athlete_id:
                athletes.append((athlete_id, team_id, athlete))
    print(f"Fetching current-season stats for {len(athletes)} players...")

    def fetch_athlete(athlete: dict[str, Any]) -> tuple[str, Any]:
        athlete_id = str(athlete["id"])
        return athlete_id, fetch_json(
            f"{COMMON}/sports/basketball/nba/athletes/{athlete_id}/stats",
            f"nba_athlete_stats_{athlete_id}_{season_year}",
            cache_dir,
            args.refresh,
            optional=True,
        )

    athlete_stats: dict[str, Any] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(fetch_athlete, athlete) for _, _, athlete in athletes]
        done = 0
        for future in as_completed(futures):
            athlete_id, payload = future.result()
            athlete_stats[athlete_id] = payload
            done += 1
            if done % 100 == 0 or done == len(futures):
                print(f"  {done}/{len(futures)}")

    def current_entry(payload: dict[str, Any], team_id: str) -> tuple[dict[str, float], dict[str, str]]:
        categories = payload.get("categories") or []
        if not categories:
            return {}, {}
        category = categories[0]
        names = list(category.get("names") or [])
        entries = list(category.get("statistics") or [])
        candidates = [e for e in entries if int(e.get("season", {}).get("year", 0) or 0) == season_year]
        if not candidates:
            candidates = entries[-1:]
        # Prefer the entry from the player's current team when he was traded.
        matching = [e for e in candidates if str(e.get("teamId", "")) == team_id]
        chosen = (matching or candidates)[-1] if (matching or candidates) else {}
        raw = chosen.get("stats") or []
        values = {name: raw[i] for i, name in enumerate(names) if i < len(raw)}
        return values, {"season": str(chosen.get("season", {}).get("displayName", ""))}

    all_player_rows: list[dict[str, Any]] = []
    raw_metric_rows: list[dict[str, float]] = []
    for athlete_id, team_id, athlete in athletes:
        payload = athlete_stats.get(athlete_id, {})
        values, _meta = current_entry(payload, team_id)
        fgm, fga = split_made_attempted(values.get("avgFieldGoalsMade-avgFieldGoalsAttempted"))
        tpm, tpa = split_made_attempted(values.get("avgThreePointFieldGoalsMade-avgThreePointFieldGoalsAttempted"))
        ftm, fta = split_made_attempted(values.get("avgFreeThrowsMade-avgFreeThrowsAttempted"))
        stats = {
            "gp": int(float(values.get("gamesPlayed", 0) or 0)),
            "gs": int(float(values.get("gamesStarted", 0) or 0)),
            "mpg": float(values.get("avgMinutes", 0) or 0),
            "ppg": float(values.get("avgPoints", 0) or 0),
            "rpg": float(values.get("avgRebounds", 0) or 0),
            "apg": float(values.get("avgAssists", 0) or 0),
            "spg": float(values.get("avgSteals", 0) or 0),
            "bpg": float(values.get("avgBlocks", 0) or 0),
            "tov": float(values.get("avgTurnovers", 0) or 0),
            "fg": float(values.get("fieldGoalPct", 0) or 0) / 100.0,
            "tp": float(values.get("threePointFieldGoalPct", 0) or 0) / 100.0,
            "ft": float(values.get("freeThrowPct", 0) or 0) / 100.0,
            "fgm": fgm,
            "fga": fga,
            "tpm": tpm,
            "tpa": tpa,
            "ftm": ftm,
            "fta": fta,
        }
        height = float(athlete.get("height", 0) or 0)
        position_raw = str(athlete.get("position", {}).get("abbreviation", "F"))
        position = position_from(position_raw, height, stats["apg"], stats["rpg"])
        if stats["gp"] == 0:
            # Rookies and end-of-bench players often have no current-season
            # averages yet.  Give them a modest, position-aware baseline so
            # they are still selectable and developable in career mode.
            age_hint = int(athlete.get("age", 22) or 22)
            base = 1.0 if age_hint <= 22 else 0.92
            stats.update(
                {
                    "mpg": 14.0,
                    "ppg": 5.5 * base,
                    "rpg": (4.5 if position in {"PF", "C"} else 2.5) * base,
                    "apg": (3.0 if position in {"PG", "SG"} else 1.5) * base,
                    "spg": 0.5,
                    "bpg": (0.6 if position in {"PF", "C"} else 0.2),
                    "tov": 1.0,
                    "fg": 0.44,
                    "tp": 0.33,
                    "ft": 0.74,
                }
            )
        all_player_rows.append(
            {
                "team_id": team_id,
                "athlete": athlete,
                "stats": stats,
                "position": position,
            }
        )
        if stats["gp"] >= 5:
            raw_metric_rows.append(stats)

    def mean(key: str) -> float:
        if not raw_metric_rows:
            return 1.0
        return sum(row[key] for row in raw_metric_rows) / len(raw_metric_rows)

    league = {
        "ppg": max(1.0, mean("ppg")),
        "rpg": max(0.5, mean("rpg")),
        "apg": max(0.5, mean("apg")),
        "spg": max(0.1, mean("spg")),
        "bpg": max(0.1, mean("bpg")),
        "mpg": max(1.0, mean("mpg")),
    }
    print(
        "League averages: "
        + ", ".join(f"{k}={v:.2f}" for k, v in league.items())
    )

    pack_dir = data_dir / "leagues" / pack_id
    pack_dir.mkdir(parents=True, exist_ok=True)

    team_rows: list[dict[str, Any]] = []
    player_rows: list[dict[str, Any]] = []
    team_by_id = {str(team["id"]): team for team in teams}
    for team in sorted(teams, key=lambda t: str(t.get("displayName", ""))):
        team_id = str(team["id"])
        abbreviation = str(team.get("abbreviation", "")).upper()
        conf, division = DIVISIONS.get(abbreviation, (conference_of.get(team_id, ""), ""))
        conf = conf.replace("Eastern", "East").replace("Western", "West")
        leaderboard = standings.get(team_id, {})
        values = team_stats.get(team_id, {})
        logo = ""
        for candidate in team.get("logos", []):
            rel = candidate.get("rel", [])
            if "default" in rel and "dark" not in rel:
                logo = str(candidate.get("href", ""))
                break
        if not logo and team.get("logos"):
            logo = str(team["logos"][0].get("href", ""))
        team_rows.append(
            {
                "team_id": team_id,
                "name": str(team.get("displayName", "")),
                "abbreviation": abbreviation,
                "city": str(team.get("location", "")),
                "conference": conf,
                "division": division,
                "offense": round(float(leaderboard.get("ppg", 114.5)), 2),
                "defense": round(float(leaderboard.get("opp_ppg", 114.5)), 2),
                "pace": round(float(values.get("pace", 99.5)), 2),
                "color": "#" + str(team.get("color", "")),
                "logo": logo,
                "wins": int(leaderboard.get("wins", 0)),
                "losses": int(leaderboard.get("losses", 0)),
            }
        )
        for row in sorted(
            (r for r in all_player_rows if r["team_id"] == team_id),
            key=lambda r: (-r["stats"]["ppg"], -r["stats"]["mpg"], str(r["athlete"].get("displayName", ""))),
        ):
            athlete = row["athlete"]
            stats = row["stats"]
            ratings = player_ratings(stats, row["position"], league)
            overall = overall_from(ratings)
            age = int(athlete.get("age", 0) or 0)
            potential = clamp(overall + (0.10 if age and age <= 22 else 0.05 if age and age <= 25 else 0.01), overall, 1.55)
            name = str(athlete.get("displayName") or athlete.get("fullName") or "")
            player_id = str(athlete.get("id", ""))
            player_rows.append(
                {
                    "team_id": team_id,
                    "team": str(team.get("displayName", "")),
                    "player_id": player_id,
                    "name": name,
                    "position": row["position"],
                    "age": age,
                    "jersey": str(athlete.get("jersey", "") or ""),
                    "college": str((athlete.get("college") or {}).get("name", "") if isinstance(athlete.get("college"), dict) else athlete.get("college", "") or ""),
                    "country": "",
                    "offense": ratings["offense"],
                    "defense": ratings["defense"],
                    "shooting": ratings["shooting"],
                    "rebounding": ratings["rebounding"],
                    "playmaking": ratings["playmaking"],
                    "stamina": ratings["stamina"],
                    "form": 1.0,
                    "fitness": 1.0,
                    "injured": bool(athlete.get("injuries")),
                    "minutes": 0,
                    "games_played": stats["gp"],
                    "minutes_per_game": round(stats["mpg"], 2),
                    "points_per_game": round(stats["ppg"], 2),
                    "rebounds_per_game": round(stats["rpg"], 2),
                    "assists_per_game": round(stats["apg"], 2),
                    "steals_per_game": round(stats["spg"], 2),
                    "blocks_per_game": round(stats["bpg"], 2),
                    "turnovers_per_game": round(stats["tov"], 2),
                    "fg_pct": round(stats["fg"], 4),
                    "tp_pct": round(stats["tp"], 4),
                    "ft_pct": round(stats["ft"], 4),
                    "salary": salary_for(overall, age),
                    "contract_years": contract_years_for(player_id or name),
                    "potential": round(potential, 3),
                    "peak_age": 27,
                }
            )

    team_fields = [
        "team_id", "name", "abbreviation", "city", "conference", "division",
        "offense", "defense", "pace", "color", "logo", "wins", "losses",
    ]
    player_fields = [
        "team_id", "team", "player_id", "name", "position", "age", "jersey",
        "college", "country", "offense", "defense", "shooting", "rebounding",
        "playmaking", "stamina", "form", "fitness", "injured", "minutes",
        "games_played", "minutes_per_game", "points_per_game", "rebounds_per_game",
        "assists_per_game", "steals_per_game", "blocks_per_game", "turnovers_per_game",
        "fg_pct", "tp_pct", "ft_pct", "salary", "contract_years", "potential", "peak_age",
    ]

    import csv

    with (pack_dir / "teams.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=team_fields)
        writer.writeheader()
        writer.writerows(team_rows)
    with (pack_dir / "players.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=player_fields)
        writer.writeheader()
        writer.writerows(player_rows)

    meta = {
        "id": pack_id,
        "name": f"NBA ({season_label})",
        "country": "USA",
        "level": 1,
        "kind": "league",
        "season": season_label,
        "season_year": season_year,
        "teams": len(team_rows),
        "players": len(player_rows),
        "source": "ESPN public JSON (teams, standings, rosters, player season averages)",
        "source_url": "https://www.espn.com/nba/",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "notes": "Ratings and salaries are derived deterministically from current-season averages; they are simulation inputs, not official figures.",
        "league_logo": "https://a.espncdn.com/i/teamlogos/leagues/500/nba.png",
    }
    (pack_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    index_path = data_dir / "index.json"
    index = {"leagues": [], "competitions": []}
    if index_path.exists():
        try:
            existing = json.loads(index_path.read_text(encoding="utf-8"))
            if isinstance(existing, dict):
                index.update(existing)
        except (OSError, ValueError):
            pass
    entry = {
        "id": pack_id,
        "name": meta["name"],
        "country": meta["country"],
        "level": 1,
        "kind": "league",
        "season": season_label,
        "teams": len(team_rows),
        "players": len(player_rows),
        "source": meta["source"],
    }
    index["leagues"] = [row for row in index.get("leagues", []) if row.get("id") != pack_id] + [entry]
    index["leagues"].sort(key=lambda row: str(row.get("id", "")))
    index_path.write_text(json.dumps(index, indent=2), encoding="utf-8")

    print(f"Wrote {len(team_rows)} teams and {len(player_rows)} players to {pack_dir}")
    print(f"Updated {index_path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the real NBA pack from ESPN data")
    parser.add_argument("--season", type=int, default=2027, help="ESPN season year (2027 = 2026-27)")
    parser.add_argument("--season-label", default="2026-27")
    parser.add_argument("--pack-id", default="nba_2026_27")
    parser.add_argument("--data-dir", default=str(DEFAULT_DATA))
    parser.add_argument("--cache-dir", default=str(DEFAULT_CACHE))
    parser.add_argument("--workers", type=int, default=16)
    parser.add_argument("--refresh", action="store_true", help="ignore cached ESPN payloads")
    args = parser.parse_args(argv)
    return build(args)


if __name__ == "__main__":
    raise SystemExit(main())
