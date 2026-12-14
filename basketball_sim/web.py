from __future__ import annotations

import json
import shutil
import subprocess
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .config import DEFAULT_RULESET, RULESETS, get_ruleset
from .data.csv_source import load_teams_csv
from .data.models import Team
from .data.packs import available_leagues, load_pack
from .data.sample import build_sample_teams
from .ratings.models import GameModel
from .sim.game import GameSimulator
from .sim.playbyplay import PlayByPlaySimulator
from .sim.playoffs import PlayoffSimulator
from .sim.season import SeasonSimulator
from .utils.rng import make_rng


HTML = r"""<!doctype html>
<html lang='en'><head><meta charset='utf-8'/><meta name='viewport' content='width=device-width,initial-scale=1'/>
<title>Basketball Sim</title>
<style>
:root{--bg:#0b1020;--panel:#151c31;--panel2:#0f1630;--line:#2a355a;--text:#eef2ff;--muted:#aab6d6;--accent:#2563eb}
*{box-sizing:border-box}body{margin:0;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:linear-gradient(180deg,#0b1020,#0f172a);color:var(--text)}
.wrap{max-width:1200px;margin:0 auto;padding:16px}h1{margin:0 0 4px;font-size:28px}.muted{color:var(--muted)}
.grid{display:grid;grid-template-columns:340px 1fr;gap:14px}.panel{background:rgba(21,28,49,.96);border:1px solid var(--line);border-radius:14px;padding:14px;margin-bottom:14px}
label{display:block;font-size:12px;color:var(--muted);margin:8px 0 4px}input,select,button{width:100%;padding:10px 12px;border-radius:10px;border:1px solid #36436f;background:#0f1630;color:#fff}
button{background:linear-gradient(135deg,#1d4ed8,#2563eb);border:none;font-weight:700;cursor:pointer;margin-top:10px}button.secondary{background:#1a2340;border:1px solid #36436f}
.row{display:grid;grid-template-columns:1fr 1fr;gap:10px}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px}.card{background:var(--panel2);border:1px solid var(--line);border-radius:10px;padding:10px}.k{font-size:12px;color:var(--muted)}.v{font-size:22px;font-weight:800}
table{width:100%;border-collapse:collapse}th,td{padding:8px 6px;border-bottom:1px solid #283354;text-align:left;font-size:13px;vertical-align:top}th{color:#cfe0ff}
.tabs{display:flex;gap:8px;margin-bottom:10px;flex-wrap:wrap}.tab{padding:8px 12px;border-radius:999px;background:#1a2340;cursor:pointer;border:1px solid #2a355a;color:var(--muted)}.tab.active{background:#2b4f9f;color:#fff}
.hidden{display:none}.events{max-height:420px;overflow:auto;border:1px solid var(--line);border-radius:10px}.event{padding:8px 10px;border-bottom:1px solid #22304a;display:flex;gap:10px}.minute{width:42px;color:#93c5fd;font-weight:700}
@media(max-width:950px){.grid,.row{grid-template-columns:1fr}}
</style></head><body><div class='wrap'>
<h1>🏀 Basketball Sim</h1><div class='muted'>Game forecasts, play-by-play, season projections, playoffs, and persistent progression (local).</div><br/>
<div class='grid'>
  <div class='panel'>
    <h3 style='margin:0 0 8px'>Setup</h3>
    <label>Ruleset</label>
    <select id='ruleset'><option value='nba'>NBA</option><option value='fiba'>FIBA</option><option value='euroleague'>EuroLeague</option></select>
    <label>League pack</label><select id='pack'><option value=''>Built-in demo teams</option></select>
    <label>Teams CSV (optional, overrides pack)</label><input id='teamsCsv' placeholder='data/teams.csv'/>
    <label>Players CSV (optional)</label><input id='playersCsv' placeholder='data/players.csv'/>
    <label>Season state JSON (optional)</label><input id='statePath' placeholder='season_state.json'/>
    <div class='row'>
      <div><label>Seed</label><input id='seed' type='number' placeholder='42'/></div>
      <div><label>Simulations</label><input id='sims' type='number' value='2000'/></div>
    </div>
    <button class='secondary' onclick='loadTeams()'>Load teams</button>
    <div id='status' class='muted' style='margin-top:8px'>Using demo NBA-style teams.</div>
  </div>
  <div class='panel'>
    <div class='tabs'>
      <div class='tab active' data-tab='match' onclick='showTab("match")'>Game</div>
      <div class='tab' data-tab='play' onclick='showTab("play")'>Play-by-play</div>
      <div class='tab' data-tab='season' onclick='showTab("season")'>Season</div>
      <div class='tab' data-tab='playoffs' onclick='showTab("playoffs")'>Playoffs</div>
    </div>
    <div id='tab-match'>
      <div class='row'><div><label>Home</label><select id='home'></select></div><div><label>Away</label><select id='away'></select></div></div>
      <button onclick='runMatch()'>Forecast game</button>
    </div>
    <div id='tab-play' class='hidden'>
      <div class='row'><div><label>Home</label><select id='phome'></select></div><div><label>Away</label><select id='paway'></select></div></div>
      <label><input type='checkbox' id='allEvents' style='width:auto;margin-right:8px'/>Show all events</label>
      <button onclick='runPlay()'>Simulate play-by-play</button>
    </div>
    <div id='tab-season' class='hidden'>
      <div class='row'><div><label>Season sims</label><input id='seasonSims' type='number' value='500'/></div><div><label>Playoff spots</label><input id='playoffSpots' type='number' value='4'/></div></div>
      <div class='row'><div><label>Mode</label><select id='seasonMode'><option value='progression'>Play-by-play + progression</option><option value='fast'>Fast (no progression)</option></select></div><div><label>Save state to (optional)</label><input id='saveState' placeholder='season_state.json'/></div></div>
      <button onclick='runSeason()'>Run season</button>
    </div>
    <div id='tab-playoffs' class='hidden'>
      <div class='row'><div><label>Playoff sims</label><input id='playoffSims' type='number' value='500'/></div><div><label>Best of</label><input id='bestOf' type='number' value='7'/></div></div>
      <label>Teams (comma-separated seeds, optional)</label><input id='bracketTeams' placeholder='Leave empty for all loaded teams'/>
      <button onclick='runPlayoffs()'>Run playoffs</button>
    </div>
    <div id='err' class='muted' style='color:#fca5a5;margin-top:8px'></div>
  </div>
</div>
<div class='panel'><h3 style='margin-top:0'>Result</h3><div id='out' class='muted'>Run a simulation.</div></div>
</div>
<script>
let teams=[];
function showTab(name){document.querySelectorAll('.tab').forEach(t=>t.classList.toggle('active',t.dataset.tab===name));['match','play','season','playoffs'].forEach(id=>document.getElementById('tab-'+id).classList.toggle('hidden',id!==name));}
function v(id){return document.getElementById(id).value;} function n(id){const x=v(id); return x===''?null:Number(x);} function esc(s){return String(s??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');}
function payload(){return {ruleset:v('ruleset'), pack:v('pack')||null, teams_csv:v('teamsCsv')||null, players_csv:v('playersCsv')||null, state:v('statePath')||null, seed:n('seed')};}
async function api(path, body, method='POST'){const r=await fetch(path,{method,headers: body?{'Content-Type':'application/json'}:{},body: body?JSON.stringify(body):undefined}); const d=await r.json(); if(!r.ok) throw new Error(d.error||'Request failed'); return d;}
function setErr(m=''){document.getElementById('err').textContent=m;}
function fill(){for(const id of ['home','away','phome','paway']){const s=document.getElementById(id); s.innerHTML=teams.map(t=>`<option value="${esc(t.name)}">${esc(t.name)}</option>`).join('');} if(teams[1]){away.value=teams[1].name; paway.value=teams[1].name;}}
async function loadPacks(){try{const d=await api('/api/packs',null,'GET'); const sel=document.getElementById('pack'); sel.innerHTML='<option value="">Built-in demo teams</option>' + (d.leagues||[]).map(p=>`<option value="${esc(p.id)}">${esc(p.name)} (${p.teams||0} teams)</option>`).join(''); if((d.leagues||[]).length){ sel.value=d.leagues[0].id; }}catch(e){ /* packs are optional */ }}
async function loadTeams(){setErr(''); try{const d=await api('/api/teams',payload()); teams=d.teams; fill(); document.getElementById('status').textContent=`Loaded ${teams.length} teams (${d.ruleset})${d.pack?` from ${d.pack}`:''}.`; document.getElementById('out').innerHTML=`<table><thead><tr><th>Team</th><th>Off</th><th>Def</th><th>Pace</th><th>Roster</th></tr></thead><tbody>${teams.map(t=>`<tr><td>${esc(t.name)}</td><td>${t.offense}</td><td>${t.defense}</td><td>${t.pace}</td><td>${t.roster_size}</td></tr>`).join('')}</tbody></table>`;}catch(e){setErr(e.message)}}
async function runMatch(){setErr(''); try{const d=await api('/api/match',{...payload(),home:v('home'),away:v('away'),sims:n('sims')??2000}); const f=d.forecast; const mc=d.monte_carlo; document.getElementById('out').innerHTML=`<div class='cards'><div class='card'><div class='k'>${esc(f.home)} win</div><div class='v'>${(f.home_win*100).toFixed(1)}%</div></div><div class='card'><div class='k'>${esc(f.away)} win</div><div class='v'>${(f.away_win*100).toFixed(1)}%</div></div><div class='card'><div class='k'>Expected (${d.ruleset.toUpperCase()})</div><div class='v'>${f.expected_home_points.toFixed(1)}-${f.expected_away_points.toFixed(1)}</div></div><div class='card'><div class='k'>Spread / Total</div><div class='v' style='font-size:18px'>${f.expected_spread.toFixed(1)} / ${f.expected_total.toFixed(1)}</div></div></div><h3>Top scorelines</h3><table><thead><tr><th>Score</th><th>Prob</th></tr></thead><tbody>${f.top_scorelines.map(s=>`<tr><td>${esc(s.score)}</td><td>${(s.probability*100).toFixed(1)}%</td></tr>`).join('')}</tbody></table>${mc?`<p class='muted'>Monte Carlo ${mc.simulations}: ${(mc.home_win*100).toFixed(1)}% / ${(mc.away_win*100).toFixed(1)}%, avg ${mc.average_home_points.toFixed(1)}-${mc.average_away_points.toFixed(1)}</p>`:''}`;}catch(e){setErr(e.message)}}
function renderEvents(events, all){const interesting=new Set(['three','two','free_throws','period_end','final','foul_out','block','substitution']); const list=(events||[]).filter(e=>all||interesting.has(e.kind)); return `<div class='events'>${list.map(e=>`<div class='event'><div class='minute'>${e.minute}'</div><div><strong>${esc(e.kind)}</strong> <span class='muted'>${esc(e.team||'')}</span> ${e.player?`<span>${esc(e.player)}</span>`:''} ${e.detail?`<span class='muted'>— ${esc(e.detail)}</span>`:''}</div></div>`).join('')||'<div class=event><div>No events</div></div>'}</div>`;}
async function runPlay(){setErr(''); try{const d=await api('/api/play',{...payload(),home:v('phome'),away:v('paway')}); const r=d.result; const box=(side)=>{const s=r.stats[side]; const rows=(s.players||[]).filter(p=>p.points||p.rebounds||p.assists||p.minutes).slice(0,10).map(p=>`<tr><td>${esc(p.name)}</td><td>${p.position}</td><td>${p.minutes||0}</td><td>${p.points}</td><td>${p.rebounds}</td><td>${p.assists}</td><td>${esc(p.fg)}</td><td>${esc(p.tp)}</td><td>${p.fouls||0}</td></tr>`).join(''); return `<h3>${esc(s.team)}</h3><table><thead><tr><th>Player</th><th>Pos</th><th>Min</th><th>Pts</th><th>Reb</th><th>Ast</th><th>FG</th><th>3P</th><th>PF</th></tr></thead><tbody>${rows||'<tr><td colspan=9 class=muted>No stats</td></tr>'}</tbody></table>`;}; document.getElementById('out').innerHTML=`<div class='cards'><div class='card'><div class='k'>Final (${d.ruleset.toUpperCase()})</div><div class='v' style='font-size:22px'>${esc(r.home)} ${r.home_points}-${r.away_points} ${esc(r.away)}</div></div></div>${box('home')}${box('away')}<h3>Events</h3>${renderEvents(r.events, document.getElementById('allEvents').checked)}`;}catch(e){setErr(e.message)}}
async function runSeason(){setErr(''); try{const d=await api('/api/season',{...payload(),sims:n('seasonSims')??500,playoff_spots:n('playoffSpots')??4,fast:v('seasonMode')==='fast',save_state:v('saveState')||null}); const s=d.season; const rows=(s.table||[]).map((r,i)=>`<tr><td>${i+1}</td><td>${esc(r.team)}</td><td>${r.won}</td><td>${r.lost}</td><td>${r.win_pct.toFixed(3)}</td><td>${r.point_diff}</td></tr>`).join(''); const proj=(d.projections||[]).map((p,i)=>`<tr><td>${i+1}</td><td>${esc(p.team)}</td><td>${(p.title_probability*100).toFixed(1)}%</td><td>${(p.playoff_probability*100).toFixed(1)}%</td><td>${p.average_wins.toFixed(1)}</td><td>${p.average_losses.toFixed(1)}</td></tr>`).join(''); const leaders=(s.player_stats||[]).slice().sort((a,b)=>b.points-a.points||b.assists-a.assists).slice(0,10).map(p=>`<tr><td>${esc(p.name)}</td><td>${esc(p.team)}</td><td>${p.points}</td><td>${p.rebounds}</td><td>${p.assists}</td><td>${p.minutes}</td><td>${Number(p.form||0).toFixed(2)}</td><td>${Number(p.fitness||0).toFixed(2)}</td></tr>`).join(''); document.getElementById('out').innerHTML=`<div class='cards'><div class='card'><div class='k'>Top seed</div><div class='v' style='font-size:20px'>${esc(s.champion||'')}</div></div><div class='card'><div class='k'>Ruleset</div><div class='v' style='font-size:20px'>${esc(d.ruleset.toUpperCase())}</div></div><div class='card'><div class='k'>Saved state</div><div class='v' style='font-size:16px'>${esc(d.saved_state||'no')}</div></div></div><h3>Standings</h3><table><thead><tr><th>#</th><th>Team</th><th>W</th><th>L</th><th>PCT</th><th>Diff</th></tr></thead><tbody>${rows}</tbody></table><h3>Projections</h3><table><thead><tr><th>#</th><th>Team</th><th>Title</th><th>Playoffs</th><th>Avg W</th><th>Avg L</th></tr></thead><tbody>${proj||'<tr><td colspan=6 class=muted>No projections</td></tr>'}</tbody></table><h3>Player leaders (progression)</h3><table><thead><tr><th>Player</th><th>Team</th><th>Pts</th><th>Reb</th><th>Ast</th><th>Min</th><th>Form</th><th>Fit</th></tr></thead><tbody>${leaders||'<tr><td colspan=8 class=muted>No player progression stats (fast mode or no players)</td></tr>'}</tbody></table>`;}catch(e){setErr(e.message)}}
async function runPlayoffs(){setErr(''); try{const list=v('bracketTeams').split(',').map(s=>s.trim()).filter(Boolean); const d=await api('/api/playoffs',{...payload(),teams:list.length?list:null,sims:n('playoffSims')??500,best_of:n('bestOf')??7}); const rows=(d.champion_probabilities||[]).map(p=>`<tr><td>${esc(p.team)}</td><td>${(p.champion_probability*100).toFixed(1)}%</td><td>${p.wins}</td></tr>`).join(''); document.getElementById('out').innerHTML=`<h3>Playoff title probabilities (${esc(d.ruleset.toUpperCase())}, best-of-${d.best_of})</h3><table><thead><tr><th>Team</th><th>Title</th><th>Wins</th></tr></thead><tbody>${rows}</tbody></table>`;}catch(e){setErr(e.message)}}
(async()=>{await loadPacks(); await loadTeams();})();
</script></body></html>"""


