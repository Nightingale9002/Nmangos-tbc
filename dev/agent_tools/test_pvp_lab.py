import unittest
from pvp_fixtures import schedule
from pvp_trace import validate


def episode():
    agents={"A0":"A","A1":"A","B0":"B","B1":"B"}
    header=dict(kind="match",version=1,live=True,agents=agents,map="nagrand",fixture="fixture",
                world_binary_sha256="0"*64,policy_sha256={a:"1"*64 for a in agents})
    step=dict(kind="decision",tick=1,obs={"self":{},"visible":[],"geometry":{}},
              legal=["hold","advance"],chosen="hold",execution="applied",teacher_logits=[0.5,0.2])
    return [header]+[dict(step,agent=a) for a in agents]+[dict(kind="result",reason="win",winner="A")]


class LabContract(unittest.TestCase):
    def test_all_maps_and_mirrored_starts(self):
        jobs=schedule()
        self.assertEqual(len(jobs),608)
        self.assertEqual({j["map_id"] for j in jobs},{0,559,562,572})
        self.assertEqual(len({j["id"] for j in jobs}),608)
        for a,b in zip(jobs[::2],jobs[1::2]):
            self.assertEqual((a["map"],a["seed"],a["alliance_side"],a["horde_side"]),
                             (b["map"],b["seed"],b["horde_side"],b["alliance_side"]))
            self.assertFalse(a["driver_ready"])
            self.assertEqual(a["map_id"]==0,a["evaluation_pool"]=="open_control")

    def test_success_trace(self):
        self.assertTrue(validate(episode())["counts_for_win_rate"])

    def test_failure_does_not_count(self):
        rows=episode()
        rows[-1].update(reason="path_failure",winner=None)
        self.assertFalse(validate(rows)["counts_for_win_rate"])

    def test_illegal_teacher_choice(self):
        rows=episode()
        rows[1]["chosen"]="not_in_mask"
        with self.assertRaisesRegex(ValueError,"illegal action"):
            validate(rows)

    def test_non_live_match_fails(self):
        rows=episode()
        rows[0]["live"]=False
        with self.assertRaisesRegex(ValueError,"live backend"):
            validate(rows)


if __name__=="__main__":
    unittest.main()