"""No server, database or client required."""
import csv
import json
from pathlib import Path
import tempfile
import unittest

from .dps import report


class DamageCheck(unittest.TestCase):
    def test_isolated_pull(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            pull = dict(engaged_at=100, combat_s=20, instance=4, boss_guid=(24239 << 24) | 42)
            roster = [dict(guid=i, name=str(i), spec="fire") for i in (1, 2)]
            packet = dict(time=101, direction="S2C", opcode="SMSG_SPELL_FAILURE",
                          payload="0101be69000025")
            (base / "packets.jsonl").write_text(json.dumps(packet), encoding="utf-8")
            row = [102, 568, 4, "SPELL_DAMAGE", 1, "A", 0, "P", 1,
                   42, "Boss", 24239, "C", 0, 27070, 200, 4, 0]
            with (base / "instance_only.csv").open("w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(row)
                for index, value in [(0, 99), (0, 121), (2, 8), (4, 3), (13, 1), (11, 24245)]:
                    copy = row[:]
                    copy[index] = value
                    writer.writerow(copy)
                writer.writerow(row[:3] + ["UNIT_DIED"] + row[4:9] + [2, "B", 0, "P", 1, 0, 0, 0, 0])
            stats = report(base, pull, roster, [24243])
            self.assertEqual(stats["team_dps"], 10)
            self.assertEqual(stats["excluded"], {24245: 200})
            active, dead = stats["players"]
            self.assertEqual(active["interrupts"], 1)
            self.assertEqual(active["gaps"], [[2, 20]])
            self.assertEqual(dead["gaps"], [])
            self.assertEqual(dead["peer_pct"], 0)