def _load_teams_payload(payload: dict[str, Any]) -> tuple[list[Team], str | None]:
    teams_csv = payload.get("teams_csv")
    players_csv = payload.get("players_csv")
    pack = str(payload.get("pack") or "").strip() or None
    if teams_csv:
        tp = Path(teams_csv)
        if not players_csv:
            c = tp.with_name("players.csv")
            players_csv = str(c) if c.exists() else None
        teams = load_teams_csv(teams_csv, players_csv)
    elif pack:
        teams, meta = load_pack(pack)
        pack = str(meta.get("name") or pack)
    else:
        teams = build_sample_teams()
    state = payload.get("state")
    if state:
        _apply_state(teams, state)
    return teams, pack


def _apply_state(teams: list[Team], state_path: str) -> list[Team]:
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
            from .data.models import Player
            team.players = [Player.from_dict(sp) for sp in st.get("players", [])]
    return teams


def _json(handler: BaseHTTPRequestHandler, status: int, payload: Any) -> None:
    body = json.dumps(payload).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def _read_json(handler: BaseHTTPRequestHandler) -> dict[str, Any]:
    length = int(handler.headers.get("Content-Length", "0") or 0)
    raw = handler.rfile.read(length) if length else b"{}"
    return json.loads(raw.decode("utf-8")) if raw else {}


