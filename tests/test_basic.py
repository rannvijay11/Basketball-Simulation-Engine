import unittest

from basketball_sim.data.sample import build_sample_teams
from basketball_sim.ratings.models import GameModel
from basketball_sim.sim.game import GameSimulator
from basketball_sim.sim.season import SeasonSimulator


class BasicTests(unittest.TestCase):
    def test_match_sim(self):
        teams = build_sample_teams()
        model = GameModel({t.name: t for t in teams})
        sim = GameSimulator(model)
        a, b = teams[0].name, teams[1].name
        f = sim.forecast(a, b, samples=500)
        self.assertAlmostEqual(f.home_win + f.away_win, 1.0, places=6)
        r = sim.simulate(a, b)
        self.assertNotEqual(r.home_points, r.away_points)

    def test_season(self):
        teams = build_sample_teams()[:4]
        model = GameModel({t.name: t for t in teams})
        season = SeasonSimulator(model, teams, double=False).simulate()
        self.assertEqual(len(season.table), 4)
        self.assertTrue(all(row.played == 3 for row in season.table))


if __name__ == "__main__":
    unittest.main()
