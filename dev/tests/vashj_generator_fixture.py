#!/usr/bin/env python3
"""Check Vashj generator compatibility using an observed 18-byte cast request.

Run C++ checks only in local WSL Ubuntu-20.04 with g++-10. --static-only checks
the observed request and production integration without invoking a compiler.
The actual compatibility helper/session branch and SpellCastTargets read/write
methods are extracted from production. ByteBuffer/GUID transport, inventory,
object lookup, interaction checks and the old item-use handler are API stubs.
This verifies admission and delegation bytes, not real item consumption,
encounter execution, movement, or live client/server behavior.
"""
from pathlib import Path
import argparse
import hashlib
import os
import re
import struct
import subprocess
import tempfile


REPO = Path(__file__).resolve().parents[2]
# CMSG_CAST_SPELL payload captured sixteen times for generator 185051.
OBSERVED = bytes.fromhex('b1 5b 05 00 01 00 08 00 00 ff 5a 9e 53 db d2 02 10 f1')


def extract(text, signature, semicolon=False):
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
    print('{} sha256={}'.format(relative, hashlib.sha256(path.read_bytes()).hexdigest()), flush=True)
    return path.read_text(encoding='utf-8-sig')


def generate():
    assert len(OBSERVED) == 18
    spell, count, mask = struct.unpack_from('<IBI', OBSERVED)
    assert (spell, count, mask) == (351153, 1, 0x800)
    guid_mask, offset, guid = OBSERVED[9], 10, 0
    for byte in range(8):
        if guid_mask & (1 << byte):
            guid |= OBSERVED[offset] << (8 * byte)
            offset += 1
    assert offset == 18 and (guid >> 24) & 0xffffff == 185051 and guid & 0xffffff == 5480026

    handler = read('src/game/Spells/SpellHandler.cpp')
    helper = extract(handler, 'static SpellCastResult BuildVashjGeneratorUseItemPacket(')
    cast = extract(handler, 'void WorldSession::HandleCastSpellOpcode(')
    branch = extract(cast, 'if (spellId == 351153)')
    assert cast.index(branch) < cast.index('sSpellTemplate.LookupEntry<SpellEntry>(spellId)'), \
        'unknown client spell must be intercepted before ordinary lookup'
    assert 'HandleUseItemOpcode(useItemPacket)' in branch and 'return;' in branch
    use_item = extract(handler, 'void WorldSession::HandleUseItemOpcode(')
    assert 'BuildVashjGeneratorUseItemPacket' not in use_item and '351153' not in use_item
    assert 'FindItemProvidingSpell' not in handler, 'unrelated key-collision change must be absent'
    header = cast[cast.index('    uint32 spellId;'):cast.index('    // ignore for remote control state')]

    enums = []
    for path, names in {
        'src/game/Spells/SpellDefines.h': ['SpellCastResult'],
        'src/game/Spells/SpellTargetDefines.h': ['SpellCastTargetFlags'],
        'src/game/Entities/ItemPrototype.h': ['ItemSpelltriggerType'],
        'src/game/Entities/ObjectGuid.h': ['TypeID'],
        'src/game/Globals/SharedDefines.h': ['GameObjectFlags'],
    }.items():
        text = read(path)
        enums.extend(extract(text, 'enum ' + name, True) for name in names)
    for path, macro in [('src/game/Entities/ItemPrototype.h', 'MAX_ITEM_PROTO_SPELLS'),
                        ('src/game/Entities/Player.h', 'INVENTORY_SLOT_BAG_0')]:
        text = (REPO / path).read_text(encoding='utf-8-sig')
        enums.append(re.search(r'^#define\s+' + macro + r'\s+[^\n]*', text, re.M)[0])
    opcodes = read('src/game/Server/Opcodes.h')
    for name in ['CMSG_USE_ITEM', 'CMSG_CAST_SPELL']:
        value = re.search(r'\b' + name + r'\s*=\s*([^,\n]+)', opcodes)[1]
        enums.append('constexpr uint32 {} = {};'.format(name, value))
    spells = read('src/game/Spells/Spell.cpp')
    readers = '\n\n'.join(extract(spells, signature) for signature in [
        'void SpellCastTargets::read(ByteBuffer& data, Unit* caster)',
        'void SpellCastTargets::write(ByteBuffer& data) const',
    ])
    return (Path(__file__).with_suffix('.cpp.in').read_text(encoding='utf-8')
            .replace('@ENUMS@', '\n\n'.join(enums))
            .replace('@TARGET_IO@', readers)
            .replace('@HELPER@', helper)
            .replace('@PACKET_HEADER@', header)
            .replace('@BRANCH@', branch)
            .replace('@OBSERVED@', ', '.join(str(byte) for byte in OBSERVED)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compiler', default='g++-10')
    parser.add_argument('--static-only', action='store_true')
    args = parser.parse_args()
    source = generate()
    print('VashjGenerator: 7 packet/source checks passed', flush=True)
    if args.static_only:
        print('C++ checks not run (--static-only)', flush=True)
        return
    with tempfile.TemporaryDirectory(prefix='vashj-generator-') as directory:
        base = Path(directory)
        fixture = base / 'fixture.cpp'
        fixture.write_text(source, encoding='utf-8')
        binary = base / 'fixture'
        subprocess.run([args.compiler, '-std=c++17', '-Wall', '-Wextra', '-Werror',
                        '-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g',
                        str(fixture), '-o', str(binary)], check=True)
        env = dict(os.environ, ASAN_OPTIONS='detect_leaks=0:abort_on_error=1',
                   UBSAN_OPTIONS='halt_on_error=1:print_stacktrace=1')
        subprocess.run([str(binary)], env=env, check=True)


if __name__ == '__main__':
    main()
