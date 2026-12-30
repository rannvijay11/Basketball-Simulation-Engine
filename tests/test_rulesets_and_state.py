import json
import tempfile
import unittest
from pathlib import Path

from basketball_sim.cli import _apply_state_file, _save_season_state
from basketball_sim.config import get_ruleset
from basketball_sim.data.sample import build_sample_teams
from basketball_sim.ratings.models import GameModel
from basketball_sim.sim.playbyplay import PlayByPlaySimulator
from basketball_sim.sim.season import SeasonSimulator


class RulesetAndStateTests(unittest.TestCase):
    def test_rulesets_exist(self):
        self.assertEqual(get_ruleset('nba').quarter_minutes, 12)
        self.assertEqual(get_ruleset('fiba').quarter_minutes, 10)
        self.assertEqual(get_ruleset('euroleague').foul_limit, 5)

    def test_playbyplay_uses_ruleset_minutes(self):
        teams = build_sample_teams()[:2]
        model = GameModel.from_teams({t.name: t for t in teams}, ruleset='fiba')
        res = PlayByPlaySimulator(model, {t.name: t for t in teams}, ruleset='fiba').simulate(teams[0].name, teams[1].name)
        # final minute should be 40 regulation unless OT
        self.assertIn(res.stats['ruleset'], ['fiba'])
        finals = [e for e in res.events if e.kind == 'final']
        self.assertTrue(finals)
        if res.overtime_periods == 0:
            self.assertEqual(finals[-1].minute, 40)
        plays = res.stats["plays"]
        self.assertTrue(plays)
        self.assertTrue(all(3 <= len(play["movements"]) <= 11 for play in plays))
        play_ids = {play["id"] for play in plays}
        self.assertTrue(any(event.play_id in play_ids for event in res.events))
        self.assertTrue(all(0 <= point["x"] <= 92 and 3 <= point["y"] <= 47
                            for play in plays for point in play["movements"]))

    def test_season_state_roundtrip(self):
        teams = build_sample_teams()[:4]
        model = GameModel.from_teams({t.name: t for t in teams}, ruleset='nba')
        season = SeasonSimulator(model, teams, ruleset='nba', double=False).simulate(include_results=False, use_playbyplay=True)
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'state.json'
            _save_season_state(path, season, ruleset='nba')
            payload = json.loads(path.read_text())
            self.assertEqual(payload['type'], 'basketball_season_state')
            self.assertEqual(payload['ruleset'], 'nba')
            fresh = build_sample_teams()[:4]
            _apply_state_file(fresh, str(path))
            # at least one player should have non-default form/fitness/minutes in most cases
            self.assertTrue(any(p.minutes > 0 for t in fresh for p in t.players))


if __name__ == '__main__':
    unittest.main()
