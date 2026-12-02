#!/usr/bin/env python3
"""Execute native SpellStart/Prepare with an explicit cast-resolution boundary.

This verifies synchronous result propagation, not native target selection or hits.
Run in local WSL; --source accepts the pre-fix Spell.cpp as a negative control.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile


def block(source, marker):
    start = source.index(marker)
    opening = source.index('{', start)
    end, depth = opening + 1, 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[start:end]


def main():
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=root / 'src/game/Spells/Spell.cpp')
    parser.add_argument('--output-dir', type=Path)
    args = parser.parse_args()
    source = args.source.read_text(encoding='utf-8-sig')
    start = block(source, 'SpellCastResult Spell::SpellStart(')
    signature = 'SpellCastResult Spell::Prepare()' if 'SpellCastResult Spell::Prepare()' in source else 'void Spell::Prepare()'
    prepare = block(source, signature)
    enums = block((root / 'src/game/Spells/SpellDefines.h').read_text(encoding='utf-8-sig'), 'enum SpellCastResult') + ';'
    fixture = r'''
#include <cstdint>
#include <iostream>
#include <memory>
#include <vector>
using uint32=uint32_t;using int32=int32_t;
// NATIVE_ENUM
constexpr int SPELL_STATE_TARGETING=0,SPELL_STATE_CASTING=1,SPELL_STATE_FINISHED=2;
constexpr int SPELL_ATTR_EX2_NOT_AN_ACTION=1,AURA_INTERRUPT_FLAG_ITEM_USE=2,AURA_INTERRUPT_FLAG_ACTION=3;
#define MANGOS_CALLER_ADDR() 0
struct Spell;
struct SpellEntry {uint32 Id=1,castMs=0;bool channel=false,nextSwing=false;
    bool HasAttribute(int)const{return false;}};
struct Aura {SpellEntry entry;SpellEntry const* GetSpellProto(){return &entry;}};
struct Unit;
struct SpellCastTargets {Unit* target=nullptr;Unit* getUnitTarget()const{return target;}};
struct SpellEvent {explicit SpellEvent(Spell*){}};
struct Events {std::vector<std::unique_ptr<SpellEvent>> pending;
    int CalculateTime(int delay){return delay;}
    void AddEvent(SpellEvent* event,int){pending.emplace_back(event);}};
struct Map {template<class... T>void ReportDeadAction(T...) {}};
struct Unit {
    Events m_events;Map map;bool alreadyCasting=false;unsigned starts=0,gcds=0;
    bool IsUnit(){return true;}bool IsGameObject(){return false;}bool IsCreature(){return false;}
    Map* GetMap(){return &map;}char const* GetNonActingStateReason(){return nullptr;}
    bool IsNonMeleeSpellCasted(bool,bool,bool){return alreadyCasting;}
    Unit* GetSpellModOwner(){return this;}
    void RemoveAurasOnCast(int,SpellEntry const*){}
    Unit* AI(){return nullptr;}void OnSpellCastStateChange(Spell*,bool,Unit*){}
    void SetCurrentCastedSpell(Spell*){}void AddGCD(SpellEntry const&){++gcds;}
    float GetPositionX(){return 0;}float GetPositionY(){return 0;}
    float GetPositionZ(){return 0;}float GetOrientation(){return 0;}
};
struct SpellModRAII {SpellModRAII(Spell*,Unit*,bool,bool){}};
uint32 GetSpellCastTime(SpellEntry const* info,Unit*,Spell*,bool){return info->castMs;}
bool IsChanneledSpell(SpellEntry const* info){return info->channel;}
bool IsNextMeleeSwingSpell(SpellEntry const* info){return info->nextSwing;}
struct Spell {
    Unit* m_trueCaster=nullptr;Unit* m_caster;SpellEntry const* m_spellInfo;
    SpellEntry const* m_triggeredByAuraSpell=nullptr;SpellEntry const* m_triggeredBySpellInfo=nullptr;SpellCastTargets m_targets;
    SpellEvent* m_spellEvent=nullptr;
    int m_spellState=SPELL_STATE_TARGETING;
    bool m_ignoreConcurrentCasts=false,m_ignoreCastTime=false,m_IsTriggeredSpell=false,
        m_notifyAI=false,m_clientCast=false,m_itemCastSpell=false,m_triggerAutorepeat=false,autoRepeat=false;
    uint32 m_cast_count=0,m_casttime=0,m_timer=0;
    float m_castPositionX=0,m_castPositionY=0,m_castPositionZ=0,m_castOrientation=0;
    SpellCastResult preResult=SPELL_CAST_OK,emissionResult=SPELL_CAST_OK;
    unsigned resolutions=0,emitted=0,prepared=0;
    Spell(Unit* caster,SpellEntry const* info):m_caster(caster),m_spellInfo(info){}
    bool IsTriggeredByAura(){return m_triggeredByAuraSpell!=nullptr;}
    SpellEntry const* GetTriggeredByAuraSpellInfo(){return m_triggeredByAuraSpell;}
    SpellCastResult PreCastCheck(){return preResult;}
    void SendCastResult(SpellCastResult){}void finish(bool){m_spellState=SPELL_STATE_FINISHED;}
    void prepareDataForTriggerSystem(){++prepared;}
    void OnSuccessfulStart(){}void ReSetTimer(){m_timer=m_casttime;}
    bool IsAutoRepeat(){return autoRepeat;}
    void SendSpellStart(){++m_caster->starts;}
    // Controlled seam: the native cast() final target gate is tested separately.
    SpellCastResult cast(bool=false){++resolutions;if(emissionResult==SPELL_CAST_OK)++emitted;
        m_spellState=SPELL_STATE_FINISHED;return emissionResult;}
    SpellCastResult SpellStart(SpellCastTargets const*,Aura* =nullptr);
    // PREPARE_DECL
};
// NATIVE_START
// NATIVE_PREPARE
int main(){
    unsigned checks=0,failures=0;
    auto expect=[&](bool ok,char const* label){++checks;if(!ok){if(failures<4)std::cerr<<label<<'\n';++failures;}};
    Unit caster;SpellEntry instant;SpellCastTargets targets;
    unsigned admittedFailures=0;
    for(unsigned attempt=0;attempt<79;++attempt){
        Spell failed(&caster,&instant);failed.emissionResult=SPELL_FAILED_NOT_READY;
        auto result=failed.SpellStart(&targets);
        admittedFailures+=result==SPELL_CAST_OK;
        expect(result==SPELL_FAILED_NOT_READY,"instant final rejection must reach SpellStart caller");
        expect(failed.emitted==0&&failed.resolutions==1,"rejected cast emits no spell");
    }
    expect(admittedFailures==0,"79 rejected requests must not be 79 successful actions");
    for(bool triggered:{false,true}){
        Spell valid(&caster,&instant);valid.m_IsTriggeredSpell=triggered;
        expect(valid.SpellStart(&targets)==SPELL_CAST_OK&&valid.emitted==1,"valid instant remains successful");
        Spell failed(&caster,&instant);failed.m_IsTriggeredSpell=triggered;failed.emissionResult=SPELL_FAILED_OUT_OF_RANGE;
        expect(failed.SpellStart(&targets)==SPELL_FAILED_OUT_OF_RANGE&&failed.emitted==0,"normal/triggered immediate failure propagates");
        SpellEntry slow;slow.castMs=1500;
        Spell casting(&caster,&slow);casting.m_IsTriggeredSpell=triggered;
        expect(casting.SpellStart(&targets)==SPELL_CAST_OK&&casting.resolutions==0
            &&casting.m_spellState==SPELL_STATE_CASTING,"cast-time spell remains accepted before later resolution");
    }
    SpellEntry channel;channel.channel=true;
    Spell channeled(&caster,&channel);
    expect(channeled.SpellStart(&targets)==SPELL_CAST_OK&&channeled.emitted==1,"instant channel still begins natively");
    SpellEntry swing;swing.nextSwing=true;
    Spell queued(&caster,&swing);
    expect(queued.SpellStart(&targets)==SPELL_CAST_OK&&queued.resolutions==0,"next-swing spell remains queued");
    Spell repeat(&caster,&instant);repeat.autoRepeat=true;
    expect(repeat.SpellStart(&targets)==SPELL_CAST_OK&&repeat.resolutions==0,"autorepeat dummy remains queued");
    Spell strict(&caster,&instant);strict.preResult=SPELL_FAILED_NOT_READY;
    expect(strict.SpellStart(&targets)==SPELL_FAILED_NOT_READY&&strict.prepared==0,"strict failure never prepares a cast");
    caster.alreadyCasting=true;Spell concurrent(&caster,&instant);concurrent.m_cast_count=1;
    expect(concurrent.SpellStart(&targets)==SPELL_FAILED_SPELL_IN_PROGRESS&&concurrent.prepared==0,"native concurrency guard unchanged");
    std::cout<<"checks="<<checks<<" failures="<<failures<<" false_successes="<<admittedFailures
        <<" scope=native SpellStart/Prepare; cast resolution is an explicit seam\n";
    return failures?1:0;
}
'''
    for marker, body in {
        '// NATIVE_ENUM': enums,
        '// PREPARE_DECL': signature.replace('Spell::', '') + ';',
        '// NATIVE_START': start,
        '// NATIVE_PREPARE': prepare,
    }.items():
        assert fixture.count(marker) == 1
        fixture = fixture.replace(marker, body)
    output = args.output_dir or Path(tempfile.mkdtemp(prefix='spell-start-result-'))
    output.mkdir(parents=True, exist_ok=True)
    cpp, binary = output / 'fixture.cpp', output / 'fixture'
    cpp.write_text(fixture, encoding='utf-8')
    (output / 'manifest.json').write_text(json.dumps({
        'source': str(args.source), 'sha256': hashlib.sha256(source.encode()).hexdigest(),
        'native_functions': ['Spell::SpellStart', 'Spell::Prepare'],
        'limits': 'World/events/DBC and cast resolution use explicit doubles; no gameplay proof.',
    }, indent=2), encoding='utf-8')
    built = subprocess.run(['g++', '-std=c++17', '-Wall', '-Wextra', '-Werror', '-O1',
                            '-fsanitize=address,undefined', '-fno-pie', '-no-pie',
                            str(cpp), '-o', str(binary)], capture_output=True, text=True, timeout=60)
    (output / 'compile.log').write_text(built.stdout + built.stderr, encoding='utf-8')
    if built.returncode:
        print(built.stdout + built.stderr, end='')
        return built.returncode
    result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=20)
    (output / 'results.txt').write_text(result.stdout + result.stderr, encoding='utf-8')
    print(result.stdout + result.stderr, end='')
    return result.returncode


if __name__ == '__main__':
    raise SystemExit(main())
