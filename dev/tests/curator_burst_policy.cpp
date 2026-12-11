#include "playerbot/BossBurstPolicy.h"
#include "playerbot/encounters/prince/prince.h"
#include <cassert>
#include <iostream>
int main() {
    using namespace ai::bossburst;
    unsigned checks = 0;
    for (auto const hp : { 60.01f, 60.0f, 59.99f, 30.0f })
    {
        assert(ai::prince::BurstReady(hp) == (hp != 60.01f));
        ++checks;
    }
    for (bool encounter : {false, true}) for (bool alive : {false, true})
    for (bool engaged : {false, true}) for (bool evocation : {false, true}) {
        Decision d = Decide(encounter, alive, engaged, evocation);
        assert(d == ((!encounter || !alive || !engaged) ? Decision::Inherit : evocation ? Decision::Release : Decision::Hold)); ++checks;
        for (auto name : {"arcane power", "icy veins", "avenging wrath", "bestial wrath", "bloodlust", "rapid fire", "adrenaline rush", "death wish", "elemental mastery"}) {
            assert(OffensiveCooldown(name)); ++checks;
            assert(Allows(d, OffensiveCooldown(name)) == (d != Decision::Hold)); ++checks;
        }
        for (auto name : {"frostbolt", "scorch", "evocation", "shamanistic rage", "shadowfiend", "innervate", "ice block", "healing potion", "mana potion"}) {
            assert(!OffensiveCooldown(name)); ++checks;
            assert(Allows(d, OffensiveCooldown(name))); ++checks;
        }
    }
    std::cout << "BossBurstPolicy: " << checks << " production-policy checks passed\n";
}