def create_server(host: str = "127.0.0.1", port: int = 8002) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            path = urlparse(self.path).path
            if path in {"/", "/index.html"}:
                body = HTML.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path == "/api/health":
                _json(self, 200, {"ok": True})
                return
            if path == "/api/packs":
                _json(self, 200, {"leagues": available_leagues()})
                return
            _json(self, 404, {"error": "Not found"})

        def do_POST(self):  # noqa: N802
            path = urlparse(self.path).path
            try:
                payload = _read_json(self)
                ruleset = get_ruleset(payload.get("ruleset") or DEFAULT_RULESET)
                teams, pack_name = _load_teams_payload(payload)
                model = GameModel.from_teams({t.name: t for t in teams}, ruleset=ruleset)
                if path == "/api/teams":
                    _json(self, 200, {"ruleset": ruleset.name, "pack": pack_name, "teams": [{"name": t.name, "offense": t.offense, "defense": t.defense, "pace": t.pace, "roster_size": len(t.players)} for t in teams]})
                    return
                if path == "/api/match":
                    sim = GameSimulator(model, rng=make_rng(payload.get("seed")), ruleset=ruleset)
                    home, away = payload["home"], payload["away"]
                    sims = int(payload.get("sims") or 0)
                    forecast = sim.forecast(home, away, samples=min(max(sims, 1000), 20000))
                    summary = sim.simulate_many(home, away, sims) if sims > 0 else None
                    out = {"ruleset": ruleset.name, "forecast": forecast.as_dict()}
                    if summary:
                        out["monte_carlo"] = summary.as_dict()
                    _json(self, 200, out)
                    return
                if path == "/api/play":
                    sim = PlayByPlaySimulator(model, {t.name: t for t in teams}, rng=make_rng(payload.get("seed")), ruleset=ruleset)
                    result = sim.simulate(payload["home"], payload["away"])
                    _json(self, 200, {"ruleset": ruleset.name, "result": {
                        "home": result.home, "away": result.away,
                        "home_points": result.home_points, "away_points": result.away_points,
                        "overtime_periods": result.overtime_periods,
                        "events": [{"minute": e.minute, "team": e.team, "kind": e.kind, "player": e.player, "points": e.points, "detail": e.detail} for e in result.events],
                        "stats": result.stats,
                    }})
                    return
                if path == "/api/season":
                    sim = SeasonSimulator(model, teams, rng=make_rng(payload.get("seed")), ruleset=ruleset)
                    season = sim.simulate(include_results=False, use_playbyplay=not bool(payload.get("fast")))
                    sims = int(payload.get("sims") or 0)
                    projections = sim.monte_carlo(sims, playoff_spots=int(payload.get("playoff_spots", 4))) if sims > 0 else []
                    saved_state = payload.get("save_state")
                    if saved_state:
                        from .cli import _save_season_state
                        _save_season_state(saved_state, season, ruleset=ruleset.name)
                    _json(self, 200, {"ruleset": ruleset.name, "season": season.as_dict(), "projections": [p.as_dict() for p in projections], "simulations": sims, "saved_state": saved_state})
                    return
                if path == "/api/playoffs":
                    names = payload.get("teams") or [t.name for t in teams]
                    sims = int(payload.get("sims") or 0)
                    best_of = int(payload.get("best_of", 7))
                    ps = PlayoffSimulator(model, rng=make_rng(payload.get("seed")), ruleset=ruleset)
                    probs = ps.champion_probabilities(names, sims, best_of=best_of) if sims > 0 else []
                    _json(self, 200, {"ruleset": ruleset.name, "teams": names, "best_of": best_of, "champion_probabilities": probs})
                    return
                _json(self, 404, {"error": "Not found"})
            except Exception as exc:  # noqa: BLE001
                _json(self, 400, {"error": str(exc)})

        def log_message(self, fmt, *args):  # noqa: A003
            return

    return ThreadingHTTPServer((host, port), Handler)


def open_url(url: str) -> None:
    xdg_open = shutil.which("xdg-open")
    if xdg_open:
        try:
            subprocess.Popen([xdg_open, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            return
        except OSError:
            pass
    webbrowser.open(url)


def serve(host: str = "127.0.0.1", port: int = 8002, open_browser: bool = False) -> None:
    server = create_server(host, port)
    url = f"http://{host}:{port}/"
    print(f"Basketball Sim UI running at {url}")
    print("Press Ctrl+C to stop.")
    if open_browser:
        threading.Timer(0.3, lambda: open_url(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
