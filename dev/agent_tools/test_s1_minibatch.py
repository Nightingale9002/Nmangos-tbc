import unittest
from unittest.mock import Mock

from s1_minibatch import PAIRS, eligible, rebase, train_batch


class ArenaMiniBatch(unittest.TestCase):
    def setUp(self):
        self.bank = dict(version=3, catalog="arena", trained={"a": 0, "b": 1},
                         profiles={"a": {}, "b": {}})
        self.pairs = []
        for seed in range(PAIRS):
            row = dict(seed=seed, left_specs=["a", "b"], right_specs=["b", "a"])
            samples = [(k, {"1": [0.1] * 32}, [seed, side, i])
                       for side in (0, 1) for i, k in enumerate("abba")]
            self.pairs.append((self.bank, row, samples))

    def test_many_overlapping_seats_one_update(self):
        update = Mock(return_value=dict(self.bank, version=4, trained={"a": 32, "b": 33}))
        train_batch(self.bank, self.pairs, update, lambda _: None)
        update.assert_called_once()
        self.assertEqual(len(update.call_args.args[1]), 64)
        self.assertEqual(update.call_args.args[2], {"a", "b"})

    def test_sixteen_pairs_are_one_update(self):
        pairs = list(self.pairs)
        for bank, row, samples in self.pairs:
            seed = row['seed'] + PAIRS
            pairs.append((bank, dict(row, seed=seed),
                          [(k, w, [seed, *ticket[1:]]) for k, w, ticket in samples]))
        update = Mock(return_value=dict(self.bank, version=4, trained={"a": 64, "b": 65}))
        with self.assertRaises(ValueError):
            train_batch(self.bank, pairs, update, lambda _: None)
        with self.assertRaises(ValueError):
            train_batch(self.bank, pairs[:-1], update, lambda _: None, expected=16)
        train_batch(self.bank, pairs, update, lambda _: None, expected=16)
        update.assert_called_once()
        self.assertEqual(len(update.call_args.args[1]), 128)

    def test_reject_partial_duplicate_and_stale(self):
        bad = self.pairs[:-1]
        source, row, samples = self.pairs[-1]
        update = Mock()
        for batch in (bad, bad + [bad[0]], bad + [(source, row, samples[1:])],
                      bad + [(dict(source, version=1), row, samples)],
                      bad + [(dict(source, version=4), row, samples)],
                      bad + [(dict(source, catalog="other"), row, samples)]):
            with self.assertRaises(ValueError):
                train_batch(self.bank, batch, update, lambda _: None)
        update.assert_not_called()

    def test_previous_version_preserves_intervening_changes(self):
        self.assertTrue(eligible("a", "b", "a"))
        self.assertFalse(eligible("x", "b", "a"))
        before = {"1": [0.25] * 32}
        current = {"1": [0.5] * 32, "2": [1.0] * 32, "3": [1.9] * 32}
        candidate = {"1": [0.375] * 32, "3": [0.5] * 32}
        result = rebase(before, current, candidate)
        self.assertEqual(result["1"], [0.625] * 32)
        self.assertEqual(result["2"], current["2"])
        self.assertEqual(result["3"], [2.0] * 32)
        self.assertEqual(current["1"], [0.5] * 32)
        with self.assertRaises(ValueError):
            rebase(before, current, {})


if __name__ == "__main__":
    unittest.main()
