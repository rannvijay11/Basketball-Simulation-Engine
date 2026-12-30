"""NBA 27 web UI: an FM-style manager career served from localhost."""

from __future__ import annotations

import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from .career import ManagerCareer

DEFAULT_SAVE = Path(__file__).resolve().parent / "saves" / "career.json"

STATE: dict[str, Any] = {"career": None, "save": DEFAULT_SAVE}
LOCK = threading.RLock()


def _query(handler: BaseHTTPRequestHandler) -> dict[str, str]:
    parsed = urlparse(handler.path)
    return {key: values[0] for key, values in parse_qs(parsed.query).items()}


def _json(handler: BaseHTTPRequestHandler, status: int, payload: Any) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(body)


def _read_json(handler: BaseHTTPRequestHandler) -> dict[str, Any]:
    length = int(handler.headers.get("Content-Length") or 0)
    if not length:
        return {}
    try:
        payload = json.loads(handler.rfile.read(length).decode("utf-8"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def _career() -> ManagerCareer:
    career = STATE.get("career")
    if career is None:
        raise ValueError("no career loaded; create one first")
    return career


def _autosave(career: ManagerCareer) -> None:
    path = Path(STATE["save"])
    path.parent.mkdir(parents=True, exist_ok=True)
    career.save(path)


_TEAM_CATALOG: list[dict[str, Any]] | None = None


def _team_catalog() -> list[dict[str, Any]]:
    """List every playable team without requiring a loaded career."""
    global _TEAM_CATALOG
    if _TEAM_CATALOG is None:
        from .data import load_world

        world = load_world(seed=2027)
        rows: list[dict[str, Any]] = []
        for name in sorted(world.career.teams):
            team = world.career.teams[name]
            rows.append(
                {
                    "team": name,
                    "abbreviation": team.abbreviation,
                    "conference": team.conference,
                    "division": team.division,
                    "roster_size": len(team.players),
                    "average_overall": round(
                        sum(p.overall for p in team.players) / len(team.players), 3
                    )
                    if team.players
                    else 0.0,
                    "logo": world.team_logos.get(name),
                }
            )
        _TEAM_CATALOG = rows
    return _TEAM_CATALOG


def _serve_asset(handler: BaseHTTPRequestHandler, url_path: str) -> bool:
    suffix = url_path[len("/assets/"):]
    root = Path(__file__).resolve().parent / "assets"
    candidate = (root / suffix).resolve()
    if not candidate.is_relative_to(root.resolve()) or not candidate.is_file():
        return False
    content_types = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".svg": "image/svg+xml",
        ".gif": "image/gif",
    }
    body = candidate.read_bytes()
    handler.send_response(200)
    handler.send_header("Content-Type", content_types.get(candidate.suffix.lower(), "application/octet-stream"))
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "public, max-age=604800")
    handler.end_headers()
    handler.wfile.write(body)
    return True


