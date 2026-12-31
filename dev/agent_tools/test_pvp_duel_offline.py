import json
from pathlib import Path
import tempfile
import unittest

from pvp_duel_offline import Arena, BASELINE, DT, Fixture, RADIUS, TICKS, roll, train


class OfflineDuelTests(unittest.TestCase):
    f = Fixture(6683, 8524, "test")

    def test_fixed_clock_and_range(self):
        env = Arena(self.f, 1)
        env.tick = TICKS-1
        self.assertNotIn("nova", env.legal(env.distance))
        env.step("wait", "hold")
        self.assertEqual(125, env.tick*DT)
        self.assertEqual("timeout", env.result()[0])
        with self.assertRaises(ValueError):
            env.step("wait", "hold")

    def test_frostbolt_cast_and_movement_cancel(self):
        env = Arena(self.f, 2)
        env.root = 40
        env.step("frostbolt", "hold")
        self.assertEqual(self.f.warrior_hp, env.whp)
        for _ in range(9):
            env.step("wait", "hold")
        self.assertLess(env.whp, self.f.warrior_hp)
        env.step("frostbolt", "hold")
        env.step("wait", "back")
        self.assertEqual(0,env.cast)
        self.assertEqual(1,env.counts["movement_cancel"])

    def test_bound_and_item_cooldown(self):
        env = Arena(self.f, 3)
        env.m = (-24.99, 0.)
        env.whp = 300
        env.step("wait","back")
        self.assertLessEqual(abs(env.m[0]), RADIUS)
        self.assertEqual(1800,env.whp)
        env.step("wait","back")
        self.assertEqual(1800,env.whp)

    def test_fixture_and_repeatability(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"native.jsonl"
            p.write_text(json.dumps(dict(type="match",mode="1v1",map="gurubashi",
                roster=[3,1],action_mode="native"))+"\n"+json.dumps(dict(type="step",
                state=dict(state=[1.,1.],hp=6683,enemy_hp=8524)))+"\n",encoding="utf-8")
            fixture = Fixture.from_trace(p)
        self.assertEqual((6683,8524), (fixture.mage_hp,fixture.warrior_hp))
        job = (fixture,BASELINE,(1,2,3),True)
        self.assertEqual(roll(job),roll(job))
        result = train(fixture,9,1,1,4,2,True)
        self.assertFalse(result["native"])
        self.assertEqual(8,result["train_episodes"])
        self.assertEqual(48,result["holdout"]["selected"]["episodes"])


if __name__ == "__main__":
    unittest.main()
