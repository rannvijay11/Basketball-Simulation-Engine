import random
import tempfile
import unittest
from pathlib import Path

from basketball_sim.sim.career import MAX_ROSTER, Career, team_payroll


class CareerPackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.career = Career.from_packs(rng=random.Random(7))

    def test_real_pack_loads(self):
        self.assertEqual(len(self.career.teams), 30)
        self.assertEqual(
            sorted({team.conference for team in self.career.teams.values()}),
            ["East", "West"],
        )
        players = sum(len(team.players) for team in self.career.teams.values())
        self.assertGreater(players, 400)
        self.assertTrue(self.career.free_agents)

    def test_schedule_is_balanced(self):
        games = {}
        for fixture in self.career.schedule:
            games[fixture.home] = games.get(fixture.home, 0) + 1
            games[fixture.away] = games.get(fixture.away, 0) + 1
        self.assertEqual(set(games.values()), {82})
        self.assertEqual(len(self.career.schedule), 30 * 82 // 2)

    def test_save_and_load_preserves_rng_stream(self):
        career = Career.from_packs(rng=random.Random(11))
        for _ in range(5):
            career.play_next_game()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "career.json"
            career.save(path)
            restored = Career.load(path)
        original = career.play_next_game()
        replay = restored.play_next_game()
        self.assertEqual(original["home_points"], replay["home_points"])
        self.assertEqual(original["away_points"], replay["away_points"])


class CareerSeasonTests(unittest.TestCase):
    def test_playoffs_and_offseason(self):
        career = Career.from_packs(rng=random.Random(3))
        career.play_regular_season()
        self.assertEqual(career.phase, "playoffs")
        playoffs = career.run_playoffs()
        self.assertIn("champion", playoffs)
        self.assertEqual(career.phase, "offseason")

        season_before = career.season
        report = career.run_offseason()
        self.assertEqual(career.phase, "regular")
        self.assertEqual(career.season, season_before + 1)
        self.assertEqual(len(career.history), 1)
        self.assertEqual(len(report["draft"]["picks"]), 60)
        for team in career.teams.values():
            self.assertLessEqual(len(team.players), MAX_ROSTER)
            self.assertGreater(len(team.players), 0)
        self.assertLessEqual(max(team_payroll(t) for t in career.teams.values()), 300_000_000)


if __name__ == "__main__":
    unittest.main()
