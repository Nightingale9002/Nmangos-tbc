"""Offline guard for casts interrupted by rejected movement. Run with Python 3."""

from pathlib import Path
import re
import unittest


PLAYERBOT = Path(__file__).resolve().parents[3] / "src/modules/PlayerBots/playerbot"


def source(path):
    code = (PLAYERBOT / path).read_text(encoding="utf-8-sig")
    code = re.sub(r"//[^\n]*|/\*.*?\*/", "", code, flags=re.S)
    return re.sub(r"\s+", "", code)


class EscapeCastTest(unittest.TestCase):
    def test_rejected_vashj_route_keeps_cast(self):
        # The only movement interrupt must check the request result AND the live
        # spline. A valid destination alone did not prevent the VJ87 cast loop.
        code = source("encounters/vashj/vashj.cpp")
        self.assertEqual(code.count("InterruptNonMeleeSpells("), 0)
        self.assertEqual(code.count("InterruptSlotCast("), 1)
        self.assertIn(
            "if(moved&&!bot->movespline->Finalized()&&bot->IsNonMeleeSpellCasted(false))"
            "encounterposition::InterruptSlotCast(", code,
        )

    def test_hazard_escape_waits_for_launch(self):
        # The final movement hook can still reject a prechecked path.
        code = source("strategy/values/HazardsValue.cpp")
        escape = code.split("HazardEscapeEscapeFromHazardsImpl(", 1)[1]
        escape = escape.split("HazardEscapeEscapeFromHazards(", 1)[0]
        self.assertEqual(escape.count("InterruptNonMeleeSpells("), 1)
        self.assertIn(
            "if(MoveAlongPath(bot,path,options)){bot->InterruptNonMeleeSpells(false);",
            escape,
        )


if __name__ == "__main__":
    unittest.main()
