#!/usr/bin/env python3
"""Run the actual TimerAI.cpp combat timeline without a game server."""
from pathlib import Path
import subprocess
import tempfile
repo = Path(__file__).resolve().parents[2]
source = repo/'src/game/AI/ScriptDevAI/base/TimerAI.cpp'
driver = r'''
#include "AI/ScriptDevAI/base/TimerAI.h"
#include <cassert>
#include <iostream>
struct TestAI : CombatActions {
    TestAI() : CombatActions(2) { AddCombatAction(0, 35500u); AddCombatAction(1, true); }
    void ExecuteActions() override {}
};
int main() {
    TestAI ai; uint32 t = 999;
    assert(ai.GetCombatActionRemaining(0,t) && t == 35500);
    assert(!ai.GetCombatActionRemaining(1,t));
    assert(!ai.GetCombatActionRemaining(100,t));
    ai.UpdateTimers(1000,true);
    assert(ai.GetCombatActionRemaining(0,t) && t == 34500);
    // Native Enfeeble reschedules the same Nova action.
    ai.ResetCombatAction(0,5000u);
    assert(ai.GetCombatActionRemaining(0,t) && t == 5000);
    ai.UpdateTimers(5000,true);
    assert(ai.GetCombatActionRemaining(0,t) && t == 0);
    ai.UpdateTimers(3000,true); // cast delayed by another action: remains due
    assert(ai.GetCombatActionRemaining(0,t) && t == 0);
    ai.DisableCombatAction(0);
    assert(!ai.GetCombatActionRemaining(0,t));
    ai.ResetCombatAction(0,10000u); // phase three's first Nova
    assert(ai.GetCombatActionRemaining(0,t) && t == 10000);
    ai.UpdateTimers(1000,true);
    assert(ai.GetCombatActionRemaining(0,t) && t == 9000);
    ai.ResetCombatAction(0,30000u);
    assert(ai.GetCombatActionRemaining(0,t) && t == 30000);
    ai.ResetTimersOnEvade();
    assert(ai.GetCombatActionRemaining(0,t) && t == 35500);
    assert(!ai.GetCombatActionRemaining(1,t));
    std::cout << "CombatActions forecast: 13 native-timer checks passed\n";
}
'''
with tempfile.TemporaryDirectory(prefix='forecast-test-') as d:
    root = Path(d)
    stubs = {
        'Platform/Define.h':'#pragma once\n#include <cstdint>\nusing uint32 = uint32_t;\n',
        'Util/Util.h':'#pragma once\n#include "Platform/Define.h"\ninline uint32 urand(uint32 lo, uint32) { return lo; }\n',
        'Chat/Chat.h':'#pragma once\nstruct ChatHandler { template<class... T> void PSendSysMessage(T...) {} };\n',
        'Log/Log.h':'#pragma once\nstruct TestLog { template<class... T> void outError(T...) {} }; inline TestLog sLog;\n',
    }
    for name,text in stubs.items():
        p=root/name; p.parent.mkdir(parents=True,exist_ok=True); p.write_text(text)
    (root/'test.cpp').write_text(driver)
    subprocess.run(['g++','-std=c++17','-Wall','-Wextra','-Werror','-fsanitize=address,undefined','-g',
        '-I'+str(root),'-I'+str(repo/'src/game'),str(source),str(root/'test.cpp'),'-o',str(root/'test')],check=True)
    subprocess.run([str(root/'test')],check=True)
