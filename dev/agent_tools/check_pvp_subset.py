"""Check batch resets and trace invariants without importing lab dependencies."""
import csv
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path


def run(binary, snapshot, scenario, count, seed, trace):
    lines = subprocess.check_output([binary, snapshot, scenario, str(count), str(seed), trace]).splitlines()
    results = [json.loads(line) for line in lines]
    if len(results) != count+1 or results[-1]['completed'] != count:
        raise ValueError('Incomplete batch')
    return results[:-1]


def check_gurubashi(binary, snapshot, scenario, folder):
    """Fixed two-player regression cases. The trainer never imports these assertions."""
    data=json.loads(Path(snapshot).read_bytes())
    source=json.loads(Path(scenario).read_bytes())
    mage,warrior=source['expert']
    plan=folder/'mechanics.json'
    trace=folder/'mechanics.csv'
    if any(a['native']['engineering']!=375 for a in data['actors']):
        raise ValueError('Engineering skill changed')
    for a in data['actors']:
        for item in a['reserveItems']:
            gate=a['native']['items'][str(item)]
            if gate['requires_item'] or not gate['usable']:
                raise ValueError('Unexpected item cheat policy')
    cx,cy=data['floor']['center']

    def trial(actions):
        plan.write_text(json.dumps(dict(actors=source['actors'],script=actions)))
        run(binary,snapshot,plan,1,42,trace)
        with trace.open(newline='') as stream:
            events=list(csv.DictReader(stream))
        if any(math.hypot(float(e['x'])-cx,float(e['y'])-cy)>25.001 or int(e['ms'])%50 for e in events):
            raise ValueError('Outside scene or off tick')
        return events

    def hits(rows,event,spell=None):
        return [r for r in rows if r['event']==event and (spell is None or int(r['id'])==spell)]

    # Use a higher guard threshold in this scenario to exercise all three forms.
    state=trial([[*row[:-1],80] if row[0]=='guard' else row for row in warrior+mage])
    changes=hits(state,'stance')
    if {int(x['id']) for x in changes}!={71,2457,2458}:
        raise ValueError('Stance transition missing')
    cap={v['from']:v['retained'] for v in data['forms'].values()}
    form=data['actors'][1]['native']['form']
    ready=0
    for row in changes:
        changed=data['forms'][row['id']]
        if int(row['ms'])<ready or int(row['rage'])!=min(cap[form],int(row['value'])):
            raise ValueError(('Invalid switch',row))
        form=changed['self']['form']
        ready=int(row['ms'])+changed['cooldown']

    deny=trial([['stance',1,71],['chase',1],['swing',1],['snare',1,25212],
                ['interrupt',1,6554],['cast',0,27072]])
    if not all(hits(deny,'stance_denied',spell) for spell in (25212,6554)):
        raise ValueError('Invalid defensive stance permissions')
    close=trial([['stance',1,2457],['chase',1],['swing',1],['snare',1,25212],['swing',0]])
    if not hits(close,'aura',25212):
        raise ValueError('Hamstring missing')
    if 25275 in data['actors'][1]['actions']:
        ability=data['actors'][1]['native']['abilities']['25275']
        child=ability['charge']['trigger']
        blocked=trial([['stance',1,71],['cast',1,25275],['cast',0,27072]])
        if not hits(blocked,'stance_denied',25275) or hits(blocked,'charge'):
            raise ValueError('Defensive stance admitted Intercept')
        charge=trial([['cast',1,25275],['cast',0,27072]])
        if not hits(charge,'power',25275) or not hits(charge,'charge',25275) or not hits(charge,'trigger',child):
            raise ValueError('Intercept admission, rage or trigger missing')
        first=hits(charge,'charge',25275)[0]
        released=hits(charge,'release',25275)
        if int(hits(charge,'cast',25275)[0]['rage'])-int(first['rage'])!=ability['cost']:
            raise ValueError('Intercept rage cost mismatch')
        if len(released)>1 and any(int(b['ms'])-int(a['ms'])<max(ability['category'],ability['cooldown'])
                                   for a,b in zip(released,released[1:])):
            raise ValueError('Intercept cooldown overlap')
        if not hits(charge,'move') or not hits(charge,'too_close',25275):
            raise ValueError('Intercept did not close distance')
        print('Intercept stance, power, trigger, movement and minimum range checked.')
    slow=trial([['cast',0,27072],['chase',1],['swing',1]])
    if not hits(slow,'aura',27072) or hits(slow,'frozen_hit'):
        raise ValueError('Slow mismatch')
    grenades=trial([['throw',0,23737,15],['throw',0,32413,15],['cast',0,30455]])
    if not hits(grenades,'aura',30217) or not hits(grenades,'cooldown',39965) or hits(grenades,'cast',39965):
        raise ValueError('Grenade category mismatch')
    ice=trial([['throw',0,32413,15],['cast',0,30455]])
    if not hits(ice,'aura',39965) or not hits(ice,'frozen_hit',30455):
        raise ValueError('Frozen damage missing')
    if [int(x['value']) for x in hits(ice,'periodic_heal',29842)]!=[170]*5:
        raise ValueError('Second Wind differs from level 70 fixture')
    if data['actors'][0]['native'].get('shields') and not hits(close,'absorb'):
        raise ValueError('No shield consumption')
    print('Gurubashi movement, stance, control, item, shield and periodic checks passed.')


