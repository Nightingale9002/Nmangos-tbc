import io
from pathlib import Path
import tempfile
import unittest

from pvp_duel_train import latest_checkpoint, match_outcome, native_samples, terminal_details, update_policy


class UnattendedDuelTests(unittest.TestCase):
    def test_native_timeout_never_counts_as_loss(self):
        result, timeout = terminal_details(io.StringIO(
            "[PVP-LAB-DUEL-RESULT] type=0 winner=0 loser=3\n"
            "[PVP-LAB-DUEL] aborted reason=timeout\n"), [3, 1])
        self.assertEqual(match_outcome(result, timeout, [3, 1]), "timeout")
        self.assertEqual(match_outcome(result, False, [3, 1]), "invalid")
        self.assertEqual(match_outcome((1, 1), False, [3, 1]), "warrior_win")
        self.assertEqual(match_outcome((1, 3), False, [3, 1]), "mage_win")

    def test_latest_checkpoint_prefers_full_resume_state(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "seed").mkdir()
            aux = root / "seed" / "policy-auxiliary.pt"
            aux.touch()
            self.assertEqual(latest_checkpoint(root), aux)
            latest = root / "seed" / "policy-latest.pt"
            latest.touch()
            aux.touch()
            self.assertEqual(latest_checkpoint(root), latest)

    def test_shared_samples_use_only_current_arm(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "server.log"
            old = "old [PVP-LAB-DUEL] sample ms=1000 mage_hp=500 warrior_hp=5\n"
            p.write_text(old + "[PVP-LAB-DUEL] started mage_hp=500 warrior_hp=8500 dist=13.24\n"
                         + "[PVP-LAB-DUEL] sample ms=2000 mage_hp=410 warrior_hp=4250\n",
                         encoding="utf-8")
            self.assertEqual(native_samples(p, len(old)),
                             {"shared_samples": 1, "enemy_min_hp_pct": 50.0})

    def test_no_useful_damage_never_updates(self):
        self.assertIsNone(update_policy(None,None,None,[None]*30,"timeout",
                                       {"casts":4,"observed_damage":0}))
        self.assertIsNone(update_policy(None,None,None,[None]*30,"invalid",
                                       {"casts":4,"observed_damage":100}))
