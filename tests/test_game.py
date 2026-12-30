import tempfile
import unittest
from pathlib import Path

from Game import logos
from Game.career import ManagerCareer
from Game.web import _team_catalog


class LogoAssetTests(unittest.TestCase):
    def test_team_manifest_and_files(self):
        self.assertEqual(len(logos.TEAM_LOGOS), 30)
        root = Path(logos.ASSETS_DIR)
        for name, relative in logos.TEAM_LOGOS.items():
            self.assertTrue((root / relative).is_file(), f"missing logo for {name}")
            self.assertEqual(logos.team_logo(name), "/assets/logos/" + relative)

    def test_league_manifest(self):
        self.assertIn("nba_2026_27", logos.LEAGUE_LOGOS)
        relative = logos.LEAGUE_LOGOS["nba_2026_27"]
        self.assertTrue((Path(logos.ASSETS_DIR) / relative).is_file())


class ManagerCareerTests(unittest.TestCase):
    def test_team_catalog_without_career(self):
        rows = _team_catalog()
        self.assertEqual(len(rows), 30)
        self.assertTrue(all(row["team"] for row in rows))
        self.assertTrue(any(row["logo"] for row in rows))

    def test_create_dashboard_and_advance(self):
        career = ManagerCareer.create(manager_name="Test Coach", team_name="Lakers", seed=2027)
        data = career.dashboard()
        self.assertEqual(data["team"]["name"], "Los Angeles Lakers")
        self.assertEqual(data["games_total"], 82)
        self.assertEqual(data["games_played"], 0)
        self.assertGreater(data["free_agent_count"], 0)
        self.assertEqual(data["manager"]["name"], "Test Coach")
        self.assertEqual(data["team"]["conference"], "West")

        step = career.advance_game()
        self.assertIn("game", step)
        self.assertEqual(career.dashboard()["games_played"], 1)

        step = career.advance_matchday(1)
        self.assertGreater(step["games"], 0)

    def test_sign_and_release_round_trip(self):
        career = ManagerCareer.create(manager_name="Test Coach", team_name="Celtics", seed=2027)
        roster = career.roster()
        target = roster["players"][-1]["name"]
        career.release_player(target)
        self.assertNotIn(target, [p["name"] for p in career.roster()["players"]])
        self.assertIn(target, [p["name"] for p in career.free_agents()])
        career.sign_free_agent(target)
        self.assertIn(target, [p["name"] for p in career.roster()["players"]])
        self.assertGreaterEqual(len(career.inbox_view()), 3)

    def test_trade_partners(self):
        career = ManagerCareer.create(manager_name="Test Coach", team_name="Heat", seed=2027)
        partners = career.trade_partners()
        self.assertEqual(len(partners), 29)
        self.assertNotIn("Miami Heat", [row["team"] for row in partners])

    def test_save_and_load_preserves_rng(self):
        career = ManagerCareer.create(manager_name="Test Coach", team_name="Nuggets", seed=13)
        career.advance_matchday(1)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "career.json"
            career.save(path)
            restored = ManagerCareer.load(path, seed=13)
        self.assertEqual(restored.team, career.team)
        self.assertEqual(restored.dashboard()["team"]["record"], career.dashboard()["team"]["record"])
        original = career.advance_game()["game"]
        replay = restored.advance_game()["game"]
        self.assertEqual(original["home_points"], replay["home_points"])
        self.assertEqual(original["away_points"], replay["away_points"])

    def test_nba_tactical_identity_daily_actions_and_lineup(self):
        career = ManagerCareer.create(manager_name="Test Coach", team_name="Lakers", seed=77)
        team = career._team()
        self.assertIn(team.personality, {
            "Pace & Space", "Interior attack", "Motion offense",
            "Transition pressure", "Perimeter heavy", "Balanced",
        })
        self.assertEqual(team.offense_style, career.tactics["offense"])
        starters = [p["name"] for p in career.roster()["players"][:5]]
        self.assertEqual(career.set_lineup(starters)["lineup"], starters)
        career.set_tactics("Motion", "Switch")
        self.assertEqual(team.offense_style, "Motion")
        self.assertEqual(team.defense_style, "Switch")
        career.daily_action("training", "shooting")
        with self.assertRaises(ValueError):
            career.daily_action("brief")
        step = career.advance_day()
        self.assertEqual(step["day"], 1)
        self.assertTrue(step["date"].startswith("2026-"))
        self.assertEqual(career.actions_today, [])

    def test_daily_state_and_simulated_personalities_survive_save_load(self):
        career = ManagerCareer.create(manager_name="Test Coach", team_name="Celtics", seed=34)
        before = career._team().players[0].personality
        career.daily_action("brief")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "career.json"
            career.save(path)
            restored = ManagerCareer.load(path)
        self.assertEqual(restored.actions_today, ["brief"])
        self.assertEqual(restored._team().players[0].personality, before)
        self.assertEqual(restored._team().personality, career._team().personality)


if __name__ == "__main__":
    unittest.main()
