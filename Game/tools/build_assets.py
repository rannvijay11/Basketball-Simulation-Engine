"""One-off build step that bundles real NBA team logos locally.

Usage::

    python -m Game.tools.build_assets

The script reads the bundled 2026-27 pack metadata, downloads each team logo
from ESPN's public CDN once, and writes the images plus manifest files under
``Game/assets/logos``.  Runtime code never touches the network; re-run this
only when the data pack or logo set changes.

ESPN team logos are trademarks of the NBA and its teams.  They are bundled
here for identification in a non-commercial simulation project; all rights
remain with the respective owners.
"""

from __future__ import annotations

import csv
import json
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
PACK_DIR = ROOT / "data" / "leagues" / "nba_2026_27"
ASSETS = ROOT / "Game" / "assets" / "logos"
CACHE = ROOT / "Game" / "tools" / ".cache"
USER_AGENT = "basketball-sim-asset-builder/1.0 (+https://github.com/rannvijay11/Basketball-Simulation-Engine)"


def _fetch(url: str, attempts: int = 3) -> bytes:
    CACHE.mkdir(parents=True, exist_ok=True)
    key = CACHE / (url.rsplit("/", 1)[-1] or "asset.img")
    if key.exists() and key.stat().st_size > 0:
        return key.read_bytes()
    last: Exception | None = None
    for attempt in range(attempts):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=30) as response:
                data = response.read()
            if data:
                key.write_bytes(data)
                return data
        except Exception as exc:  # pragma: no cover - network dependent
            last = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"failed to download {url}: {last}")


def _extension(url: str, data: bytes) -> str:
    suffix = Path(url.split("?")[0]).suffix.lower()
    if suffix in {".png", ".jpg", ".jpeg", ".webp", ".svg", ".gif"}:
        return suffix
    if data[:4] == b"\x89PNG":
        return ".png"
    if data[:2] == b"\xff\xd8":
        return ".jpg"
    return ".png"


def main() -> int:
    teams_csv = PACK_DIR / "teams.csv"
    meta_path = PACK_DIR / "meta.json"
    if not teams_csv.exists():
        print(f"error: missing {teams_csv}", file=sys.stderr)
        return 2
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    pack_id = meta.get("id") or PACK_DIR.name

    teams_dir = ASSETS / "teams"
    leagues_dir = ASSETS / "leagues"
    teams_dir.mkdir(parents=True, exist_ok=True)
    leagues_dir.mkdir(parents=True, exist_ok=True)

    team_manifest: dict[str, str] = {}
    sources: dict[str, Any] = {
        "provider": "ESPN",
        "provider_url": "https://www.espn.com/nba/",
        "note": (
            "Team and league logos are trademarks of the NBA and its teams. "
            "Bundled for identification in a non-commercial simulation; all rights "
            "remain with the respective owners. Ratings and salaries in the data "
            "pack are simulation inputs derived from public season averages."
        ),
        "teams": {},
        "leagues": {},
    }

    with teams_csv.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        name = row.get("name", "").strip()
        url = row.get("logo", "").strip()
        if not name or not url:
            continue
        data = _fetch(url)
        filename = row.get("abbreviation", "").strip().lower() or name.lower().replace(" ", "-")
        ext = _extension(url, data)
        relative = f"teams/{filename}{ext}"
        (ASSETS / relative).write_bytes(data)
        team_manifest[name] = relative
        sources["teams"][name] = {"url": url, "file": relative}
        print(f"team  {name:<26} -> {relative}")

    league_url = str(meta.get("league_logo") or "").strip()
    league_manifest: dict[str, str] = {}
    if league_url:
        data = _fetch(league_url)
        ext = _extension(league_url, data)
        relative = f"leagues/{pack_id}{ext}"
        (ASSETS / relative).write_bytes(data)
        league_manifest[pack_id] = relative
        sources["leagues"][pack_id] = {"url": league_url, "file": relative}
        print(f"league {pack_id:<25} -> {relative}")

    (ASSETS / "teams.json").write_text(json.dumps(team_manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (ASSETS / "leagues.json").write_text(json.dumps(league_manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (ASSETS / "sources.json").write_text(json.dumps(sources, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"\nBundled {len(team_manifest)} team logos and {len(league_manifest)} league logo(s) into {ASSETS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
