#!/usr/bin/env python3
"""Exercise real NPC spell-immunity admission and UnitAI state methods offline.

Run in local WSL Ubuntu-20.04 with Python 3 and g++-10. The real production
SpellImmunity.h is included; selected Unit/SpellMgr/UnitAI definitions are read
verbatim from current sources. The fixture stubs actor data, relationship,
positivity, resources, cooldown readiness, script registration,
AI scheduling/action execution, and movement/melee interfaces.
It does not simulate a map, pathfinder, spell cast,
live aura lifecycle, or encounter dispatch, and is not an in-game test.
"""
from pathlib import Path
import argparse
import hashlib
import os
import re
import subprocess
import tempfile


REPO = Path(__file__).resolve().parents[2]
FIXTURE = Path(__file__).with_suffix('.cpp.in')


def extract(text, signature, semicolon=False):
    """Extract production text intact, ignoring comment and literal braces."""
    start = text.index(signature)
    masked = re.sub(r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'',
                    lambda match: ' ' * len(match[0]), text)
    brace = masked.index('{', start)
    depth, end = 1, brace + 1
    while depth:
        depth += (masked[end] == '{') - (masked[end] == '}')
        end += 1
    if semicolon:
        end = masked.index(';', end) + 1
    return text[start:end]


def read(relative):
    path = REPO / relative
    text = path.read_text(encoding='utf-8-sig')
    print('{} sha256={}'.format(relative, hashlib.sha256(path.read_bytes()).hexdigest()))
    return text


def generate():
    units = read('src/game/Entities/Unit.cpp')
    ai = read('src/game/AI/BaseAI/UnitAI.cpp')
    mgr = read('src/game/Spells/SpellMgr.h')
    read('src/game/AI/BaseAI/SpellImmunity.h')
    enum_sources = {
        'src/game/Server/DBCEnums.h': ['SpellEffectIndex', 'SpellEffectIndexMask'],
        'src/game/Globals/SharedDefines.h': [
            'Powers', 'SpellSchools', 'SpellSchoolMask', 'Mechanics',
            'SpellImmunity', 'SpellPreventionType'],
        'src/game/Spells/SpellDefines.h': [
            'SpellAttributes', 'SpellAttributesEx', 'SpellAttributesEx2',
            'SpellAttributesEx3', 'SpellAttributesEx4', 'SpellAttributesEx5',
            'SpellAttributesEx6'],
        'src/game/Spells/SpellEffectDefines.h': ['SpellEffects'],
        'src/game/Spells/SpellAuraDefines.h': ['AuraType'],
        'src/game/Spells/SpellTargetDefines.h': ['SpellTarget'],
        'src/game/Entities/Unit.h': ['UnitState', 'UnitFlags'],
        'src/game/AI/BaseAI/UnitAI.h': ['CanCastResult', 'RangeModeType', 'AIOrders'],
    }
    enums = []
    for path, names in enum_sources.items():
        text = read(path)
        for name in names:
            enums.append(extract(text, 'enum ' + name, True))
    for path, macro in [('src/game/Server/DBCEnums.h', 'MAX_EFFECT_INDEX'),
                        ('src/game/Globals/SharedDefines.h', 'MAX_POWERS'),
                        ('src/game/Globals/SharedDefines.h', 'MAX_SPELL_IMMUNITY')]:
        text = (REPO / path).read_text(encoding='utf-8-sig')
        enums.append(re.search(r'^#define\s+' + macro + r'\s+[^\n]*', text, re.M)[0])
    core = '\n\n'.join([
        extract(mgr, 'inline bool IsAuraApplyEffect('),
        extract(mgr, 'inline bool IsAuraApplyEffects('),
        extract(mgr, 'inline bool IsSpellEffectDamage('),
        extract(mgr, 'inline bool IsSpellEffectsDamage('),
        extract(mgr, 'inline bool IsPositiveEffectMask('),
        extract(mgr, 'inline bool CanPierceImmuneAura('),
        extract(units, 'bool Unit::IsImmuneToDamage(SpellSchoolMask'),
        extract(units, 'bool Unit::IsImmuneToSpell(SpellEntry const*'),
        extract(units, 'bool Unit::IsImmuneToSpellEffect(SpellEntry const*'),
    ])
    ai_methods = '\n\n'.join(extract(ai, signature) for signature in [
        'void UnitAI::DoStartMovement(Unit* victim)',
        'bool UnitAI::CanExecuteCombatAction()',
        'bool UnitAI::IsMainSpellPrevented(SpellEntry const* spellInfo) const',
        'bool UnitAI::IsEligibleForDistancing() const',
        'void UnitAI::SetCurrentRangedMode(bool state)',
        'void UnitAI::OnSpellCooldownAdded(SpellEntry const* spellInfo)',
        'void UnitAI::OnSpellInterrupt(SpellEntry const* spellInfo)',
        'void UnitAI::UpdateSpellImmunityCombat()',
        'void UnitAI::UpdateAI(const uint32 diff)',
    ])
    return (FIXTURE.read_text(encoding='utf-8')
            .replace('@ENUMS@', '\n\n'.join(enums))
            .replace('@CORE@', core)
            .replace('@AI_METHODS@', ai_methods))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compiler', default='g++-10')
    args = parser.parse_args()
    source = generate()
    with tempfile.TemporaryDirectory(prefix='npc-spell-immunity-') as directory:
        base = Path(directory)
        fixture = base / 'fixture.cpp'
        fixture.write_text(source, encoding='utf-8')
        # These headers deliberately contain no shadow decision logic. All
        # fixture API declarations precede the production header inclusion.
        for header in ['Entities/Unit.h', 'Spells/SpellMgr.h',
                       'Spells/Scripts/SpellScript.h']:
            stub = base / header
            stub.parent.mkdir(parents=True, exist_ok=True)
            stub.write_text('#pragma once\n', encoding='utf-8')
        binary = base / 'fixture'
        subprocess.run([args.compiler, '-std=c++17', '-Wall', '-Wextra', '-Werror',
                        '-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g',
                        '-I' + str(base), '-I' + str(REPO / 'src/game'),
                        str(fixture), '-o', str(binary)], check=True)
        env = dict(os.environ, ASAN_OPTIONS='detect_leaks=0:abort_on_error=1',
                   UBSAN_OPTIONS='halt_on_error=1:print_stacktrace=1')
        subprocess.run([str(binary)], env=env, check=True)


if __name__ == '__main__':
    main()
