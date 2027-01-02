"""Admission rules for paired arena rollouts. No worker may publish a policy."""


def choose(rows, occupied):
    """Pick the first job whose four seats have no policy in flight."""
    for index, row in rows:
        if occupied.isdisjoint(row["left_specs"] + row["right_specs"]):
            return index, row
    return None


def apply_pair(current, frozen, row, samples, seen, update):
    """Use the existing per-spec learner only if every sampled policy is current."""
    seed = row["seed"]
    if seed in seen:
        raise ValueError("already committed")
    seats = row["left_specs"] + row["right_specs"]
    if len(row["left_specs"]) != 2 or len(row["right_specs"]) != 2:
        raise ValueError("not a 2v2 pair")
    if frozen["catalog"] != current["catalog"]:
        raise ValueError("different policy catalog")
    for key in set(seats):
        if any(frozen[k][key] != current[k][key] for k in ("trained", "profiles")):
            raise ValueError("stale specialization")
    expected = {(seed, side, i): key for side in (0, 1)
                for i, key in enumerate(seats)}
    changes = []
    for key, weights, ticket in samples:
        ticket = tuple(ticket)
        if expected.pop(ticket, None) != key:
            raise ValueError("duplicate or mismatched sample")
        changes.append((key, weights, ticket))
    if expected:
        raise ValueError("missing side or seat")
    out = update(current, changes, set(seats))
    if out["version"] != current["version"] + 1 or out["catalog"] != current["catalog"]:
        raise ValueError("unexpected version or catalog")
    for key, policy in current["profiles"].items():
        if out["trained"][key] != current["trained"][key] + 2 * seats.count(key):
            raise ValueError("training counter mismatch")
        if (out["profiles"][key] == policy) != (key not in seats):
            raise ValueError("unexpected policy change")
    return out