INDEX_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Courtside 27 — NBA Career</title>
<style>
:root{
  --bg:#0b1020;--panel:#111a2e;--panel2:#16233c;--line:#24365a;--text:#eaf0ff;
  --muted:#8fa3c4;--accent:#ff9f45;--accent2:#4aa8ff;--good:#38e07b;--warn:#ffb347;
  --bad:#ff5c72;--gold:#ffd166;
}
*{box-sizing:border-box}
body{margin:0;font-family:Inter,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:
  radial-gradient(1200px 600px at 85% -10%,#3a2413 0%,transparent 60%),
  radial-gradient(900px 500px at -10% 10%,#122b4d 0%,transparent 55%),var(--bg);
  color:var(--text);min-height:100vh}
a{color:var(--accent2);text-decoration:none}
.top{display:flex;align-items:center;gap:14px;padding:14px 22px;border-bottom:1px solid var(--line);
  background:rgba(9,15,28,.88);backdrop-filter:blur(10px);position:sticky;top:0;z-index:20}
.brand{font-weight:800;letter-spacing:.12em;font-size:13px;color:var(--accent)}
.brand span{color:var(--muted);font-weight:600}
.crumbs{display:flex;gap:8px;align-items:center;color:var(--muted);font-size:13px;flex:1;min-width:0}
.crumbs b{color:var(--text);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.season{background:var(--panel2);border:1px solid var(--line);padding:5px 10px;border-radius:999px;font-size:12px;color:var(--gold)}
.layout{display:grid;grid-template-columns:232px 1fr;min-height:calc(100vh - 60px)}
.side{border-right:1px solid var(--line);padding:16px 12px;display:flex;flex-direction:column;gap:6px;background:rgba(13,22,39,.55)}
.nav{display:flex;align-items:center;gap:10px;padding:11px 12px;border-radius:10px;cursor:pointer;color:var(--muted);font-weight:600;font-size:14px;border:1px solid transparent}
.nav:hover{background:var(--panel);color:var(--text)}
.nav.active{background:linear-gradient(90deg,rgba(255,159,69,.18),rgba(255,159,69,.03));border-color:rgba(255,159,69,.35);color:var(--text)}
.side .spacer{flex:1}
.side .foot{font-size:11px;color:var(--muted);line-height:1.5;padding:10px}
main{padding:22px;max-width:1450px;width:100%}
.grid{display:grid;gap:16px}
.g2{grid-template-columns:1.5fr 1fr}
.g3{grid-template-columns:repeat(3,1fr)}
@media(max-width:1000px){.layout{grid-template-columns:1fr}.side{flex-direction:row;overflow:auto;border-right:0;border-bottom:1px solid var(--line);padding:8px}.side .spacer,.side .foot{display:none}.g2,.g3{grid-template-columns:1fr}}
.card{background:linear-gradient(180deg,var(--panel),rgba(17,26,46,.7));border:1px solid var(--line);border-radius:14px;padding:16px;box-shadow:0 10px 30px rgba(0,0,0,.18)}
.card h2{margin:0 0 12px;font-size:14px;letter-spacing:.08em;text-transform:uppercase;color:var(--muted)}
.hero{display:flex;gap:18px;align-items:center}
.crest{width:74px;height:74px;object-fit:contain;background:#fff;border-radius:12px;padding:6px;flex:none}
.crest.sm{width:26px;height:26px;border-radius:6px;padding:2px;background:#fff}
.crest.lg{width:56px;height:56px;border-radius:10px;padding:5px;background:#fff}
.hero h1{margin:0;font-size:26px;line-height:1.1}
.hero .sub{color:var(--muted);margin-top:5px;font-size:13px}
.pill{display:inline-flex;align-items:center;gap:6px;padding:4px 9px;border-radius:999px;font-size:11px;font-weight:700;letter-spacing:.04em;text-transform:uppercase;border:1px solid var(--line);color:var(--muted);background:var(--panel2)}
.pill.good{color:var(--good);border-color:rgba(56,224,123,.4);background:rgba(56,224,123,.09)}
.pill.bad{color:var(--bad);border-color:rgba(255,92,114,.4);background:rgba(255,92,114,.09)}
.pill.warn{color:var(--warn);border-color:rgba(255,179,71,.4);background:rgba(255,179,71,.09)}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-top:16px}
@media(max-width:700px){.stats{grid-template-columns:repeat(2,1fr)}}
.stat{background:rgba(8,13,25,.55);border:1px solid var(--line);border-radius:10px;padding:10px 12px}
.stat .k{font-size:10px;text-transform:uppercase;letter-spacing:.1em;color:var(--muted)}
.stat .v{font-size:20px;font-weight:800;margin-top:3px}
.stat .v small{font-size:11px;color:var(--muted);font-weight:600}
.btn{appearance:none;border:1px solid var(--line);background:var(--panel2);color:var(--text);padding:9px 14px;border-radius:10px;font-weight:700;font-size:13px;cursor:pointer;transition:.15s}
.btn:hover{border-color:var(--accent2)}
.btn.primary{background:linear-gradient(180deg,#ffb05c,#e8852e);color:#1a0f03;border-color:transparent}
.btn.primary:hover{filter:brightness(1.08)}
.btn.ghost{background:transparent}
.btn.small{padding:6px 10px;font-size:12px;border-radius:8px}
.btn.danger:hover{border-color:var(--bad);color:var(--bad)}
.btn:disabled{opacity:.5;cursor:not-allowed}
.row{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
table{width:100%;border-collapse:collapse;font-size:13px}
th{text-align:left;font-size:10px;letter-spacing:.1em;text-transform:uppercase;color:var(--muted);padding:7px 8px;border-bottom:1px solid var(--line)}
td{padding:8px;border-bottom:1px solid rgba(36,54,90,.5);vertical-align:middle}
tr:hover td{background:rgba(74,168,255,.045)}
.num{text-align:right;font-variant-numeric:tabular-nums}
.center{text-align:center}
.muted{color:var(--muted)}
.small{font-size:12px}
.tiny{font-size:11px}
.teamcell{display:flex;align-items:center;gap:9px;min-width:0}
.teamcell b{font-weight:650;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pos{width:26px;height:22px;border-radius:6px;display:inline-flex;align-items:center;justify-content:center;font-size:11px;font-weight:800;background:var(--panel2);color:var(--muted)}
.pos.up{background:rgba(56,224,123,.18);color:var(--good)}
.pos.down{background:rgba(255,92,114,.18);color:var(--bad)}
.pos.play{background:rgba(74,168,255,.16);color:var(--accent2)}
.msg{border:1px solid var(--line);background:rgba(8,13,25,.45);border-radius:10px;padding:11px 12px;margin-bottom:9px}
.msg .from{font-size:10px;text-transform:uppercase;letter-spacing:.1em;color:var(--accent2);font-weight:800}
.msg .subj{font-weight:700;margin:3px 0 4px}
.msg .body{font-size:12.5px;color:var(--muted);white-space:pre-wrap;line-height:1.5}
.fixture{display:grid;grid-template-columns:60px 1fr auto 1fr;align-items:center;gap:10px;padding:8px 0;border-bottom:1px solid rgba(36,54,90,.5);font-size:13px}
.fixture .md{font-size:10px;color:var(--muted);letter-spacing:.08em}
.fixture .h{text-align:right}
.fixture .v{font-size:10px;color:var(--muted);padding:2px 7px;border:1px solid var(--line);border-radius:6px}
.result{display:grid;grid-template-columns:1fr auto;gap:6px;padding:8px 0;border-bottom:1px solid rgba(36,54,90,.5);font-size:13px}
input,select{background:#0a1322;border:1px solid var(--line);color:var(--text);border-radius:9px;padding:9px 11px;font-size:13px;outline:none}
input:focus,select:focus{border-color:var(--accent2)}
input[type=checkbox]{width:16px;height:16px;accent-color:var(--accent)}
label{font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);font-weight:700;display:block;margin-bottom:5px}
.formgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;align-items:end}
.toast{position:fixed;right:18px;bottom:18px;padding:12px 16px;border-radius:10px;background:#173f2b;border:1px solid rgba(56,224,123,.5);color:#d8ffe8;font-size:13px;font-weight:650;opacity:0;transform:translateY(8px);transition:.25s;z-index:50;max-width:440px}
.toast.show{opacity:1;transform:none}
.toast.err{background:#3f1720;border-color:rgba(255,92,114,.5);color:#ffdbe1}
.hidden{display:none!important}
.bar{height:6px;border-radius:99px;background:#0a1322;overflow:hidden}
.bar i{display:block;height:100%;background:linear-gradient(90deg,var(--accent),#ffd3a3)}
.overlay{position:fixed;inset:0;background:rgba(4,9,18,.82);backdrop-filter:blur(6px);display:flex;align-items:center;justify-content:center;z-index:40;padding:20px}
.modal{width:min(780px,100%);max-height:88vh;overflow:auto}
.kv{display:grid;grid-template-columns:1fr 1fr;gap:8px 18px;font-size:13px}
.kv .k{color:var(--muted)}
.empty{padding:26px;text-align:center;color:var(--muted);font-size:13px}
.tabs{display:flex;gap:6px;margin-bottom:12px;flex-wrap:wrap}
.tab{padding:6px 11px;border-radius:8px;border:1px solid var(--line);background:transparent;color:var(--muted);font-size:12px;font-weight:700;cursor:pointer}
.tab.active{background:var(--panel2);color:var(--text);border-color:var(--accent2)}
.series{display:grid;grid-template-columns:1fr auto 1fr;gap:10px;align-items:center;padding:7px 0;border-bottom:1px solid rgba(36,54,90,.5);font-size:13px}
.series .w{font-weight:800;color:var(--good)}
.pillrow{display:flex;gap:7px;flex-wrap:wrap}
.events{max-height:360px;overflow:auto;border:1px solid var(--line);border-radius:10px}
.event{padding:7px 9px;border-bottom:1px solid rgba(36,54,90,.5);display:flex;gap:10px}
.minute{width:38px;flex:none;color:var(--accent2);font-weight:700}
</style>
</head>
<body>
<div class="top">
  <div class="brand">COURTSIDE<span>27</span></div>
  <div class="crumbs" id="crumbs"><b>NBA career</b><span class="muted">· loading…</span></div>
  <span class="season" id="season">—</span>
  <button class="btn small ghost" id="newBtn">New</button>
  <button class="btn small primary" id="continueBtn">Continue</button>
</div>
<div class="layout">
  <aside class="side">
    <div class="nav active" data-tab="dashboard">▦ Dashboard</div>
    <div class="nav" data-tab="day">▶ Day</div>
    <div class="nav" data-tab="roster">🏀 Roster</div>
    <div class="nav" data-tab="tactics">🧠 Tactics</div>
    <div class="nav" data-tab="matches">📺 Match Centre</div>
    <div class="nav" data-tab="agency">✍ Free Agency</div>
    <div class="nav" data-tab="trades">⇄ Trades</div>
    <div class="nav" data-tab="schedule">📅 Schedule</div>
    <div class="nav" data-tab="league">🏆 League</div>
    <div class="nav" data-tab="playoffs">🎟 Playoffs</div>
    <div class="nav" data-tab="inbox">✉ Inbox</div>
    <div class="spacer"></div>
    <div class="foot">Real 2026-27 NBA rosters, ratings and team logos. 82-game schedule, play-in, 16-team playoffs, draft lottery, trades, free agency and a living inbox.<br/><br/>Seed: <b id="seedLabel">—</b></div>
  </aside>
  <main id="app"></main>
</div>
<div class="toast" id="toast"></div>

<script>
const $ = (sel) => document.querySelector(sel);
const el = (tag, attrs={}, html="") => {
  const n = document.createElement(tag);
  // Accept el("div","card") as shorthand for el("div",{class:"card"}).
  // Some browsers crash with "Invalid qualified name: '0'" otherwise.
  if (typeof attrs === "string") n.className = attrs;
  else for (const [k,v] of Object.entries(attrs || {})) {
    if (k === "class") n.className = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else n.setAttribute(k, v);
  }
  if (html !== "") n.innerHTML = html;
  return n;
};
const fmt = (n) => n == null ? "—" : Number(n).toLocaleString("en-US");
const money = (n) => {
  if (n == null) return "—";
  if (n >= 1e9) return "$" + (n/1e9).toFixed(2) + "B";
  if (n >= 1e6) return "$" + (n/1e6).toFixed(1) + "M";
  if (n >= 1e3) return "$" + Math.round(n/1e3) + "k";
  return "$" + n;
};
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
let STATE = null;
let LEAGUE = null;
let TAB = "dashboard";

function toast(msg, err=false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast show" + (err ? " err" : "");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.className = "toast", 3800);
}

async function api(path, opts={}) {
  const res = await fetch(path, {headers:{"Content-Type":"application/json"}, ...opts});
  let data = null;
  try { data = await res.json(); } catch(e) {}
  if (!res.ok) throw new Error((data && (data.error || data.detail)) || ("HTTP " + res.status));
  return data;
}

function crest(url, cls="crest sm") {
  if (!url) return '<span class="crest sm" style="display:inline-block;background:#20304d"></span>';
  return `<img class="${cls}" src="${esc(url)}" alt="" loading="lazy" onerror="this.style.visibility='hidden'">`;
}
function leaguePill(league) {
  if (!league) return '<span class="pill">No league</span>';
  return `<span class="pill">${crest(league.logo, "crest sm")}<span>${esc(league.name)}</span></span>`;
}
function streakDots(streak) {
  if (!streak) return '<span class="muted tiny">—</span>';
  return [...streak].map(c => `<span class="pill ${c==="W"?"good":"bad"}" style="padding:2px 6px;font-size:9px">${c}</span>`).join(" ");
}
function recordPill(row) {
  const pct = row.win_pct ?? 0;
  return `<span class="pill ${pct>=0.6?"good":pct<=0.35?"bad":""}">${row.wins}-${row.losses}</span>`;
}

function renderDashboard() {
  const c = STATE;
  const team = c.team || {};
  const rec = team.record || {};
  const fin = c.finances || {};
  const app = $("#app");
  app.innerHTML = "";
  const hero = el("div","card");
  hero.innerHTML = `
    <div class="hero">
      ${crest(team.logo, "crest lg")}
      <div style="min-width:0;flex:1">
        <div class="row" style="gap:8px;margin-bottom:4px">
          <h1>${esc(team.name || "—")}</h1>
          <span class="pill good">${esc(c.manager.name)}</span>
        </div>
        <div class="sub row" style="gap:8px">${leaguePill(c.league)}
          <span class="muted">${esc(team.conference || "")} · ${esc(team.division || "")}</span>
          <span class="muted">·</span><span class="muted">Reputation ${esc(c.manager.reputation)}</span>
          <span class="muted">·</span><span class="muted">${esc(c.season)} ${esc(c.phase)}</span>
        </div>
      </div>
      <div style="text-align:right">
        <div class="muted tiny">Conference seed</div>
        <div style="font-size:26px;font-weight:800">${team.position ?? "—"}</div>
      </div>
    </div>
    <div class="stats">
      <div class="stat"><div class="k">Record</div><div class="v">${rec.wins ?? 0}-${rec.losses ?? 0}</div></div>
      <div class="stat"><div class="k">Payroll</div><div class="v">${money(fin.payroll)} <small>/ ${money(fin.salary_cap)}</small></div></div>
      <div class="stat"><div class="k">Cap space</div><div class="v">${money(fin.cap_space)}</div></div>
      <div class="stat"><div class="k">Roster</div><div class="v">${team.roster_size ?? 0} <small>/ ${team.max_roster ?? 20} · avg ${(team.average_overall ?? 0).toFixed(2)}</small></div></div>
    </div>
    <div class="row" style="margin-top:14px">
      <button class="btn primary" onclick="advanceDay()">Advance day</button>
      <button class="btn" onclick="advance('game')">Play next game</button>
      <button class="btn" onclick="advance('matchday')">Sim matchday</button>
      <button class="btn" onclick="advance('season')">Finish regular season</button>
      <button class="btn" onclick="advance('playoffs')">Run playoffs</button>
      <button class="btn" onclick="advance('offseason')">Run offseason</button>
      <button class="btn ghost" onclick="advance('auto')">Sim full cycle</button>
    </div>
  `;
  app.appendChild(hero);
  const styleCard = el("div","card");
  styleCard.innerHTML = `<h2>Team identity</h2><div class="row">
    <span class="pill">${esc(team.personality || "Balanced")}</span>
    <span class="pill">Offense · ${esc(team.offense_style || c.tactics?.offense || "Balanced")}</span>
    <span class="pill">Defense · ${esc(team.defense_style || c.tactics?.defense || "Man")}</span>
    <span class="muted tiny">Team styles and player archetypes are simulated tendencies, not scouting data.</span></div>`;
  app.appendChild(styleCard);

  const grid = el("div","grid g2");
  const left = el("div","grid");
  const right = el("div","grid");

  const tableCard = el("div","card");
  const rows = (c.conference_table || []).map((r, i) => {
    const pos = r.position || i+1;
    const cls = pos <= 6 ? "play" : "";
    return `<tr>
      <td><span class="pos ${cls}">${pos}</span></td>
      <td><div class="teamcell">${crest((c.logos.teams||{})[r.team])}<b>${esc(r.team)}</b></div></td>
      <td class="num">${r.played ?? 0}</td>
      <td class="num">${r.wins ?? 0}</td>
      <td class="num">${r.losses ?? 0}</td>
      <td class="num">${(r.win_pct ?? 0).toFixed(3)}</td>
      <td class="num">${(r.point_diff ?? 0) > 0 ? "+" : ""}${r.point_diff ?? 0}</td>
      <td class="center">${streakDots(r.streak)}</td>
    </tr>`;
  }).join("");
  tableCard.innerHTML = `<h2>${esc(team.conference || "Conference")} standings</h2>
    <table><thead><tr><th>#</th><th>Team</th><th class="num">GP</th><th class="num">W</th><th class="num">L</th><th class="num">PCT</th><th class="num">DIFF</th><th class="center">Form</th></tr></thead>
    <tbody>${rows || '<tr><td colspan="8" class="empty">No games played yet</td></tr>'}</tbody></table>`;
  left.appendChild(tableCard);

  const resultsCard = el("div","card");
  resultsCard.innerHTML = `<h2>Recent results</h2>` + ((c.recent_results || []).length ? c.recent_results.map(r => `
    <div class="result">
      <div class="teamcell">${crest(r.away_logo)}<span class="small">${esc(r.away)}</span> <b class="muted">@</b> ${crest(r.home_logo)}<span class="small">${esc(r.home)}</span></div>
      <div class="row" style="gap:8px"><span class="pill ${r.won?"good":"bad"}">${r.won?"W":"L"}</span><b>${r.away_points}-${r.home_points}</b></div>
    </div>`).join("") : '<div class="empty">No games played yet. Hit Continue to start the season.</div>');
  left.appendChild(resultsCard);

  const nextCard = el("div","card");
  nextCard.innerHTML = `<h2>Next fixtures</h2>` + ((c.next_fixtures || []).length ? c.next_fixtures.map(f => `
    <div class="fixture">
      <div class="md">MD ${f.matchday}</div>
      <div class="h teamcell" style="justify-content:flex-end">${esc(f.home)} ${crest(f.home_logo)}</div>
      <div class="v">vs</div>
      <div class="teamcell">${crest(f.away_logo)} ${esc(f.away)}</div>
    </div>`).join("") : '<div class="empty">Regular season complete.</div>');
  left.appendChild(nextCard);

  const leadersCard = el("div","card");
  leadersCard.innerHTML = `<h2>Team leaders</h2>` + ((c.leaders || []).length ? `
    <table><thead><tr><th>Player</th><th>Pos</th><th class="num">Age</th><th class="num">OVR</th><th class="num">PPG</th><th class="num">RPG</th><th class="num">APG</th><th class="num">Salary</th></tr></thead><tbody>
    ${c.leaders.map(p => `<tr>
      <td><b>${esc(p.name)}</b>${p.injured?' <span class="pill bad">INJ</span>':''}</td>
      <td><span class="pill">${esc(p.position)}</span></td>
      <td class="num">${p.age}</td>
      <td class="num"><b>${p.overall.toFixed(2)}</b></td>
      <td class="num">${p.points_per_game.toFixed(1)}</td>
      <td class="num">${p.rebounds_per_game.toFixed(1)}</td>
      <td class="num">${p.assists_per_game.toFixed(1)}</td>
      <td class="num">${money(p.salary)}</td>
    </tr>`).join("")}</tbody></table>` : '<div class="empty">No roster loaded.</div>');
  right.appendChild(leadersCard);

  const inboxCard = el("div","card");
  inboxCard.innerHTML = `<h2>Inbox</h2>` + ((c.inbox||[]).length ? c.inbox.slice(0,4).map(m => `
    <div class="msg"><div class="from">${esc(m.from)}</div><div class="subj">${esc(m.subject)}</div><div class="body">${esc(m.body)}</div></div>`).join("") : '<div class="empty">No messages.</div>');
  right.appendChild(inboxCard);

  const jobsCard = el("div","card");
  jobsCard.innerHTML = `<h2>Job offers</h2>` + ((c.job_offers||[]).length ? c.job_offers.map(o => `
    <div class="row" style="justify-content:space-between;border-bottom:1px solid rgba(36,54,90,.5);padding:9px 0;gap:10px">
      <div style="min-width:0">
        <div class="teamcell">${crest((c.logos.teams||{})[o.team])}<b>${esc(o.team)}</b></div>
        <div class="tiny muted" style="margin-top:3px">${esc(o.conference)} · ${esc(o.reason)}</div>
      </div>
      <button class="btn small" onclick="acceptJob('${esc(o.team).replace(/'/g,"\\'")}')">Take job</button>
    </div>`).join("") : '<div class="empty">No offers right now. Win games to raise your reputation.</div>');
  right.appendChild(jobsCard);

  const movesCard = el("div","card");
  movesCard.innerHTML = `<h2>Latest moves</h2>` + ((c.transactions||[]).length ? c.transactions.slice(0,8).map(t => `
    <div class="row" style="justify-content:space-between;padding:6px 0;border-bottom:1px solid rgba(36,54,90,.4);font-size:12.5px">
      <div><b>${esc(t.player || t.type || "Move")}</b> <span class="muted tiny">${esc(t.team || t.to || "")}</span></div>
      <div class="muted tiny">${esc(t.type || "")}</div>
    </div>`).join("") : '<div class="empty">No moves yet.</div>');
  right.appendChild(movesCard);

  grid.append(left,right);
  app.appendChild(grid);
}

function playerBadges(p) {
  let bits = "";
  if (p.injured) bits += ' <span class="pill bad">INJ</span>';
  if (p.contract_years === 0) bits += ' <span class="pill warn">FA</span>';
  return bits;
}

function renderRoster() {
  const app = $("#app");
  api("/api/roster").then(s => {
    app.innerHTML = "";
    const card = el("div","card");
    const counts = {};
    s.players.forEach(p => counts[p.position] = (counts[p.position]||0)+1);
    card.innerHTML = `
      <div class="row" style="justify-content:space-between;margin-bottom:12px">
        <div class="row">${crest(s.logo, "crest lg")}<div><h2 style="margin:0">${esc(s.team)} roster</h2>
          <div class="muted small">${esc(s.conference)} · ${esc(s.division)} · ${s.players.length} players · avg age ${s.average_age} · payroll ${money(s.payroll)} · ${esc(s.personality || "Balanced")} (${esc(s.offense_style || "Balanced")} / ${esc(s.defense_style || "Man")})</div></div></div>
        <div class="row">${Object.entries(counts).map(([k,v]) => `<span class="pill">${k} ${v}</span>`).join("")}</div>
      </div>
      <table><thead><tr><th>Player</th><th>Pos</th><th class="num">Age</th><th class="num">OVR</th><th class="num">POT</th><th class="num">PPG</th><th class="num">RPG</th><th class="num">APG</th><th class="num">Salary</th><th class="num">Yrs</th><th></th></tr></thead>
      <tbody>${s.players.map(p => `
        <tr>
          <td><b>${esc(p.name)}</b> <span class="tiny muted">${esc(p.personality || "")}</span>${playerBadges(p)}</td>
          <td><span class="pill">${esc(p.position)}</span></td>
          <td class="num">${p.age}</td>
          <td class="num"><b>${p.overall.toFixed(2)}</b></td>
          <td class="num">${p.potential.toFixed(2)}</td>
          <td class="num">${p.points_per_game.toFixed(1)}</td>
          <td class="num">${p.rebounds_per_game.toFixed(1)}</td>
          <td class="num">${p.assists_per_game.toFixed(1)}</td>
          <td class="num">${money(p.salary)}</td>
          <td class="num">${p.contract_years}</td>
          <td class="num"><button class="btn small danger" onclick="releasePlayer('${esc(p.name).replace(/'/g,"\\'")}')">Release</button></td>
        </tr>`).join("")}</tbody></table>
    `;
    app.appendChild(card);
  }).catch(e => toast(e.message, true));
}

let AGENCY = {q:"", position:""};
function renderAgency() {
  const app = $("#app");
  const form = el("div","card");
  form.innerHTML = `
    <h2>Free agency</h2>
    <div class="formgrid">
      <div><label>Player name</label><input id="q" placeholder="Search free agents…" value="${esc(AGENCY.q)}"></div>
      <div><label>Position</label><select id="pos"><option value="">Any</option>${["PG","SG","SF","PF","C"].map(p=>`<option ${AGENCY.position===p?"selected":""}>${p}</option>`).join("")}</select></div>
      <div><button class="btn primary" id="searchBtn">Search</button></div>
    </div>
    <div class="tiny muted" style="margin-top:10px">Free agents: <b>${STATE?.free_agent_count ?? 0}</b> · salary cap ${money(STATE?.finances?.salary_cap)} · room ${money(STATE?.finances?.room)}</div>
  `;
  app.appendChild(form);
  const results = el("div","card");
  results.id = "results";
  results.innerHTML = '<div class="empty">Search for a player to begin scouting.</div>';
  app.appendChild(results);
  $("#searchBtn").onclick = runAgencySearch;
  $("#q").addEventListener("keydown", e => { if (e.key === "Enter") runAgencySearch(); });
  runAgencySearch();
}

async function runAgencySearch() {
  AGENCY = {q: $("#q")?.value || "", position: $("#pos")?.value || ""};
  const box = $("#results");
  box.innerHTML = '<div class="empty">Scouting…</div>';
  try {
    const params = new URLSearchParams();
    if (AGENCY.q) params.set("q", AGENCY.q);
    if (AGENCY.position) params.set("position", AGENCY.position);
    const rows = await api("/api/free-agents?" + params.toString());
    box.innerHTML = `<h2>Available players <span class="muted small" style="text-transform:none;letter-spacing:0">(${rows.length})</span></h2>` +
      (rows.length ? `<table><thead><tr><th>Player</th><th>Pos</th><th class="num">Age</th><th class="num">OVR</th><th class="num">POT</th><th class="num">PPG</th><th class="num">RPG</th><th class="num">APG</th><th class="num">Asking</th><th></th></tr></thead><tbody>${
        rows.map(p => `<tr>
          <td><b>${esc(p.name)}</b></td>
          <td><span class="pill">${esc(p.position)}</span></td>
          <td class="num">${p.age}</td>
          <td class="num"><b>${p.overall.toFixed(2)}</b></td>
          <td class="num">${p.potential.toFixed(2)}</td>
          <td class="num">${p.points_per_game.toFixed(1)}</td>
          <td class="num">${p.rebounds_per_game.toFixed(1)}</td>
          <td class="num">${p.assists_per_game.toFixed(1)}</td>
          <td class="num">${money(p.asking_salary)}</td>
          <td class="num"><button class="btn small primary" onclick="signPlayer('${esc(p.name).replace(/'/g,"\\'")}',${p.asking_salary})">Sign</button></td>
        </tr>`).join("")}</tbody></table>` : '<div class="empty">No players matched your filters.</div>');
  } catch(e) { box.innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
}

async function signPlayer(name, salary) {
  if (!confirm(`Sign ${name} for ${money(salary)}?`)) return;
  try {
    const rec = await api("/api/sign", {method:"POST", body:JSON.stringify({player:name, salary})});
    toast(`Signed ${rec.player} for ${money(rec.salary)}`);
    await reload();
  } catch(e) { toast(e.message, true); }
}
async function releasePlayer(name) {
  if (!confirm(`Release ${name}?`)) return;
  try {
    const rec = await api("/api/release", {method:"POST", body:JSON.stringify({player:name})});
    toast(`Released ${rec.player}`);
    await reload();
  } catch(e) { toast(e.message, true); }
}
async function acceptJob(team) {
  if (!confirm(`Accept the job at ${team}?`)) return;
  try {
    const r = await api("/api/job", {method:"POST", body:JSON.stringify({team})});
    toast(`You are now manager of ${r.to}`);
    await reload();
  } catch(e) { toast(e.message, true); }
}

async function renderTrades() {
  const app = $("#app");
  app.innerHTML = "";
  const card = el("div","card");
  card.innerHTML = `<h2>Trade desk</h2>
    <div class="formgrid" style="grid-template-columns:1fr 2fr">
      <div><label>Trade partner</label><select id="partner"></select></div>
      <div class="tiny muted" style="align-self:center">Trades must satisfy the 125% salary rule and match player value.</div>
    </div>
    <div id="tradeArea" style="margin-top:14px"><div class="empty">Loading…</div></div>`;
  app.appendChild(card);
  try {
    const partners = await api("/api/partners");
    const sel = $("#partner");
    sel.innerHTML = partners.map(p => `<option value="${esc(p.team)}">${esc(p.team)} · ${p.wins}-${p.losses} · ${esc(p.offense_style || "Balanced")}/${esc(p.defense_style || "Man")} · ${money(p.payroll)}</option>`).join("");
    sel.onchange = loadTradePartner;
    await loadTradePartner();
  } catch(e) { toast(e.message, true); }
}

async function loadTradePartner() {
  const partner = $("#partner").value;
  const area = $("#tradeArea");
  area.innerHTML = '<div class="empty">Loading…</div>';
  try {
    const [mine, theirs] = await Promise.all([api("/api/roster"), api("/api/assets?team=" + encodeURIComponent(partner))]);
    const col = (title, players, side) => `
      <div class="card" style="box-shadow:none">
        <h2>${esc(title)}</h2>
        ${players.map(p => `<label class="row" style="justify-content:space-between;gap:8px;padding:7px 0;border-bottom:1px solid rgba(36,54,90,.45);text-transform:none;letter-spacing:0;cursor:pointer">
          <span class="row" style="gap:8px"><input type="checkbox" data-side="${side}" value="${esc(p.name)}"><b>${esc(p.name)}</b> <span class="pill">${esc(p.position)}</span></span>
          <span class="tiny muted">${p.overall.toFixed(2)} OVR · ${money(p.salary)}</span>
        </label>`).join("")}
      </div>`;
    area.innerHTML = `<div class="grid g2">${col("Your assets", mine.players, "out")}${col(partner + " assets", theirs, "in")}</div>
      <div class="row" style="margin-top:12px"><button class="btn primary" id="tradeBtn">Propose trade</button></div>`;
    $("#tradeBtn").onclick = submitTrade;
  } catch(e) { area.innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
}

async function submitTrade() {
  const partner = $("#partner").value;
  const out = [...document.querySelectorAll('input[data-side="out"]:checked')].map(n => n.value);
  const inc = [...document.querySelectorAll('input[data-side="in"]:checked')].map(n => n.value);
  if (!out.length && !inc.length) { toast("Select at least one player on either side", true); return; }
  try {
    const rec = await api("/api/trade", {method:"POST", body:JSON.stringify({partner, outgoing:out, incoming:inc})});
    toast(`Trade completed with ${partner}`);
    await reload();
    await loadTradePartner();
  } catch(e) { toast(e.message, true); }
}

async function renderSchedule() {
  const app = $("#app");
  app.innerHTML = '<div class="card"><div class="empty">Loading schedule…</div></div>';
  try {
    const rows = await api("/api/schedule?limit=90");
    const myTeam = STATE?.team?.name;
    const card = el("div","card");
    const byMd = {};
    rows.forEach(f => (byMd[f.matchday] = byMd[f.matchday] || []).push(f));
    card.innerHTML = `<h2>${esc(STATE?.season || "")} schedule</h2>` +
      Object.keys(byMd).sort((a,b)=>a-b).map(md => `
        <div style="margin-top:12px"><div class="pill" style="margin-bottom:4px">Matchday ${md}</div>
        ${byMd[md].map(f => {
          const isMine = f.home === myTeam || f.away === myTeam;
          const played = f.played;
          return `<div class="fixture" style="${isMine?"background:rgba(255,159,69,.07);border-radius:8px;padding-left:8px;padding-right:8px":""}">
            <div class="md">MD ${f.matchday}</div>
            <div class="h teamcell" style="justify-content:flex-end">${esc(f.home)} ${crest((STATE.logos.teams||{})[f.home])}</div>
            <div class="v">${played ? `${f.home_points}-${f.away_points}` : "vs"}</div>
            <div class="teamcell">${crest((STATE.logos.teams||{})[f.away])} ${esc(f.away)}</div>
          </div>`;
        }).join("")}</div>`).join("");
    app.innerHTML = "";
    app.appendChild(card);
  } catch(e) { app.innerHTML = `<div class="card"><div class="empty">${esc(e.message)}</div></div>`; }
}

async function renderLeague() {
  const app = $("#app");
  app.innerHTML = '<div class="card"><div class="empty">Loading league…</div></div>';
  try {
    LEAGUE = await api("/api/league");
    app.innerHTML = "";
    const tabs = el("div","tabs");
    const names = Object.keys(LEAGUE.conferences || {});
    let selected = names[0] || "League";
    const body = el("div","card");
    const draw = () => {
      tabs.innerHTML = names.map(n => `<button class="tab ${n===selected?"active":""}" data-conf="${esc(n)}">${esc(n)} Conference</button>`).join("");
      const rows = LEAGUE.conferences[selected] || [];
      body.innerHTML = `<h2>${esc(LEAGUE.name)} · ${esc(selected)}</h2>
        <table><thead><tr><th>#</th><th>Team</th><th class="num">GP</th><th class="num">W</th><th class="num">L</th><th class="num">PCT</th><th class="num">PF</th><th class="num">PA</th><th class="num">DIFF</th><th class="center">Form</th></tr></thead><tbody>
        ${rows.map(r => `<tr>
          <td><span class="pos ${r.position<=6?"play":""}">${r.position}</span></td>
          <td><div class="teamcell">${crest((LEAGUE.team_logos||{})[r.team])}<b>${esc(r.team)}</b></div></td>
          <td class="num">${r.played}</td><td class="num">${r.wins}</td><td class="num">${r.losses}</td>
          <td class="num">${r.win_pct.toFixed(3)}</td><td class="num">${r.points_for}</td><td class="num">${r.points_against}</td>
          <td class="num">${r.point_diff>0?"+":""}${r.point_diff}</td>
          <td class="center">${streakDots(r.streak)}</td>
        </tr>`).join("")}</tbody></table>`;
      tabs.querySelectorAll(".tab").forEach(b => b.onclick = () => { selected = b.dataset.conf; draw(); });
    };
    draw();
    app.append(tabs, body);

    if (LEAGUE.playoffs) {
      const po = el("div","card");
      po.innerHTML = `<h2>${esc(LEAGUE.playoffs.season || "")} playoffs</h2>
        <div class="kv"><div class="k">Champion</div><div><b>${esc(LEAGUE.playoffs.champion || "—")}</b></div>
        <div class="k">Runner-up</div><div>${esc(LEAGUE.playoffs.runner_up || "—")}</div>
        <div class="k">Finals MVP</div><div>${esc(LEAGUE.playoffs.finals_mvp || "—")}</div></div>`;
      app.appendChild(po);
    }
    if (LEAGUE.draft) {
      const mine = (LEAGUE.draft.picks || []).filter(p => p.team === STATE?.team?.name);
      const d = el("div","card");
      d.innerHTML = `<h2>${esc(LEAGUE.draft.season || "")} draft</h2>` + (mine.length ? `
        <table><thead><tr><th>Pick</th><th>Round</th><th>Player</th><th>Pos</th><th class="num">Age</th><th class="num">OVR</th><th class="num">POT</th></tr></thead><tbody>
        ${mine.map(p => `<tr><td class="num">${p.pick}</td><td class="num">${p.round}</td><td><b>${esc(p.player)}</b></td>
          <td><span class="pill">${esc(p.position)}</span></td><td class="num">${p.age}</td>
          <td class="num">${p.overall.toFixed(2)}</td><td class="num">${p.potential.toFixed(2)}</td></tr>`).join("")}
        </tbody></table>` : '<div class="empty">No picks in this draft.</div>');
      app.appendChild(d);
    }
  } catch(e) { app.innerHTML = `<div class="card"><div class="empty">${esc(e.message)}</div></div>`; }
}

function renderPlayoffs() {
  const app = $("#app");
  app.innerHTML = "";
  const po = STATE?.playoffs;
  if (!po) {
    const card = el("div","card");
    card.innerHTML = `<h2>Playoffs</h2><div class="empty">The bracket appears once the regular season is complete.</div>
      <div class="row"><button class="btn primary" onclick="advance('season')">Finish regular season</button>
      <button class="btn" onclick="advance('playoffs')">Run playoffs</button></div>`;
    app.appendChild(card);
    return;
  }
  const head = el("div","card");
  head.innerHTML = `<div class="row" style="justify-content:space-between">
    <div><h2 style="margin:0 0 4px">${esc(po.season)} playoffs</h2>
      <div class="muted small">Champion: <b>${esc(po.champion || "—")}</b> · Runner-up: ${esc(po.runner_up || "—")} · Finals MVP: ${esc(po.finals_mvp || "—")}</div></div>
    <div class="pill good">${esc(po.champion || "")}</div></div>`;
  app.appendChild(head);

  Object.entries(po.brackets || {}).forEach(([conf, bracket]) => {
    const card = el("div","card");
    const playIn = po.play_in?.[conf];
    card.innerHTML = `<h2>${esc(conf)} bracket</h2>` +
      (playIn ? `<div class="tiny muted" style="margin-bottom:8px">Play-in: 7 ${esc(playIn.seven)} · 8 ${esc(playIn.eight)} · 9 ${esc(playIn.nine)} · 10 ${esc(playIn.ten)} → seeds ${esc(playIn.seed_seven)} / ${esc(playIn.seed_eight)}</div>` : "") +
      (bracket.rounds || []).map(r => `<div style="margin-top:10px"><div class="pill" style="margin-bottom:4px">${esc(r.name)}</div>
        ${r.series.map(s => {
          const hw = s.winner === s.higher;
          return `<div class="series">
            <div class="${hw?"w":""}">${esc(s.higher)}</div>
            <div class="pill">${s.wins_higher} - ${s.wins_lower}</div>
            <div class="${hw?"":"w"}">${esc(s.lower)}</div>
          </div>`;
        }).join("")}</div>`).join("");
    app.appendChild(card);
  });

  if (po.finals) {
    const f = el("div","card");
    const hw = po.finals.winner === po.finals.higher;
    f.innerHTML = `<h2>NBA Finals</h2>
      <div class="series"><div class="${hw?"w":""}">${esc(po.finals.higher)}</div>
      <div class="pill">${po.finals.wins_higher} - ${po.finals.wins_lower}</div>
      <div class="${hw?"":"w"}">${esc(po.finals.lower)}</div></div>
      <div class="tiny muted" style="margin-top:8px">${po.finals.games.map(g => `${g.away} ${g.away_points}-${g.home_points} ${g.home}`).join(" · ")}</div>`;
    app.appendChild(f);
  }
}

function renderInbox() {
  const app = $("#app");
  app.innerHTML = "";
  const card = el("div","card");
  card.innerHTML = `<h2>Inbox</h2>` + ((STATE?.inbox||[]).length ? STATE.inbox.map(m => `
    <div class="msg"><div class="from">${esc(m.from)}</div><div class="subj">${esc(m.subject)}</div><div class="body">${esc(m.body)}</div></div>`).join("") : '<div class="empty">No messages.</div>');
  app.appendChild(card);
  const jobs = el("div","card");
  jobs.innerHTML = `<h2>Job offers</h2>` + ((STATE?.job_offers||[]).length ? STATE.job_offers.map(o => `
    <div class="row" style="justify-content:space-between;border-bottom:1px solid rgba(36,54,90,.5);padding:9px 0">
      <div><div class="teamcell">${crest((STATE.logos.teams||{})[o.team])}<b>${esc(o.team)}</b></div>
      <div class="tiny muted">${esc(o.conference)} · ${esc(o.reason)}</div></div>
      <button class="btn small" onclick="acceptJob('${esc(o.team).replace(/'/g,"\\'")}')">Take job</button>
    </div>`).join("") : '<div class="empty">No offers right now.</div>');
  app.appendChild(jobs);
}

function renderDay() {
  const app = $("#app");
  const used = new Set(STATE.actions_today || []);
  const matches = STATE.last_day_matches || [];
  app.innerHTML = `<div class="card"><div class="row" style="justify-content:space-between">
    <div><h2>Career day ${STATE.day || 0} · ${esc(STATE.weekday || "")} · ${esc(STATE.date || "")}</h2>
    <div class="muted small">${esc(STATE.phase)} · one daily development action; NBA game slates run every other day</div></div>
    <button class="btn primary" id="advanceDayBtn">Next day →</button></div>
    <div class="row" style="margin:12px 0">${["training","brief","rest"].map(k=>`<button class="btn ${used.has(k)?"":"primary"}" data-action="${k}" ${used.size?"disabled":""}>${k==="brief"?"Team brief":k[0].toUpperCase()+k.slice(1)}</button>`).join("")}</div>
    <div class="tiny muted">Training improves one team attribute, a brief lifts player form, and rest improves fitness. Actions/archetypes are simulated career systems.</div></div>
    <div class="card"><h2>Recent team games</h2>${matches.length?matches.slice().reverse().map(m=>`<div class="result"><div>${esc(m.away)} @ ${esc(m.home)}</div><div><b>${m.away_points}-${m.home_points}</b> <button class="btn small" onclick="openMatch(${m.game_index})">Match centre</button></div></div>`).join(""):'<div class="empty">No daily-career match yet.</div>'}</div>`;
  $("#advanceDayBtn").onclick = advanceDay;
  app.querySelectorAll("[data-action]").forEach(b=>b.onclick=async()=>{
    try { await api("/api/action",{method:"POST",body:JSON.stringify({kind:b.dataset.action})}); await reload(); }
    catch(e){toast(e.message,true);}
  });
}

function renderTactics() {
  const app = $("#app");
  app.innerHTML = '<div class="card"><div class="empty">Loading roster…</div></div>';
  api("/api/roster").then(s=>{
    app.innerHTML = `<div class="card"><h2>NBA game plan</h2>
      <div class="formgrid"><div><label>Offensive identity</label><select id="offense">${STATE.tactics_options.offense.map(x=>`<option ${x===STATE.tactics.offense?"selected":""}>${esc(x)}</option>`).join("")}</select></div>
      <div><label>Defensive system</label><select id="defense">${STATE.tactics_options.defense.map(x=>`<option ${x===STATE.tactics.defense?"selected":""}>${esc(x)}</option>`).join("")}</select></div>
      <div><button class="btn primary" id="saveTactics">Save game plan</button></div></div>
      <p class="tiny muted">NBA systems replace soccer formations. Each franchise receives stable simulated tendencies; your selections override your club and affect possessions.</p>
      <h2 style="margin-top:18px">Starting five <span class="muted small">${STATE.lineup?.length||0}/5 · empty = automatic best available</span></h2>
      <div class="pillrow" id="starterPills">${s.players.map(p=>`<button class="pill ${(STATE.lineup||[]).includes(p.name)?"good":""}" data-player="${esc(p.name)}">${esc(p.name)} · ${esc(p.position)}</button>`).join("")}</div>
      <button class="btn small" style="margin-top:10px" id="clearLineup">Use automatic five</button>
      <div class="tiny muted" style="margin-top:12px">Player archetypes (Floor general, Shot creator, 3-and-D, Rim runner, Glass cleaner) are seeded simulation tendencies, not real-world scouting claims.</div>
    </div>`;
    const selected = new Set(STATE.lineup || []);
    $("#starterPills").querySelectorAll("[data-player]").forEach(b=>b.onclick=()=>{
      const name=b.dataset.player;
      if(selected.has(name)) selected.delete(name);
      else if(selected.size<5) selected.add(name);
      else toast("Choose five starters first",true);
      b.classList.toggle("good",selected.has(name));
    });
    $("#clearLineup").onclick=async()=>{try{await api("/api/lineup",{method:"POST",body:JSON.stringify({players:[]})});await reload();}catch(e){toast(e.message,true);}};
    $("#saveTactics").onclick=async()=>{
      try{
        await api("/api/tactics",{method:"POST",body:JSON.stringify({offense:$("#offense").value,defense:$("#defense").value})});
        await api("/api/lineup",{method:"POST",body:JSON.stringify({players:[...selected]})});
        await reload();toast("NBA game plan saved");
      }catch(e){toast(e.message,true);}
    };
  }).catch(e=>toast(e.message,true));
}

async function renderMatches() {
  const app=$("#app");
  app.innerHTML='<div class="card"><div class="empty">Loading recent games…</div></div>';
  try{
    const rows=await api("/api/matches");
    app.innerHTML=`<div class="card"><h2>Recent team games</h2>${rows.length?rows.map(m=>`<div class="result"><div>${esc(m.away)} @ ${esc(m.home)} · MD ${m.matchday}</div><div><b>${m.away_points}-${m.home_points}</b> ${m.overtime?`<span class="pill">OT${m.overtime}</span>`:""} ${m.has_match_centre?`<button class="btn small primary" onclick="openMatch(${m.game_index})">Open match centre</button>`:'<span class="muted tiny">No detailed trace saved</span>'}</div></div>`).join(""):'<div class="empty">Play games to populate the match centre.</div>'}</div>`;
  }catch(e){app.innerHTML=`<div class="card"><div class="empty">${esc(e.message)}</div></div>`;}
}

async function openMatch(index) {
  try {
    const m=await api("/api/match?game_index="+encodeURIComponent(index));
    const plays=m.box_score?.plays||[];
    const events=m.events||[];
    const overlay=el("div","overlay");
    const card=el("div","card modal");
    card.style.width="min(1100px,100%)";
    const court=`<svg viewBox="0 0 940 500" role="img" aria-label="Simulated half-court possession paths" style="width:100%;background:#bd7b45;border:5px solid #f4e2c7;border-radius:8px">
      <rect x="0" y="0" width="940" height="500" fill="#bd7b45"/><path d="M0 50H940M0 450H940M470 50V450M0 50V450M940 50V450" fill="none" stroke="#f4e2c7" stroke-width="3"/>
      <circle cx="470" cy="250" r="62" fill="none" stroke="#f4e2c7" stroke-width="3"/><rect x="0" y="145" width="190" height="210" fill="none" stroke="#f4e2c7" stroke-width="3"/><rect x="750" y="145" width="190" height="210" fill="none" stroke="#f4e2c7" stroke-width="3"/>
      <path d="M125 50 A200 200 0 0 1 125 450 M815 50 A200 200 0 0 0 815 450" fill="none" stroke="#f4e2c7" stroke-width="3"/>
      <g id="courtTrace"></g></svg>`;
    card.innerHTML=`<div class="row" style="justify-content:space-between"><div><h2>${esc(m.away)} @ ${esc(m.home)}</h2><b style="font-size:24px">${m.away_points} — ${m.home_points}</b></div><button class="btn" id="closeMatch">Close</button></div>
      <div class="stats"><div class="stat"><div class="k">Plays</div><div class="v">${plays.length}</div></div><div class="stat"><div class="k">Home pace</div><div class="v">${m.box_score?.pace_estimate??"—"}</div></div><div class="stat"><div class="k">Home points</div><div class="v">${m.home_points}</div></div><div class="stat"><div class="k">Away points</div><div class="v">${m.away_points}</div></div></div>
      <label style="margin-top:12px"><input type="checkbox" id="autoExpandPlays"> Auto-expand scoring plays</label>${court}
      <h2 style="margin-top:14px">Possession log</h2><div id="playCards">${plays.slice().reverse().map((p,i)=>`<details class="msg" data-play="${esc(p.id)}" ${i===0&&p.points>=3?"open":""}><summary><b>Q${p.period} · ${p.minute}' · ${esc(p.team)}</b> · ${esc(p.outcome)} · ${p.points} pts · xP ${p.expected_points}</summary><div class="tiny muted">${esc(p.tags.join(" · "))} · shooter ${esc(p.primary_player)} ${p.assist?`· assist ${esc(p.assist)}`:""} · ${p.players.length} contributors</div></details>`).join("")}</div>
      <h2>Game events</h2><div class="events">${events.map(e=>`<div class="event"><div class="minute">${e.minute}'</div><div><b>${esc(e.kind)}</b> · ${esc(e.team)} ${e.player?`· ${esc(e.player)}`:""} ${e.detail?`<span class="muted">— ${esc(e.detail)}</span>`:""}</div></div>`).join("")}</div>
      <div class="tiny muted" style="margin-top:8px">Court paths and expected points are generated by this simulation. They are not tracking data or official shot quality.</div>`;
    overlay.appendChild(card);document.body.appendChild(overlay);
    $("#closeMatch").onclick=()=>overlay.remove();
    const trace=$("#courtTrace");
    trace.innerHTML=plays.map(p=>{
      const pts=p.movements||[], color=p.team===m.home?"#143b69":"#812c43";
      const path=pts.map((v,i)=>`${i?"L":"M"} ${10+v.x*9.75} ${50+v.y*8}`).join(" ");
      return `<path d="${path}" fill="none" stroke="${color}" stroke-width="3" opacity=".62"/><circle cx="${10+pts.at(-1).x*9.75}" cy="${50+pts.at(-1).y*8}" r="${p.points?7:4}" fill="${color}" opacity=".8"/>`;
    }).join("");
    $("#autoExpandPlays").onchange=e=>$("#playCards").querySelectorAll("details").forEach(d=>{const p=plays.find(x=>x.id===d.dataset.play);if(p)d.open=e.target.checked&&p.points>=3;});
  }catch(e){toast(e.message,true);}
}

async function advanceDay() {
  try { const result=await api("/api/day",{method:"POST",body:"{}"}); await reload(); toast(result.team_matches?.length?"Daily slate completed":"Advanced through an off day"); }
  catch(e){toast(e.message,true);}
}

function render() {
  if (!STATE) return;
  $("#season").textContent = STATE.season || "—";
  $("#crumbs").innerHTML = `<b>${esc(STATE.team.name)}</b><span class="muted">· ${esc(STATE.manager.name)} · ${esc(STATE.team.record.wins)}-${esc(STATE.team.record.losses)}</span>`;
  $("#seedLabel").textContent = STATE.seed;
  document.querySelectorAll(".nav").forEach(n => n.classList.toggle("active", n.dataset.tab === TAB));
  if (TAB === "dashboard") renderDashboard();
  else if (TAB === "day") renderDay();
  else if (TAB === "roster") renderRoster();
  else if (TAB === "tactics") renderTactics();
  else if (TAB === "matches") renderMatches();
  else if (TAB === "agency") renderAgency();
  else if (TAB === "trades") renderTrades();
  else if (TAB === "schedule") renderSchedule();
  else if (TAB === "league") renderLeague();
  else if (TAB === "playoffs") renderPlayoffs();
  else if (TAB === "inbox") renderInbox();
}

async function reload() {
  try {
    STATE = await api("/api/state");
    render();
  } catch(e) {
    if (/no career/i.test(e.message)) showNewCareer();
    else toast(e.message, true);
  }
}

async function advance(mode) {
  const btn = $("#continueBtn");
  const label = btn.textContent;
  btn.disabled = true;
  btn.textContent = "Simulating…";
  try {
    const r = await api("/api/advance", {method:"POST", body:JSON.stringify({mode})});
    if (r.message) toast(r.message);
    await reload();
  } catch(e) { toast(e.message, true); }
  finally { btn.disabled = false; btn.textContent = label; }
}

function showNewCareer() {
  const wrap = el("div","overlay");
  const modal = el("div","card modal");
  modal.innerHTML = `
    <h2>Start a new NBA career</h2>
    <p class="muted small">Take charge of any of the 30 real NBA teams. 2026-27 rosters and ratings, real logos, an 82-game season, play-in and 16-team playoffs, trades, free agency and the draft.</p>
    <div class="formgrid" style="grid-template-columns:1fr 1fr">
      <div><label>Manager name</label><input id="mgr" value="Alex Morgan"></div>
      <div><label>Team</label><input id="teamSearch" placeholder="Type to search 30 teams…" autocomplete="off"></div>
    </div>
    <div id="teamResults" style="max-height:280px;overflow:auto;margin-top:10px;border:1px solid var(--line);border-radius:10px"></div>
    <div class="row" style="margin-top:14px;justify-content:flex-end">
      <button class="btn ghost" id="cancelNew">Cancel</button>
      <button class="btn primary" id="startNew">Start career</button>
    </div>
  `;
  wrap.appendChild(modal);
  document.body.appendChild(wrap);
  $("#cancelNew").onclick = () => wrap.remove();
  let selected = null;
  const results = $("#teamResults");
  const drawTeams = (teams) => {
    results.innerHTML = teams.slice(0,40).map(t => `<div class="row" style="padding:8px 10px;border-bottom:1px solid var(--line);cursor:pointer" onmouseenter="this.style.background='#16233c'" onmouseleave="this.style.background='transparent'" onclick="selectTeam('${esc(t.team).replace(/'/g,"\\'")}')">${crest(t.logo)}<div style="flex:1"><b>${esc(t.team)}</b><div class="tiny muted">${esc(t.conference)} · ${esc(t.division)} · ${t.roster_size} players · avg ${t.average_overall.toFixed(2)}</div></div></div>`).join("") || '<div class="empty">No teams found.</div>';
  };
  api("/api/teams?query=").then(drawTeams).catch(e => toast(e.message, true));
  $("#teamSearch").addEventListener("input", async (e) => {
    const q = e.target.value.trim();
    try { drawTeams(await api("/api/teams?query=" + encodeURIComponent(q))); }
    catch(err) { toast(err.message, true); }
  });
  window.selectTeam = (name) => {
    selected = name;
    $("#teamSearch").value = name;
    results.innerHTML = "";
    toast(`Selected ${name}`);
  };
  $("#startNew").onclick = async () => {
    const manager = $("#mgr").value.trim() || "Alex Morgan";
    const team = selected || $("#teamSearch").value.trim();
    if (!team) { toast("Choose a team first", true); return; }
    try {
      await api("/api/new", {method:"POST", body:JSON.stringify({manager, team, seed:2027})});
      wrap.remove();
      await reload();
      toast(`Welcome to ${team}`);
    } catch(e) { toast(e.message, true); }
  };
}

document.querySelectorAll(".nav").forEach(n => n.onclick = () => { TAB = n.dataset.tab; render(); });
$("#newBtn").onclick = () => showNewCareer();
$("#continueBtn").onclick = () => {
  if (!STATE) return showNewCareer();
  const phase = STATE.phase;
  if (phase === "regular") advanceDay();
  else if (phase === "playoffs") advance("playoffs");
  else advance("offseason");
};

reload();
</script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
        pass

    def _serve_index(self) -> None:
        body = INDEX_HTML.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        query = _query(self)
        try:
            if path == "/":
                self._serve_index()
            elif path.startswith("/assets/"):
                if not _serve_asset(self, path):
                    _json(self, 404, {"error": "asset not found"})
            elif path == "/api/state":
                with LOCK:
                    career = STATE.get("career")
                    if career is None:
                        _json(self, 404, {"error": "no career loaded"})
                    else:
                        _json(self, 200, career.dashboard())
            elif path == "/api/roster":
                with LOCK:
                    _json(self, 200, _career().roster())
            elif path == "/api/free-agents":
                with LOCK:
                    _json(
                        self,
                        200,
                        _career().free_agents(
                            query=query.get("q", ""),
                            position=query.get("position", ""),
                        ),
                    )
            elif path == "/api/partners":
                with LOCK:
                    _json(self, 200, _career().trade_partners())
            elif path == "/api/assets":
                with LOCK:
                    _json(self, 200, _career().trade_assets(query.get("team", "") or _career().team))
            elif path == "/api/schedule":
                with LOCK:
                    limit = int(query.get("limit", "82") or 82)
                    _json(self, 200, _career().full_schedule(limit=limit))
            elif path == "/api/results":
                with LOCK:
                    limit = int(query.get("limit", "20") or 20)
                    _json(self, 200, _career().recent_results(limit=limit))
            elif path == "/api/matches":
                with LOCK:
                    limit = int(query.get("limit", "24") or 24)
                    _json(self, 200, _career().matches_view(limit=limit))
            elif path == "/api/match":
                with LOCK:
                    index = query.get("game_index")
                    _json(self, 200, _career().match_view(int(index) if index else None))
            elif path == "/api/league":
                with LOCK:
                    _json(self, 200, _career().league())
            elif path == "/api/inbox":
                with LOCK:
                    _json(self, 200, _career().inbox_view())
            elif path == "/api/teams":
                with LOCK:
                    needle = query.get("query", "").strip().lower()
                    rows = [
                        row for row in _team_catalog()
                        if not needle
                        or needle in row["team"].lower()
                        or needle in row["abbreviation"].lower()
                    ]
                    _json(self, 200, rows)
            else:
                _json(self, 404, {"error": "not found"})
        except ValueError as exc:
            _json(self, 400, {"error": str(exc)})
        except Exception as exc:  # pragma: no cover - defensive
            _json(self, 500, {"error": str(exc)})

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        payload = _read_json(self)
        try:
            if path == "/api/new":
                with LOCK:
                    career = ManagerCareer.create(
                        manager_name=str(payload.get("manager") or "Alex Morgan"),
                        team_name=str(payload.get("team") or ""),
                        seed=int(payload.get("seed") or 2027),
                    )
                    STATE["career"] = career
                    _autosave(career)
                    _json(self, 200, career.dashboard())
            elif path == "/api/day":
                with LOCK:
                    career = _career()
                    step = career.advance_day()
                    _autosave(career)
                    _json(self, 200, step)
            elif path == "/api/action":
                with LOCK:
                    career = _career()
                    step = career.daily_action(
                        str(payload.get("kind") or ""),
                        str(payload.get("focus") or ""),
                    )
                    _autosave(career)
                    _json(self, 200, step)
            elif path == "/api/lineup":
                with LOCK:
                    career = _career()
                    step = career.set_lineup(list(payload.get("players") or []))
                    _autosave(career)
                    _json(self, 200, step)
            elif path == "/api/advance":
                with LOCK:
                    career = _career()
                    mode = str(payload.get("mode") or "matchday")
                    step: dict[str, Any]
                    if mode == "game":
                        step = career.advance_game()
                    elif mode == "matchday":
                        step = career.advance_matchday(1)
                    elif mode == "season":
                        if career.world.phase != "regular":
                            raise ValueError("the regular season is already complete")
                        step = career.advance_phase()
                    elif mode == "playoffs":
                        if career.world.phase == "regular":
                            career.advance_phase()
                        if career.world.phase != "playoffs":
                            raise ValueError("playoffs are not available in this phase")
                        step = career.advance_phase()
                    elif mode == "offseason":
                        if career.world.phase != "offseason":
                            raise ValueError("the offseason has not started yet")
                        step = career.advance_phase()
                    elif mode == "auto":
                        steps = []
                        if career.world.phase == "regular":
                            steps.append(career.advance_phase())
                        while career.world.phase in {"playoffs", "offseason"}:
                            steps.append(career.advance_phase())
                        step = {
                            "phase": career.world.phase,
                            "season": career.season,
                            "message": " · ".join(s.get("message", "") for s in steps if s.get("message")),
                        }
                    else:
                        raise ValueError(f"unknown advance mode {mode!r}")
                    _autosave(career)
                    _json(self, 200, step)
            elif path == "/api/sign":
                with LOCK:
                    career = _career()
                    salary = payload.get("salary")
                    record = career.sign_free_agent(
                        str(payload.get("player") or ""),
                        int(salary) if salary not in (None, "") else None,
                    )
                    _autosave(career)
                    _json(self, 200, record)
            elif path == "/api/release":
                with LOCK:
                    career = _career()
                    record = career.release_player(str(payload.get("player") or ""))
                    _autosave(career)
                    _json(self, 200, record)
            elif path == "/api/trade":
                with LOCK:
                    career = _career()
                    record = career.propose_trade(
                        str(payload.get("partner") or ""),
                        list(payload.get("outgoing") or []),
                        list(payload.get("incoming") or []),
                    )
                    _autosave(career)
                    _json(self, 200, record)
            elif path == "/api/tactics":
                with LOCK:
                    career = _career()
                    tactics = career.set_tactics(
                        str(payload.get("offense") or "Balanced"),
                        str(payload.get("defense") or "Man"),
                    )
                    _autosave(career)
                    _json(self, 200, tactics)
            elif path == "/api/job":
                with LOCK:
                    career = _career()
                    result = career.accept_job(str(payload.get("team") or ""))
                    _autosave(career)
                    _json(self, 200, result)
            elif path == "/api/save":
                with LOCK:
                    career = _career()
                    _autosave(career)
                    _json(self, 200, {"saved": str(STATE["save"])})
            else:
                _json(self, 404, {"error": "not found"})
        except ValueError as exc:
            _json(self, 400, {"error": str(exc)})
        except Exception as exc:  # pragma: no cover - defensive
            _json(self, 500, {"error": str(exc)})


def _load_saved() -> None:
    save = Path(STATE["save"])
    if not save.exists():
        return
    try:
        STATE["career"] = ManagerCareer.load(save, seed=2027)
    except Exception:
        STATE["career"] = None


def serve(host: str = "127.0.0.1", port: int = 8128, open_browser: bool = False) -> None:
    _load_saved()
    try:
        server = ThreadingHTTPServer((host, port), Handler)
    except OSError as exc:
        print(
            f"Could not start on http://{host}:{port}/ ({exc}). "
            "Another server may already be using that port; pass --port to choose another."
        )
        return
    url = f"http://{host}:{port}/"
    print(f"NBA career UI on {url}")
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    serve(open_browser=True)
