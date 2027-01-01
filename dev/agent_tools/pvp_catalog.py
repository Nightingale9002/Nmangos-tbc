"""Offline PvP curriculum inputs. Generate once from the isolated lab, never during training."""
import itertools
import json
from contextlib import ExitStack
from pathlib import Path
import re
import sys
from pvp_fixtures import talent_fixtures, SLOTS
from pvp_lab import DEFAULT_RUNTIME, check_runtime
from pvp_snapshot import connect

# Horde race, medallion, armor itemset and weapons by loadout. S1 budget, optional slots omitted.
GEAR = {
    1: (2,30344,{'arms':(567,28299),'fury':(567,28295,28307),'prot':(567,28295,28358)}),
    2: (10,28242,{'holy':(690,32451,28358),'ret':(583,28298)}),
    3: (2,28243,{'hunter':(586,28298,0,28294)}),
    4: (5,28240,{'rogue':(577,28295,28310),'daggers':(577,28312,28310)}),
    5: (5,30346,{'heal':(687,32451,32452),'shadow':(581,32450,28346)}),
    7: (2,30345,{'elem':(580,32450,28358),'enhan':(578,28308,28308),'resto':(686,32451,28358)}),
    8: (5,28239,{'mage':(579,24557)}),
    9: (5,30343,{'lock':(568,28297,28346),'destro':(615,28297,28346)}),
    11:(6,28241,{'resto':(685,32451,32452),'balance':(585,32450,28346),'feral':(584,28476)}),
}

def role(cls,name):
    if cls==4 and any(s in name for s in ('ambush','mutilate')): return 'daggers'
    if cls==11 and 'restokin' in name: return 'balance'
    return next((k for k in GEAR[cls][2] if k in name),next(iter(GEAR[cls][2])))

def generate(runtime):
    root=check_runtime(runtime)
    conf=(root/'mangosd.conf').read_text()
    data=Path(re.search(r'^DataDir\s*=\s*"([^"]+)"',conf,re.M)[1])
    ai=root/'aiplayerbot.conf'
    names={f'{c}.{i}':name.strip() for c,i,name in re.findall(
        r'^AiPlayerbot\.PremadeSpecName\.(\d+)\.(\d+)\s*=\s*(pvp .+)$',ai.read_text(encoding='utf-8-sig'),re.M)}
    profiles={key:(int(c),int(i),GEAR[int(c)][0],()) for key in names for c,i in [key.split('.')]}
    builds=talent_fixtures(data,ai,profiles,{},catalog=True)
    sets={a[0] for _,_,groups in GEAR.values() for a in groups.values()}
    ids={e for _,med,groups in GEAR.values() for a in groups.values() for e in (med,*a[1:]) if e}
    with ExitStack() as st:
        cur=connect(st,conf,'World')
        cur.execute('SELECT entry,name,InventoryType,AllowableClass,AllowableRace,RequiredLevel,ItemLevel,itemset,maxcount '
                    'FROM item_template WHERE entry IN %s OR (itemset IN %s AND ItemLevel=123)',(tuple(ids),tuple(sets)))
        items={row['entry']:row for row in cur.fetchall()}
        cur.execute('SELECT * FROM item_template WHERE entry IN %s',((23737,32413,4390,10720,23836,23835,23824,35581,10588,7189,22829,22832,5634),))
        tools={row['entry']:row for row in cur.fetchall()}
        use={row[f'spellid_{i}'] for row in tools.values() for i in range(1,6) if row[f'spellid_{i}']>0}
        spells={}
        while use-spells.keys():
            batch=use-spells.keys()
            cur.execute('SELECT * FROM spell_template WHERE Id IN %s',(tuple(batch),))
            for row in cur.fetchall():
                spells[row['Id']]=row
                use.update(row[f'EffectTriggerSpell{i}'] for i in range(1,4) if row[f'EffectTriggerSpell{i}']>0)
            if batch-spells.keys(): raise ValueError(('missing item spell',batch-spells.keys()))
    slots=dict(SLOTS,off_hand={13,14,22,23},ranged={15,25,26})
    out={}; reject={}
    for key,legal in builds.items():
        if len(legal)!=1:
            reject[key]=len(legal)
            continue
        spec=legal[0]
        cls=spec['class_id']
        race,med,groups=GEAR[cls]
        kind=role(cls,names[key])
        tier,*weapons=groups[kind]
        armor=sorted((i for i,v in items.items() if v['itemset']==tier),
                     key=lambda i: 5 if items[i]['InventoryType']==20 else items[i]['InventoryType'])
        if len(armor)!=5: raise ValueError((tier,armor))
        chosen=dict(zip(slots,[*armor,med,*weapons]))
        for slot,e in chosen.items():
            if not e: continue
            v=items[e]
            if (not v['AllowableClass'] & (1<<(cls-1)) or not v['AllowableRace'] & (1<<(race-1))
                or v['InventoryType'] not in slots[slot] or v['RequiredLevel']>70
                or v['ItemLevel']!=(115 if slot=='medallion' else 123)
                or 0<v['maxcount']<list(chosen.values()).count(e)):
                raise ValueError((key,slot,e))
        spec.update(label=names[key],locked_slots={k:v for k,v in chosen.items() if v},
                    engineering=375,role=kind,combat_ready=False)
        out[key]=spec
    unique,aliases={},{}
    for key,spec in out.items():
        identity=(spec['class_id'],spec['race_id'],tuple(sorted(spec['talent_ranks'].items())),
                  tuple(sorted(spec['locked_slots'].items())))
        if identity in unique:
            aliases[key]=unique[identity]
        else:
            unique[identity]=key
    pairs=[(a,b) for a,b in itertools.combinations(unique.values(),2) if out[a]['class_id']!=out[b]['class_id']]
    return dict(specs=out,aliases=aliases,excluded=reject,items=items,tools=tools,tool_spells=spells,planned_only=pairs)

if __name__=='__main__':
    report=generate(DEFAULT_RUNTIME)
    with Path(sys.argv[1]).open('x',encoding='utf8') as f:
        json.dump(report,f,ensure_ascii=False,allow_nan=False)
    print('classes',len({s['class_id'] for s in report['specs'].values()}),'specs',len(report['specs']),
          'excluded',report['excluded'],'aliases',report['aliases'],'pairings',len(report['planned_only']),'items',len(report['items']),
          'tools',len(report['tools']),'tool spells',len(report['tool_spells']))
