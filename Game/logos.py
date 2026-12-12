"""Logo lookup for the NBA manager career.

Every asset in ``Game/assets/logos`` is generated once by
:mod:`Game.tools.build_assets`; nothing here performs network access.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ASSETS_DIR = Path(__file__).resolve().parent / "assets" / "logos"


def _load_manifest(name: str) -> dict[str, str]:
    path = ASSETS_DIR / name
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): str(v) for k, v in payload.items()} if isinstance(payload, dict) else {}


TEAM_LOGOS: dict[str, str] = _load_manifest("teams.json")
LEAGUE_LOGOS: dict[str, str] = _load_manifest("leagues.json")


def _asset_url(relative: str | None) -> str | None:
    if not relative:
        return None
    return "/assets/logos/" + relative.lstrip("/")


def team_logo(name: str) -> str | None:
    """Return a browser URL for a team logo, or ``None`` when unavailable."""
    return _asset_url(TEAM_LOGOS.get(name))


def league_logo(league_id: str) -> str | None:
    """Return a browser URL for a league logo, keyed by pack id."""
    return _asset_url(LEAGUE_LOGOS.get(league_id))


def ensure_logo(kind: str, name: str) -> str | None:
    """Resolve a local logo URL by kind (``league`` or ``team``)."""
    return league_logo(name) if kind == "league" else team_logo(name)


def logo_sources() -> dict[str, Any]:
    """Attribution metadata written by the asset build step."""
    path = ASSETS_DIR / "sources.json"
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}