def check_critical(binary, snapshot, folder):
    """Probe the real fixture's direct-hit branches independently of candidate policies."""
    data=json.loads(Path(snapshot).read_bytes())
    actors=data['actors']
    mage,warrior=(a['native'] for a in actors)
    spells=mage['abilities']
    bolt=next(iter(spells['27072']['direct'].values()))
    lance=next(iter(spells['30455']['direct'].values()))
    if 'crit' not in bolt:
        print('Legacy fixture without critical hit data, critical checks unavailable.')
        return
    if (warrior.get('critProc',{}).get('spell')!=16491 or not spells['27072']['triggers_crit_proc']
            or lance['crit_frozen']<=lance['crit']):
        raise ValueError('Missing Blood Craze or Shatter')
    plan=folder/'branches.json'
    trace=folder/'branches-result.json'

    def replays(timeline,n):
        plan.write_text(json.dumps(dict(timeline=timeline)))
        for seed in range(n):
            subprocess.run([binary,snapshot,plan,'--replay',str(seed),trace],check=True,timeout=10)
            yield json.loads(trace.read_bytes())

    # The explicit server command path can replace a generic cast only after
    # admission. A rejected command must leave the original cast intact.
    replacement=next(replays([[0,0,27072],[100,0,30455],[1800,0,30455]],1))
    if ([c['verdict'] for c in replacement['casts']]!=['ok','on_gcd','ok'] or
            replacement['samples'][2]['units'][0]['cast']!=27072 or
            any(h['spell']==27072 for h in replacement['spell_damage'])):
        raise ValueError('Scripted replacement bypassed admission or left a cancelled cast')
    if 'spline_sync_remaining' in warrior and '25275' in warrior['abilities']:
        parent=warrior['abilities']['25275']
        child=str(parent['charge']['trigger'])
        stun=warrior['triggered'][child]
        seen=set()
        for replay in replays([[0,0,27072],[3000,0,27072],[3850,1,25275],[5000,0,30455]],64):
            if replay['casts'][2]['verdict']!='ok':
                continue
            rows=replay['samples']
            before,after=rows[76]['units'],rows[77]['units']
            if before[0]['cast']!=27072:
                raise ValueError('Expected a live cast before Intercept')
            hit=child in after[0].get('aura',{})
            if hit and (after[0]['cast'] or after[0]['aura'][child][1]!=stun['duration']):
                raise ValueError('Stun did not interrupt the active cast')
            if not hit and after[0]['cast']!=27072:
                raise ValueError('Resisted stun interrupted the active cast')
            if after[1]['cd']['25275'][1]!=parent['category']:
                raise ValueError('Intercept category duration differs from snapshot')
            target=after[0]['xy']
            path=[math.dist(s['units'][1]['spline_xy'],target) for s in rows[77:98]]
            if (not path[0]>path[1]>parent['charge']['offset'] or
                    abs(path[-1]-parent['charge']['offset'])>0.01 or
                    any(b>a for a,b in zip(path,path[1:]))):
                raise ValueError('Invalid approach on the unobstructed segment')
            seen.add(hit)
            if len(seen)==2:
                break
        if len(seen)!=2:
            raise ValueError('Missing Intercept hit or resist coverage')
        print('Cast replacement, Intercept control, resist and charge path passed.')

    counts=[0,0]
    roots=free_casts=0
    for result in replays([[0,0,27072],[9000,1,0]],96):
        hits=result['spell_damage']
        if not hits:
            continue
        hit,=hits
        critical=hit['critical']
        counts[int(critical)]+=1
        if hit['amount'] not in bolt['crit_values' if critical else 'values']:
            raise ValueError('Unexpected Frostbolt damage')
        ticks=[]
        rows=result['samples']
        for x,y in zip(rows,rows[1:]):
            delta=y['units'][1]['hp']-x['units'][1]['hp']
            delta-=y['units'][1]['regenerated_hp']-x['units'][1]['regenerated_hp']
            if delta>0:
                ticks.append((y['ms']-hit['ms'],delta))
        # A Frostbite proc off the same bolt also starts Second Wind. The sample
        # contains net health, so verify each aura and the sum of simultaneous ticks.
        contact=rows[hit['ms']//50]['units']
        auras=contact[1].get('aura',{})
        rooted='12494' in auras
        roots+=int(rooted)
        free_casts+=int('12536' in contact[0].get('aura',{}))
        if ('16491' in auras)!=critical or ('29842' in auras)!=rooted:
            raise ValueError(('Periodic proc source differs',auras))
        expected=[]
        for dt in range(2000,10001,2000):
            if hit['ms']+dt>rows[-1]['ms']:
                break
            amount=(85 if critical and dt<=6000 else 0)+(170 if rooted else 0)
            if amount:
                expected.append((dt,amount))
        if ticks!=expected:
            raise ValueError(('Blood Craze/Second Wind timing or amount differs',ticks,expected))
        if 'manaRegen' in mage:
            spend=next(x['ms'] for x in rows if x['units'][0]['power']<mage['mana'])
            mana=[(x['ms'],x['units'][0]['power']) for x in rows]
            recovered=[(t,b-a) for (_,a),(t,b) in zip(mana,mana[1:]) if b>a]
            if not recovered or recovered[0][0]<spend+5000 or any(v!=49 for _,v in recovered):
                raise ValueError(('Mana regeneration differs from fixture',recovered))
        if 'rageRegen' in warrior:
            if 'regen' in warrior:
                recovered=rows[-1]['units'][1]['regenerated_hp']
                if not recovered or recovered%warrior['regen']['peaceHp']:
                    raise ValueError('Out-of-combat health recovery differs from native ticks')
                # Second Wind can energize on the same tick as rage decay.
                loss=warrior['regen']['rageLoss']
                decay=[(b['decayed_rage']-a['decayed_rage'],b['combat'],b['power']-a['power'],y['ms']-hit['ms'])
                       for x,y in zip(rows,rows[1:]) for a,b in [(x['units'][1],y['units'][1])]
                       if b['decayed_rage']!=a['decayed_rage']]
                proc=data['spells'][str(warrior['controlProc']['spell'])]
                energize=proc['EffectBasePoints1']+proc['EffectBaseDice1']
                for amount,combat,net,dt in decay:
                    gain=energize if rooted and 0<dt<=10000 and dt%proc['EffectAmplitude1']==0 else 0
                    if combat or amount!=loss or net!=gain-loss:
                        raise ValueError(('Rage decay differs from native tick',amount,combat,net,dt))
                if not decay:
                    raise ValueError('Expected out-of-combat rage loss')
            gains=[x['ms'] for x,y in zip(rows[1:],rows)
                   if x['units'][1]['power']-y['units'][1]['power'] in (10,50)]
            if len(gains)<1 or gains[0]<hit['ms'] or any(b-a!=3000 for a,b in zip(gains,gains[1:])):
                raise ValueError(('Anger Management timing',gains))
    frozen=[0,0]
    for result in replays([[0,1,0],[1200,1,0],[2400,0,27088],[4000,0,30455]],32):
        for hit in result['spell_damage']:
            if hit['spell']!=30455:
                continue
            before=result['samples'][hit['ms']//50-1]['units'][1]
            if '27088' not in before.get('aura',{}):
                continue
            critical=hit['critical']
            frozen[int(critical)]+=1
            if hit['amount'] not in lance['crit_frozen_values' if critical else 'frozen']:
                raise ValueError('Frozen Ice Lance damage outside native table')
    if not all(counts+frozen):
        raise ValueError(('Missing critical branches',counts,frozen))
    if 'frostbite' in spells['27072'] and not roots:
        raise ValueError('No Frostbite in seed sweep')
    if 'clearcasting' in spells['27072'] and not free_casts:
        raise ValueError('No Clearcasting in seed sweep')
    print('Frostbite and Clearcasting procs',roots,free_casts)
    print('Frostbolt normal/critical',counts,'frozen Ice Lance normal/critical',frozen)


def check(binary, snapshot, scenario):
    with tempfile.TemporaryDirectory() as temp:
        first = Path(temp) / 'first.csv'
        other = Path(temp) / 'other.csv'
        batch = run(binary, snapshot, scenario, 10, 42, first)
        seen = set()
        for index, result in enumerate(batch):
            if run(binary, snapshot, scenario, 1, 42+index, other) != [result]:
                raise ValueError(('Reset changed the result', index))
            if not index and first.read_bytes() != other.read_bytes():
                raise ValueError('Seed 42 trace changed')
            with other.open(newline='') as stream:
                seen.update(row['event'] for row in csv.DictReader(stream))
        with first.open(newline='') as stream:
            events = list(csv.DictReader(stream))
        if any(int(row['ms']) % 50 for row in events):
            raise ValueError('Off-tick event')
        # Direct damage can break a root before natural expiry. Exercise both across seeds.
        missing = {'cast', 'damage', 'aura', 'expire', 'break', 'interrupt', 'heal', 'category', 'gcd', 'move'} - seen
        if missing:
            raise ValueError(('Unexercised mechanics', sorted(missing)))
        expiry = {}
        for row in events:
            if row['event'] in ('category', 'gcd'):
                key = row['guid'], row['event'], row['id']
                if int(row['ms']) < expiry.get(key, 0):
                    raise ValueError(('Cooldown overlap', row))
                expiry[key] = int(row['ms']) + int(row['value'])
        print('10 replay checks passed. Seed 42 trace and cooldown boundaries passed.')
        if 'forms' in json.loads(Path(snapshot).read_bytes()):
            check_gurubashi(binary, snapshot, scenario, Path(temp))
            check_critical(binary, snapshot, Path(temp))


if __name__ == '__main__':
    check(*sys.argv[1:])
