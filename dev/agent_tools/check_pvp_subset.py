"""Check batch resets and trace invariants without importing lab dependencies."""
import csv
import json
import subprocess
import sys
import tempfile
from pathlib import Path


def run(binary, snapshot, scenario, count, seed, trace):
    lines = subprocess.check_output([binary, snapshot, scenario, str(count), str(seed), trace]).splitlines()
    results = [json.loads(line) for line in lines]
    if len(results) != count+1 or results[-1]['completed'] != count:
        raise ValueError('Incomplete batch')
    return results[:-1]


def check(binary, snapshot, scenario):
    with tempfile.TemporaryDirectory() as temp:
        first = Path(temp) / 'first.csv'
        other = Path(temp) / 'other.csv'
        batch = run(binary, snapshot, scenario, 10, 42, first)
        for index, result in enumerate(batch):
            if run(binary, snapshot, scenario, 1, 42+index, other) != [result]:
                raise ValueError(('Reset changed the result', index))
            if not index and first.read_bytes() != other.read_bytes():
                raise ValueError('Seed 42 trace changed')
        with first.open(newline='') as stream:
            events = list(csv.DictReader(stream))
        if any(int(row['ms']) % 50 for row in events):
            raise ValueError('Off-tick event')
        missing = {'cast', 'damage', 'aura', 'expire', 'interrupt', 'heal', 'category', 'gcd', 'move'} - {
            row['event'] for row in events}
        if missing:
            raise ValueError(('Unexercised mechanics', sorted(missing)))
        expiry = {}
        for row in events:
            if row['event'] in ('category', 'gcd'):
                key = row['guid'], row['event'], row['id']
                if int(row['ms']) < expiry.get(key, 0):
                    raise ValueError(('Cooldown overlap', row))
                expiry[key] = int(row['ms']) + int(row['value'])
        print('10 replay checks passed. Seed 42 trace and cooldown boundaries passed.')


if __name__ == '__main__':
    check(*sys.argv[1:])
