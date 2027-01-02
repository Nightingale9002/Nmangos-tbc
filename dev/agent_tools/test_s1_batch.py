import copy
import unittest
from unittest.mock import Mock

from s1_batch import apply_pair, choose


class PairAdmission(unittest.TestCase):
    def setUp(self):
        self.row = dict(seed=37, left_specs=["a", "b"], right_specs=["a", "c"])
        self.samples = [(k, {}, [37, swap, seat]) for swap in (0, 1)
                        for seat, k in enumerate("abac")]
        self.frozen = dict(version=1, catalog="same", trained=dict.fromkeys("abcd", 0),
                           profiles={k: {} for k in "abcd"})
        self.current = copy.deepcopy(self.frozen)

    def test_non_overlapping_selection(self):
        other = dict(left_specs=["d", "e"], right_specs=["f", "g"])
        self.assertEqual(choose([(1, self.row), (2, other)], {"a"}), (2, other))
        self.assertIsNone(choose([(1, self.row)], {"c"}))

    def test_rejections_before_learning(self):
        learner = Mock()
        for samples, seen in [(self.samples[:-1], set()), (self.samples, {37}),
                              (self.samples[:-1] + self.samples[:1], set())]:
            with self.assertRaises(ValueError):
                apply_pair(self.current, self.frozen, self.row, samples, seen, learner)
        for field, value in [("profiles", {"new": [1]}), ("trained", 2)]:
            changed = copy.deepcopy(self.current)
            changed[field]["a"] = value
            with self.assertRaises(ValueError):
                apply_pair(changed, self.frozen, self.row, self.samples, set(), learner)
        learner.assert_not_called()

    def test_other_role_can_advance_and_duplicate_seats_are_counted(self):
        self.current["version"] = 2
        self.current["profiles"]["d"] = {"updated": [1]}
        self.current["trained"]["d"] = 2
        result = copy.deepcopy(self.current)
        result.update(version=3, trained=dict(a=4, b=2, c=2, d=2))
        result["profiles"].update({k: {"learned": [1]} for k in "abc"})
        learner = Mock(return_value=result)
        self.assertIs(apply_pair(self.current, self.frozen, self.row, self.samples,
                                 set(), learner), result)
        learner.assert_called_once()
        self.assertIs(learner.call_args.args[0], self.current)
        result["profiles"]["d"] = {}
        with self.assertRaises(ValueError):
            apply_pair(self.current, self.frozen, self.row, self.samples, set(), learner)


if __name__ == "__main__":
    unittest.main()
