"""Build static SQL for an audited inventory. No implicit connection or execution."""
from playerbot_data import ident, layout

WORLD = 'tbcmangos'
CHAR = 'tbccharacters'
CUSTOM = 'ai_playerbot_custom_strategy'
ARENA = 'ai_playerbot_boss_arena'
PUBLIC = sorted(t for t, role in layout().items() if role != 'characters')
# These five tables are materialized from checked rows before prepare().
# boss_point stays writable throughout the transition.
STAGED = sorted('ai_playerbot_boss' + suffix for suffix in ('', '_group', '_rule', '_hazard', '_position'))
BRIDGE = sorted(set(PUBLIC) - set(STAGED))
PRIVATE = sorted(t for t, role in layout().items() if role != 'world')


def ref(db, name):
    return ident(db) + '.' + ident(name)


def world(name):
    return ref(WORLD, name)


def char(name):
    return ref(CHAR, name)


def drop(kind, names):
    return 'DROP ' + kind + ' IF EXISTS ' + ', '.join(names)


def rename(pairs):
    return 'RENAME TABLE ' + ', '.join(a + ' TO ' + b for a, b in pairs)


def prepare(legacy):
    # The running old binary still owns the character tables. Updatable views
    # allow the stock release queue to roll back without copying live writes.
    for t in BRIDGE:
        clause = " WHERE owner=0 AND LEFT(name,5)<>'boss_' WITH CASCADED CHECK OPTION" if t == CUSTOM else ''
        yield ('CREATE OR REPLACE ALGORITHM=MERGE SQL SECURITY INVOKER VIEW '
               + world('split_next_' + t) + ' AS SELECT * FROM ' + char(t) + clause)
    pairs = [(world(t), world('split_old_' + t)) for t in sorted(legacy)]
    pairs.extend((world('split_next_' + t), world(t)) for t in BRIDGE)
    pairs.extend((world('split_new_' + t), world(t)) for t in STAGED)
    yield rename(pairs)


def finalize(public_values):
    # Source data must be server-specific literal tuples from the verified
    # snapshot, including IDs. Private rows never leave the character schema.
    staged = world('split_public_strategy')
    yield 'CREATE TABLE IF NOT EXISTS ' + staged + ' LIKE ' + char(CUSTOM)
    if public_values:
        yield ('INSERT IGNORE INTO ' + staged + ' (id,name,idx,owner,action_line) VALUES '
               + ','.join(public_values))
    pairs = []
    for t in BRIDGE:
        pairs.append((world(t), world('split_view_' + t)))
        pairs.append((staged if t == CUSTOM else char(t), world(t)))
    yield rename(pairs)


def finish(ids, legacy, retired):
    if ids:
        yield ('DELETE FROM ' + char(CUSTOM) + ' WHERE owner=0 AND id IN ('
               + ','.join(str(int(i)) for i in ids) + ')')
    yield drop('VIEW', [world('split_view_' + t) for t in BRIDGE])
    yield drop('TABLE', [world('split_old_' + t) for t in sorted(legacy)])
    yield drop('TABLE', [char(t) for t in sorted(retired)])
