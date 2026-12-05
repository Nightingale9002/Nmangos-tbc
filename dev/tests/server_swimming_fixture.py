#!/usr/bin/env python3
"""Run current server swimming decisions offline in local WSL Ubuntu-20.04.

Extracts real Unit swim methods, the Unit::Update swim block, Launch water and
speed blocks, and PlayerBots UpdateMovementState. Geometry, navigation, actors,
packets, and configuration are stubbed. This is not a map or in-game test.
"""
from pathlib import Path
import argparse
import hashlib
import json
import os
import re
import subprocess
import tempfile

REPO = Path(__file__).resolve().parents[2]
TEMPLATE = Path(__file__).with_suffix('.cpp.in')


def extract(text, signature, semicolon=False):
    """Keep production text verbatim while ignoring literal/comment braces."""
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


def generate():
    paths = {
        'unit': 'src/game/Entities/Unit.cpp',
        'object': 'src/game/Entities/Object.h',
        'create': 'src/game/Entities/Object.cpp',
        'visibility': 'src/game/Grids/GridNotifiers.cpp',
        'spline': 'src/game/Movement/MoveSplineInit.cpp',
        'collision': 'src/game/Movement/MovementCollision.h',
        'action': 'src/modules/PlayerBots/playerbot/strategy/actions/MovementActions.cpp',
    }
    source, hashes = {}, {}
    for key, relative in paths.items():
        path = REPO / relative
        source[key] = path.read_text(encoding='utf-8-sig')
        hashes[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    direct = extract(source['create'], 'void Object::SendCreateUpdateToPlayer(')
    batch = extract(source['visibility'], 'void VisibleNotifier::Notify()')
    direct_swim = extract(direct, 'if (GetTypeId() == TYPEID_PLAYER)')
    batch_swim = extract(batch, 'if (vItr->GetTypeId() == TYPEID_PLAYER)')
    direct_send = extract(direct, 'for (size_t i = 0; i < updateData.GetPacketCount(); ++i)')
    batch_send = extract(batch, 'if (i_data.HasData())')
    assert direct.index(direct_swim) > direct.index(direct_send) + len(direct_send)
    assert batch.index(batch_swim) > batch.index(batch_send) + len(batch_send)
    replacements = {
        '@DIRECT_SWIM@': direct_swim,
        '@BATCH_SWIM@': batch_swim,
        '@MOVEMENT_FLAGS@': extract(source['object'], 'enum MovementFlags', True),
        '@SPEED_TYPE@': extract(source['object'], 'static inline UnitMoveType GetSpeedType(MovementFlags f)'),
        '@SERVER_MOVER@': extract(source['collision'], 'inline bool IsServerDrivenMover(Unit const& unit)'),
        '@RESTORE_DEPTH@': extract(source['collision'], 'inline void RestoreSwimPathDepth('),
        '@UNIT_METHODS@': '\n\n'.join(extract(source['unit'], signature) for signature in [
            'float Unit::GetSwimSurfaceDepth() const',
            'float Unit::GetSwimStartDepth() const',
            'float Unit::GetSwimDepthForWaterDepth(float waterDepth) const',
            'bool Unit::ShouldSwimAtCurrentPosition(',
            'void Unit::SetSwim(bool enable)',
            'void Unit::SendSwimState(Player* observer) const',
            'bool Unit::SinkToSwimOriginDepth(bool sendMove)',
        ]),
        '@UPDATE_SWIM@': extract(source['unit'], 'if (IsAlive() && Movement::IsServerDrivenMover(*this) && CanSwim()'),
        '@WATER_BLOCK@': extract(source['spline'], re.search(
            r'if \((?:!pathEmpty && )?Movement::IsServerDrivenMover\(unit\) && !transport && !transportInfo &&',
            source['spline'])[0]),
        '@VELOCITY_BLOCK@': extract(source['spline'], 'if (args.velocity == 0.f)'),
        '@ACTION_METHOD@': extract(source['action'], 'void MovementAction::UpdateMovementState()'),
    }
    text = TEMPLATE.read_text(encoding='utf-8')
    for key, value in replacements.items():
        text = text.replace(key, value)
    if re.search(r'@[A-Z_]+@', text):
        raise RuntimeError('Unresolved fixture placeholder')
    hashes[str(TEMPLATE.relative_to(REPO))] = hashlib.sha256(TEMPLATE.read_bytes()).hexdigest()
    hashes[str(Path(__file__).relative_to(REPO))] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    return text, hashes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compiler', default='g++-10')
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    generated, hashes = generate()
    temporary = tempfile.TemporaryDirectory(prefix='server-swimming-') if not args.out else None
    base = args.out or Path(temporary.name)
    base.mkdir(parents=True, exist_ok=True)
    fixture, binary = base / 'fixture.cpp', base / 'fixture'
    fixture.write_text(generated, encoding='utf-8')
    command = [args.compiler, '-std=c++17', '-Wall', '-Wextra', '-Werror',
               '-Wno-unused-parameter', '-fsanitize=address,undefined',
               '-fno-omit-frame-pointer', '-g', str(fixture), '-o', str(binary)]
    subprocess.run(command, check=True)
    env = dict(os.environ, ASAN_OPTIONS='detect_leaks=0:abort_on_error=1',
               UBSAN_OPTIONS='halt_on_error=1:print_stacktrace=1')
    result = subprocess.run([str(binary)], check=False, env=env)
    (base / 'manifest.json').write_text(json.dumps({
        'source_sha256': hashes, 'compile': command, 'exit_code': result.returncode,
    }, indent=2) + '\n', encoding='utf-8')
    if temporary:
        temporary.cleanup()
    raise SystemExit(result.returncode)


if __name__ == '__main__':
    main()
