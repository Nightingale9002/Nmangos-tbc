#include "playerbot/FillDamagePolicy.h"
#include <cassert>
#include <cmath>
#include <iostream>
int main() {
    using namespace ai::filldamage;
    unsigned checks = 0;
    for (int haste = 50; haste <= 150; ++haste) {
        int fb = 2500 * haste / 100, scorch = 1500 * haste / 100;
        int gcd = std::max(1000, scorch);
        assert(Score(1800, fb, gcd, 1) > Score(900, scorch, gcd, 1)); ++checks;
        assert(Score(0, fb, gcd, 1) == 0); ++checks;
        assert(Score(500, 0, gcd, 1) == Score(500, gcd, gcd, 1)); ++checks;
        assert(Score(3500, 5000, gcd, 1) < Score(3500, 2500, gcd, 1)); ++checks;
        assert(Score(1800, fb, gcd, 0) == 0); ++checks;
    }
    assert(std::abs(Expected(1000, 20, 2, 0, 25) - 900) < .01); ++checks;
    assert(Expected(1000, 100, 2, 100, 0) == 0); ++checks;
    assert(Expected(1000, 100, 2, 0, 100) == 0); ++checks;
    std::cout << "FillDamagePolicy: " << checks << " production-policy checks passed\n";
}
