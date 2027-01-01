"""Build a local-only PvP fixture. No gameplay calculations live here."""
import argparse
import hashlib
import json
import re
import struct
from contextlib import ExitStack
from pathlib import Path

import pymysql
from pvp_lab import LAB_SCHEMA, check_runtime, dbc_rows


def connect(stack, conf, label):
    value, = re.findall(r'^' + label + r'DatabaseInfo\s*=\s*"([^"]+)"', conf, re.M)
    host, port, user, password, schema = value.split(';')
    if host not in ('localhost', '127.0.0.1') or schema != LAB_SCHEMA[label]:
        raise ValueError('Only isolated lab schemas are allowed')
    db = stack.enter_context(pymysql.connect(host=host, port=int(port), user=user,
        password=password, database=schema, cursorclass=pymysql.cursors.DictCursor))
    cur = stack.enter_context(db.cursor())
    cur.execute('START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY')
    return cur


def rows(cur, query, *args):
    cur.execute(query, args)
    return list(cur.fetchall())


def one(cur, query, *args):
    result, = rows(cur, query, *args)
    return result


def export(runtime, scenario, live=None):
    conf = (check_runtime(runtime) / 'mangosd.conf').read_text(encoding='utf8')
    data = Path(re.search(r'^DataDir\s*=\s*"([^"]+)"', conf, re.M)[1])
    def dbc(name):
        for row in dbc_rows(data / 'dbc' / (name + '.dbc')):
            yield struct.unpack_from('<' + 'I' * (len(row) // 4), row)

    actors = scenario['actors']
    if len(actors) != 2 or actors[0]['guid'] == actors[1]['guid']:
        raise ValueError('Two different actors required')
    fixture = dict(version=1, actors=actors, spells={}, items={}, summons={}, enchants={})
    roots, enchant_ids = set(), set()
    powers = {r[0]: r[2] for r in dbc('ChrClasses')}
    talents = list(dbc('Talent'))
    with ExitStack() as stack:
        c, w = (connect(stack, conf, label) for label in ('Character', 'World'))
        for actor in actors:
            guid = actor['guid']
            actor.update(one(c, 'SELECT class,race,level,health,power1,power2,map,position_x,'
                'position_y,position_z,online FROM characters WHERE guid=%s', guid))
            if actor['map'] or actor['health'] <= 0:
                raise ValueError('Expected living saved lab actors on map 0')
            actor['powerType'] = powers[actor['class']]
            known = {r['spell'] for r in rows(c, 'SELECT spell FROM character_spell '
                'WHERE guid=%s AND active=1 AND disabled=0', guid)}
            required = set(actor['actions'])
            if 'stanceSpell' in actor:
                required.add(actor['stanceSpell'])
            roots.update(actor.get('stanceOptions', []))
            if not required <= known:
                raise ValueError(('Not learned', required - known))
            talent_ids = {s for r in talents for s in r[4:9] if s}
            native = live[guid] if live is not None else None
            if native and 'talents' in native:
                if not set(native['talents']) <= talent_ids:
                    raise ValueError(('Unknown live talent', guid))
                known = (known - talent_ids) | set(native['talents'])
                if 'controlProc' in native:
                    roots.add(native['controlProc']['spell'])
                roots.update(aura['id'] for aura in native.get('shields', []))
                if 'chill' in native:
                    roots.update([native['chill']['armor'],native['chill']['spell']])
            actor['talents'] = sorted(known & talent_ids)
            actor['passives'] = sorted(r['Id'] for r in rows(w,
                'SELECT Id FROM spell_template WHERE Id IN %s AND Attributes & 64', tuple(sorted(known))))
            roots.update(required | set(actor['talents']) | set(actor['passives']))
            actor['skills'] = {r['skill']: r['value'] for r in rows(c,
                'SELECT skill,value FROM character_skills WHERE guid=%s ORDER BY skill', guid)}
            actor['pets'] = rows(c, 'SELECT id,entry,level,curhealth,curmana FROM character_pet '
                'WHERE owner=%s ORDER BY id', guid)
            for pet in actor['pets']:
                pet['spells'] = rows(c, 'SELECT spell,active FROM pet_spell WHERE guid=%s ORDER BY spell', pet['id'])
                roots.update(r['spell'] for r in pet['spells'])
            selected = set(actor['items']) | set(actor.get('reserveItems', []))
            actor['gear'] = rows(c, 'SELECT v.bag,v.slot,i.guid,i.itemEntry,i.count,i.enchantments,'
                'i.randomPropertyId,i.durability,i.charges FROM character_inventory v JOIN item_instance i '
                'ON i.guid=v.item WHERE v.guid=%s AND ((v.bag=0 AND v.slot<19) OR '
                '((v.bag<>0 OR v.slot BETWEEN 23 AND 38) AND i.itemEntry IN %s)) ORDER BY v.bag,v.slot',
                guid, tuple(sorted(selected) or [0]))
            ids = {r['itemEntry'] for r in actor['gear']}
            if native:
                ids.update(i for i in selected if native.get('items', {}).get(str(i), {}).get('requires_item') is False)
            if not selected <= ids:
                raise ValueError('Missing scripted item')
            for row in actor['gear']:
                enchant_ids.update(map(int, row['enchantments'].split()[::3]))
            for entry in sorted(ids):
                item = one(w, 'SELECT * FROM item_template WHERE entry=%s', entry)
                fixture['items'][entry] = item
                if item['RequiredSkill'] and actor['skills'].get(item['RequiredSkill'], 0) < item['RequiredSkillRank']:
                    raise ValueError(('Item skill missing', guid, entry))
                roots.update(item[f'spellid_{i}'] for i in range(1, 6) if item[f'spellid_{i}'] > 0)

        for r in dbc('SpellItemEnchantment'):
            if r[0] and r[0] in enchant_ids:
                fixture['enchants'][r[0]] = r[:13]
                roots.update(r[10+i] for i in range(3) if r[1+i] in (1, 3))
        if enchant_ids - {0} - fixture['enchants'].keys():
            raise ValueError('Missing enchantment')
        spells = fixture['spells']
        while roots - spells.keys() - {0}:
            batch = roots - spells.keys() - {0}
            for spell in rows(w, 'SELECT * FROM spell_template WHERE Id IN %s ORDER BY Id', tuple(sorted(batch))):
                spells[spell['Id']] = spell
                for i in range(1, 4):
                    roots.add(spell[f'EffectTriggerSpell{i}'])
                    if spell[f'Effect{i}'] == 28:
                        entry = spell[f'EffectMiscValue{i}']
                        if not entry or entry in fixture['summons']:
                            continue
                        pet = one(w, 'SELECT Entry,PetSpellDataId,SpellList FROM creature_template WHERE Entry=%s', entry)
                        pet['spells'] = []
                        for table in ('petcreateinfo_spell', 'creature_template_spells'):
                            for r in rows(w, f'SELECT * FROM {table} WHERE entry=%s', entry):
                                pet['spells'].extend(v for k, v in r.items() if k.lower().startswith('spell') and v)
                        roots.update(pet['spells'])
                        fixture['summons'][entry] = pet
            if batch - spells.keys():
                raise ValueError(('Missing spells', batch - spells.keys()))

    for name, key, fmt in [('SpellCategory', 'Category', 'I'), ('SpellCastTimes', 'CastingTimeIndex', 'iii'),
                           ('SpellRange', 'RangeIndex', 'ff'), ('SpellDuration', 'DurationIndex', 'iii'),
                           ('SpellRadius', 'EffectRadiusIndex', 'fff')]:
        ids = {v for s in spells.values() for k, v in s.items() if (k == key or (name == "SpellRadius" and k.startswith(key))) and v}
        if name == 'SpellCategory':
            ids.update(item['spellcategory_1'] for item in fixture['items'].values() if item['spellcategory_1'])
        fixture[name] = {r[0]: struct.unpack('<'+fmt, struct.pack('<'+'I'*len(fmt), *r[1:1+len(fmt)]))
                         for r in dbc(name) if r[0] in ids}
        if ids - fixture[name].keys():
            raise ValueError((name, ids - fixture[name].keys()))
    fixture['skillLines'] = {}
    for r in dbc('SkillLineAbility'):
        if r[2] in spells:
            fixture['skillLines'].setdefault(r[2], r[1])
    for a in actors:
        used = {fixture['skillLines'].get(s) for s in a['actions']}
        used.update(a.get('requiredSkills', []))
        if not set(a.get('requiredSkills', [])) <= a['skills'].keys():
            raise ValueError(('Missing combat proficiency', a['guid']))
        if 202 in used and a['skills'][202] < 375:
            raise ValueError(('Engineering below 375', a['guid']))
        a['skills'] = {k: v for k, v in a['skills'].items() if k in used}
        if abs(a['position_x']+13202) > 40 or abs(a['position_y']-277) > 40:
            raise ValueError('Actor outside the arena floor')
    tiles = {f"000{int(32-a['position_x']/(1600/3)):02}{int(32-a['position_y']/(1600/3)):02}.map"
             for a in actors}
    if tiles != {'0005631.map'}:
        raise ValueError('Place both actors in Gurubashi before export')
    fixture['terrain'] = {name: hashlib.sha256((data/'maps'/name).read_bytes()).hexdigest() for name in tiles}
    return fixture


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('runtime', type=Path)
    parser.add_argument('scenario', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    result = export(args.runtime, json.loads(args.scenario.read_text(encoding='utf8')))
    encoded = json.dumps(result, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
    args.output.write_bytes(encoded)
    print(hashlib.sha256(encoded).hexdigest(), {k: len(result[k]) for k in ('spells','items','enchants','summons')})
