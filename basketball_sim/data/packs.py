"""Bundled data packs.

A pack is a folder under ``data/leagues/<pack_id>`` containing ``teams.csv``,
``players.csv`` and an optional ``meta.json``.  The pack index at
``data/index.json`` lists every bundled season.  Packs are read-only: the
career engine copies everything it needs into memory (or into a save file).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .csv_source import load_teams_csv
from .models import Team

PACKAGE_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA_DIR = PACKAGE_ROOT / "data"


def data_dir(base: str | Path | None = None) -> Path:
    """Resolve the data directory.

    Priority: explicit argument, ``BASKETBALL_SIM_DATA`` environment variable,
    the repository's bundled ``data/`` directory, then ``./data``.
    """
    if base:
        return Path(base)
    env = os.environ.get("BASKETBALL_SIM_DATA")
    if env:
        return Path(env)
    if DEFAULT_DATA_DIR.exists():
        return DEFAULT_DATA_DIR
    return Path.cwd() / "data"


def load_index(base: str | Path | None = None) -> dict[str, Any]:
    root = data_dir(base)
    path = root / "index.json"
    if not path.exists():
        return {"leagues": [], "competitions": []}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"leagues": [], "competitions": []}
    if not isinstance(payload, dict):
        return {"leagues": [], "competitions": []}
    payload.setdefault("leagues", [])
    payload.setdefault("competitions", [])
    return payload


def leagues_dir(base: str | Path | None = None) -> Path:
    return data_dir(base) / "leagues"


def resolve_pack(name: str, base: str | Path | None = None) -> Path:
    """Resolve a league pack by id, folder name or display name."""
    root = leagues_dir(base)
    raw = str(name).strip()
    if not raw:
        raise ValueError("pack name cannot be empty")
    direct = root / raw
    if direct.is_dir():
        return direct
    index = load_index(base)
    lowered = raw.lower()
    for item in index.get("leagues", []):
        if lowered in {str(item.get("id", "")).lower(), str(item.get("name", "")).lower()}:
            candidate = root / str(item.get("id"))
            if candidate.is_dir():
                return candidate
    if root.is_dir():
        for candidate in root.iterdir():
            if candidate.is_dir() and candidate.name.lower() == lowered:
                return candidate
    available = ", ".join(sorted(p.name for p in root.iterdir() if p.is_dir())[:16]) if root.is_dir() else ""
    raise FileNotFoundError(f"unknown league pack {name!r}. Available: {available or 'none'}")


def load_pack(name: str, base: str | Path | None = None) -> tuple[list[Team], dict[str, Any]]:
    pack_dir = resolve_pack(name, base)
    teams_path = pack_dir / "teams.csv"
    if not teams_path.exists():
        raise FileNotFoundError(f"{teams_path} does not exist")
    players_path = pack_dir / "players.csv"
    teams = load_teams_csv(teams_path, players_path if players_path.exists() else None)
    meta: dict[str, Any] = {
        "id": pack_dir.name,
        "name": pack_dir.name,
        "kind": "league",
        "path": str(pack_dir),
    }
    meta_path = pack_dir / "meta.json"
    if meta_path.exists():
        meta.update(json.loads(meta_path.read_text(encoding="utf-8")))
    return teams, meta


def latest_season_marker(index: dict[str, Any] | None = None) -> str:
    """Newest four-digit season start year present in the index."""
    payload = index if index is not None else load_index()
    markers = sorted(
        {
            str(item.get("season", ""))[:4]
            for item in payload.get("leagues", [])
            if str(item.get("season", ""))[:4].isdigit()
        }
    )
    return markers[-1] if markers else ""


def available_leagues(base: str | Path | None = None) -> list[dict[str, Any]]:
    """Convenience view of the league index with pack paths resolved."""
    index = load_index(base)
    rows: list[dict[str, Any]] = []
    for item in index.get("leagues", []):
        row = dict(item)
        row.setdefault("kind", "league")
        rows.append(row)
    return rows
