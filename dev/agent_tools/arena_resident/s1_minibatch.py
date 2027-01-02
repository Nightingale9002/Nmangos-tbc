"""Frozen paired samples for a single asynchronous arena learner."""
from collections import Counter

PAIRS = 8
ZERO = (0.0,) * 32


def eligible(source, current, parent_sha):
    return (source == current or
            (parent_sha is not None and source == parent_sha))


def validate_pair(row, samples):
    if len(row["left_specs"]) != 2 or len(row["right_specs"]) != 2:
        raise ValueError("expected two seats per side")
    seats = row["left_specs"] + row["right_specs"]
    expected = {(row["seed"], side, i): key for side in (0, 1)
                for i, key in enumerate(seats)}
    for key, _, ticket in samples:
        if expected.pop(tuple(ticket), None) != key:
            raise ValueError("duplicate or incorrect seat")
    if expected:
        raise ValueError("incomplete pair")


def rebase(base, current, candidate):
    """Carry only the candidate's change; preserve actions learned since sampling."""
    if not base.keys() <= candidate.keys() or not base.keys() <= current.keys():
        raise ValueError("truncated policy")
    result = current.copy()
    for action, values in candidate.items():
        before = base.get(action, ZERO)
        now = current.get(action, ZERO)
        if values != before or action not in result:
            result[action] = [max(-2.0, min(2.0, x + (y - z)))
                              for x, y, z in zip(now, values, before, strict=True)]
    return result


def train_batch(current, pairs, update, check, *, expected=PAIRS):
    if expected not in (PAIRS, 2 * PAIRS) or len(pairs) != expected:
        raise ValueError("incomplete batch")
    changes, seeds, counts = [], set(), Counter()
    for source, row, samples in pairs:
        lag = current["version"] - source["version"]
        if source["catalog"] != current["catalog"] or lag not in (0, 1):
            raise ValueError("invalid policy source")
        validate_pair(row, samples)
        if row["seed"] in seeds:
            raise ValueError("duplicate pair")
        seeds.add(row["seed"])
        for key, weights, ticket in samples:
            check(weights)
            if ticket[2]//2==row.get('frozen_side'):continue
            if lag:
                weights = rebase(source["profiles"][key], current["profiles"][key], weights)
            counts[key] += 1
            changes.append((key, weights, tuple(ticket)))
    result = update(current, changes, set(counts))
    if result["version"] != current["version"] + 1 or result["catalog"] != current["catalog"]:
        raise ValueError("unexpected version or catalog")
    for key, policy in current["profiles"].items():
        if result["trained"][key] != current["trained"][key] + counts[key]:
            raise ValueError("counter mismatch")
        if not counts[key] and result["profiles"][key] != policy:
            raise ValueError("untrained role changed")
    return result
