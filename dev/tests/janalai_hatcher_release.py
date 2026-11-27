#!/usr/bin/env python3
"""Compile native Jan'alai hatcher observations and the read-only scene observer.

Runs extracted production methods against explicit creature/map/threat fixtures.
This does not run the server, native egg spells, navigation or a real encounter.
Use WSL Ubuntu-20.04; --output-dir retains generated C++ and source hashes.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile


def block(text, signature):
    start = text.index(signature)
    masked = re.sub(r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'',
                    lambda match: ' ' * len(match[0]), text)
    brace = masked.index('{', start)
    depth, end = 1, brace + 1
    while depth:
        depth += (masked[end] == '{') - (masked[end] == '}')
        end += 1
    return text[start:end]


HARNESS = r'''
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <iostream>
#include <list>
#include <map>
#include <set>
#include <string>
#include <vector>
using uint8=uint8_t; using uint32=uint32_t; using uint64=uint64_t;
// CONSTANTS
struct ObjectGuid {
    uint64 value=0;
    ObjectGuid()=default; ObjectGuid(uint64 v):value(v){}
    explicit operator bool() const{return value!=0;}
    uint32 GetCounter() const{return value;}
    bool operator==(ObjectGuid o) const{return value==o.value;}
    bool operator!=(ObjectGuid o) const{return value!=o.value;}
    bool operator<(ObjectGuid o) const{return value<o.value;}
};
struct Map; struct Unit; struct Creature; struct Player; struct Group;
struct InstanceData {virtual ~InstanceData()=default;};
struct SpellEntry {uint32 Id=0;};
struct Spell {SpellEntry const* m_spellInfo;};
struct Unit {
    Map* map=nullptr; ObjectGuid guid; uint32 entry=0, hp=100;
    bool world=true, alive=true, combat=false;
    float x=0,y=0,z=0;
    uint32 GetEntry() const{return entry;} ObjectGuid GetObjectGuid() const{return guid;}
    uint32 GetGUIDLow() const{return guid.GetCounter();}
    uint32 GetMapId() const; uint32 GetInstanceId() const;
    Map* GetMap() const{return map;} bool IsInWorld() const{return world;}
    bool IsAlive() const{return alive;} bool IsInCombat() const{return combat;}
    bool IsInMap(Unit const* u) const{return map==u->map;}
    float GetPositionX() const{return x;} float GetPositionY() const{return y;}
    float GetPositionZ() const{return z;} uint32 GetHealth() const{return hp;}
};
struct ThreatManager {
    std::map<Unit*,float> values;
    float getThreat(Unit* u) const{auto i=values.find(u);return i==values.end()?0:i->second;}
};
struct CreatureAI {
    virtual ~CreatureAI()=default;
    virtual void Reset(){}
    virtual void JustSummoned(Creature*){}
    std::vector<uint32> events;
    void SendAIEvent(AIEventType e,Creature*,Creature*,uint32=0){events.push_back(e);}
    void SetCombatMovement(bool){} void AttackStart(Unit*){}
};
struct MotionMaster {uint32 path=0; void MoveWaypoint(uint32 p){path=p;}};
struct Creature:Unit {
    CreatureAI brain; MotionMaster motion; Unit* victim=nullptr;
    ThreatManager threats; uint32 dbguid=0; std::set<uint32> auras;
    Spell* generic=nullptr; Spell* channel=nullptr;
    CreatureAI* AI(){return &brain;} MotionMaster* GetMotionMaster(){return &motion;}
    void CastSpell(Creature*,uint32,uint32){}
    void SetInCombatWithZone(){combat=true;}
    Unit* SelectAttackingTarget(uint32,uint32,void*,uint32){return nullptr;}
    Unit* GetVictim() const{return victim;} ThreatManager& getThreatManager(){return threats;}
    uint32 GetDbGuid() const{return dbguid;} uint32 GetMaxHealth() const{return 100;}
    bool HasAura(uint32 id) const{return auras.count(id);}
    Spell* GetCurrentSpell(uint32 slot) const{return slot==CURRENT_GENERIC_SPELL?generic:channel;}
};
struct ObjectStore {
    std::map<ObjectGuid,Creature*> creatures; uint32 scans=0;
    template<class T> auto begin(){++scans;return creatures.begin();}
    template<class T> auto end(){return creatures.end();}
};
struct Map {
    uint32 id=568, instanceId=4; ObjectStore store; InstanceData* instance=nullptr;
    Creature* GetCreature(ObjectGuid guid) const {
        auto i=store.creatures.find(guid);return i==store.creatures.end()?nullptr:i->second;
    }
    ObjectStore& GetObjectsStore(){return store;}
};
uint32 Unit::GetMapId() const{return map->id;}
uint32 Unit::GetInstanceId() const{return map->instanceId;}
struct GroupReference {
    Player* player=nullptr; GroupReference* nextRef=nullptr;
    Player* getSource() const{return player;} GroupReference* next() const{return nextRef;}
};
struct Group {
    ObjectGuid leader; std::list<GroupReference> refs;
    ObjectGuid GetLeaderGuid() const{return leader;}
    bool IsLeader(ObjectGuid guid) const{return leader==guid;}
    GroupReference* GetFirstMember(){return refs.empty()?nullptr:&refs.front();}
    void add(Player* p){auto* previous=refs.empty()?nullptr:&refs.back();refs.emplace_back();if(previous)previous->nextRef=&refs.back();refs.back().player=p;}
};
struct Player:Unit {
    Group* group=nullptr; uint32 playerClass=0; bool tank=false;
    Group* GetGroup() const{return group;} uint32 getClass() const{return playerClass;}
    InstanceData* GetInstanceData() const{return map->instance;}
};
struct PlayerbotAI {static bool IsTank(Player* p){return p->tank;}};
void SetDoorStateExplicit(Map*,uint32,bool){}
struct instance_zulaman:InstanceData {
    Map* instance; uint32 m_auiEncounter[32]={};
    ObjectGuid m_janalaiHatchers[2]; bool m_janalaiHatchingFinished=false;
    bool m_janalaiHatcherReleased=false; uint8 m_janalaiHatchedEggs[2]={};
    uint32 m_janalaiHatcherWaves=0;
    explicit instance_zulaman(Map* m):instance(m){m->instance=this;}
    uint32 GetData(uint32 type) const{return m_auiEncounter[type];}
    void DoChestEvent(uint32){}
    // INSTANCE_METHODS
    ObjectGuid GetJanalaiHatcherToKeep() const;
    void SetData(uint32 type,uint32 data){switch(type){
    // RESET_CASE
    }}
};
// KEEP_METHOD
struct CombatAI:CreatureAI {void Reset() override{}};
enum {CAST_OK,CAST_FAIL,CAST_TRIGGERED};
void DoScriptText(int,Creature*){}
void DespawnGuids(std::vector<ObjectGuid>& guids){guids.clear();}
struct boss_janalaiAI:CombatAI {
    Creature* m_creature; instance_zulaman* m_instance;
    uint8 m_uiEggsHatchedLeft=0,m_uiEggsHatchedRight=0;
    ObjectGuid m_hatcherOneGuid,m_hatcherTwoGuid; std::vector<ObjectGuid> m_summons;
    bool summonDisabled=false, hatchAllDisabled=false;
    bool m_bHasHatchedEggs=false,m_bIsEnraged=false,m_bIsFlameWall=false;
    bool firstCastOk=true,secondCastOk=true;uint32 casts=0,resetTimer=0;
    boss_janalaiAI(Creature* c,instance_zulaman* i):m_creature(c),m_instance(i){}
    void DisableCombatAction(uint32){summonDisabled=true;}
    void SetActionReadyStatus(uint32,bool ready){hatchAllDisabled=!ready;}
    int DoCastSpellIfCan(Unit*,uint32 spell,uint32){++casts;return
        (spell==SPELL_SUMMON_HATCHER_1?firstCastOk:secondCastOk)?CAST_OK:CAST_FAIL;}
    void ResetCombatAction(uint32,uint32 delay){resetTimer=delay;}
    // BOSS_RESET
    void SummonHatchers(){uint32 action=JANALAI_ACTION_SUMMON_HATCHER;
    // SUMMON_ACTION
    }
    // JUST_SUMMONED
};
namespace ai::janalai {
    // TANKS
    // ASSIGN_TANKS
    // HATCHER_CONSTANTS
}
struct CreatureData {uint32 id,mapid;};
struct ObjectMgr {
    std::map<uint32,CreatureData> records;
    CreatureData const* GetCreatureData(uint32 guid) const {
        auto i=records.find(guid);return i==records.end()?nullptr:&i->second;
    }
} sObjectMgr;
namespace WorldTimer {uint32 getMSTime(){return 123456;}}
struct Logger {
    std::vector<std::string> lines;
    template<class... Args> void outError(char const* format,Args... args){
        char line[2048]; std::snprintf(line,sizeof(line),format,args...);lines.emplace_back(line);
    }
} sLog;
// OBSERVER
unsigned checks=0, failures=0;
void check(bool condition,std::string const& name) {
    ++checks;if(!condition){++failures;std::cerr<<"FAIL: "<<name<<'\n';}
}
struct Fixture {
    Map map; instance_zulaman instance{&map}; Creature boss;
    boss_janalaiAI ai{&boss,&instance}; std::list<Creature> actors;
    Fixture(){boss.map=&map;boss.guid=ObjectGuid(100);boss.entry=NPC_JANALAI;boss.dbguid=9;
        map.store.creatures[boss.guid]=&boss;instance.SetData(TYPE_JANALAI,IN_PROGRESS);
        sObjectMgr.records[9]={NPC_JANALAI,568};sLog.lines.clear();}
    Creature& add(uint32 entry,float y=0){
        actors.emplace_back();auto& c=actors.back();c.entry=entry;c.map=&map;
        c.guid=ObjectGuid(actors.size());c.y=y;map.store.creatures[c.guid]=&c;return c;
    }
    Creature& hatch(float y){auto& c=add(NPC_HATCHLING,y);ai.JustSummoned(&c);return c;}
    Creature& hatcher(bool first){auto& c=add(first?NPC_AMANI_HATCHER_1:NPC_AMANI_HATCHER_2);ai.JustSummoned(&c);return c;}
};
void nativeRelease() {
    Fixture f; auto& first=f.hatcher(true);auto& second=f.hatcher(false);
    check(f.instance.GetJanalaiHatcherToKeep()==first.guid,"first live native hatcher protected");
    for(unsigned i=0;i<19;++i)f.hatch(1000);
    check(f.instance.GetJanalaiHatchedEggs(false)==19 && f.instance.GetJanalaiHatchedEggs(true)==0,"real JustSummoned counts right side");
    check(f.instance.GetJanalaiHatcherToKeep()==first.guid,"nineteen eggs still protects hatcher");
    f.hatch(1000);
    check(f.instance.GetJanalaiHatchedEggs(false)==20 && !f.instance.GetJanalaiHatcherToKeep(),"twentieth egg releases current wave");
    check(!first.brain.events.empty() && first.brain.events.back()==AI_EVENT_CUSTOM_B,"native side-switch notification preserved");
    first.alive=false;second.alive=false;
    auto& next=f.hatcher(true);f.hatcher(false);
    check(next.motion.path==PATH_ID_LEFT,"next native wave switches from empty right side");
    check(f.instance.GetJanalaiHatcherToKeep()==next.guid,"new native wave can protect next side");
    for(unsigned i=0;i<19;++i)f.hatch(1200);
    check(f.instance.GetJanalaiHatchedEggs(true)==19 && f.instance.GetJanalaiHatcherToKeep()==next.guid,"other side nineteen remains protected");
    f.hatch(1200);
    check(f.instance.GetJanalaiHatchedEggs(true)==20 && !f.instance.GetJanalaiHatcherToKeep(),"both sides hatched finishes protection");
    check(f.ai.summonDisabled && f.ai.hatchAllDisabled,"native all-eggs actions disabled normally");
    f.hatcher(true);
    check(!f.instance.GetJanalaiHatcherToKeep(),"finished hatching cannot be reopened by another hatcher");
    f.instance.SetData(TYPE_JANALAI,FAIL);
    check(!f.instance.GetJanalaiHatcherToKeep() && f.instance.GetJanalaiHatchedEggs(true)==0 && f.instance.GetJanalaiHatchedEggs(false)==0,"evade clears protection and observation counters");
    f.instance.SetData(TYPE_JANALAI,IN_PROGRESS);f.hatcher(true);
    check(bool(f.instance.GetJanalaiHatcherToKeep()),"new encounter starts with clean protection");
    f.instance.SetData(TYPE_JANALAI,DONE);
    check(!f.instance.GetJanalaiHatcherToKeep(),"done encounter never retains protection");
    Fixture left;left.hatcher(true);for(unsigned i=0;i<20;++i)left.hatch(1200);
    check(left.instance.GetJanalaiHatchedEggs(true)==20 && !left.instance.GetJanalaiHatcherToKeep(),"left-first twentieth egg also releases");
}
void killedHatchlingsStillCount() {
    Fixture f;auto& first=f.hatcher(true);auto& second=f.hatcher(false);
    // The raid kills each earlier bird before the next one is generated.
    // Production JustSummoned must observe eggs consumed, not surviving actors.
    for(unsigned i=0;i<19;++i)f.hatch(1000).alive=false;
    check(f.instance.GetJanalaiHatchedEggs(false)==19 && f.instance.GetJanalaiHatcherToKeep()==first.guid,
        "nineteen generated but dead hatchlings still count and retain protection");
    auto& last=f.hatch(1000);unsigned live=0;
    for(auto const& actor:f.actors)if(actor.entry==NPC_HATCHLING && actor.alive)++live;
    check(live==1 && f.instance.GetJanalaiHatchedEggs(false)==20 && !f.instance.GetJanalaiHatcherToKeep(),
        "actual twentieth summon releases hatcher even with only one surviving hatchling");
    last.alive=false;
    check(f.instance.GetJanalaiHatchedEggs(false)==20 && !f.instance.GetJanalaiHatcherToKeep(),
        "killing the last hatchling does not restore eggs or hatcher protection");
    first.alive=second.alive=false;auto& next=f.hatcher(true);f.hatcher(false);
    check(next.motion.path==PATH_ID_LEFT && f.instance.GetJanalaiHatcherToKeep()==next.guid,
        "next native wave chooses unconsumed side despite no surviving hatchlings");
    for(unsigned i=0;i<20;++i)f.hatch(1200).alive=false;
    check(f.instance.GetJanalaiHatchedEggs(true)==20 && f.instance.GetJanalaiHatchedEggs(false)==20
        && !f.instance.GetJanalaiHatcherToKeep() && f.ai.summonDisabled && f.ai.hatchAllDisabled,
        "all forty consumed eggs finish native hatching even when all hatchlings die");
}
void nativeSummonWaves() {
    Fixture f;
    check(f.instance.GetJanalaiHatcherWaves()==0,"new encounter has no native hatcher summons");
    f.ai.SummonHatchers();
    check(f.instance.GetJanalaiHatcherWaves()==1 && f.ai.casts==2,"two successful hatcher casts count as one native wave");
    check(f.ai.resetTimer==90000,"native hatcher recurrence is preserved");
    f.ai.SummonHatchers();
    check(f.instance.GetJanalaiHatcherWaves()==2,"second native summon action advances the receiving boundary");
    auto& first=f.hatcher(true);auto& second=f.hatcher(false);
    f.ai.SummonHatchers();
    check(f.instance.GetJanalaiHatcherWaves()==2 && f.ai.casts==4,"both surviving hatchers do not fabricate a new wave");
    first.alive=false;f.ai.firstCastOk=false;
    f.ai.SummonHatchers();
    check(f.instance.GetJanalaiHatcherWaves()==2,"failed native summon does not advance wave");
    second.alive=false;f.ai.secondCastOk=true;f.ai.SummonHatchers();
    check(f.instance.GetJanalaiHatcherWaves()==3,"one successful native hatcher is sufficient for one wave");
    f.instance.SetData(TYPE_JANALAI,FAIL);
    check(f.instance.GetJanalaiHatcherWaves()==0,"wipe clears native summon count");
    f.ai.SummonHatchers();f.instance.SetData(TYPE_JANALAI,IN_PROGRESS);
    check(f.instance.GetJanalaiHatcherWaves()==0,"new aggro clears previous summon count");
    f.ai.SummonHatchers();f.ai.Reset();
    check(f.instance.GetJanalaiHatcherWaves()==0,"boss Reset clears native summon count");
    f.ai.SummonHatchers();f.instance.SetData(TYPE_JANALAI,DONE);
    check(f.instance.GetJanalaiHatcherWaves()==0,"completed encounter clears native summon count");
}
void readOnlyObserver() {
    Fixture f;Player main,paladin,dps;Group group;
    unsigned id=201;
    for(auto* p:{&main,&paladin,&dps}){p->map=&f.map;p->guid=ObjectGuid(id++);p->group=&group;group.add(p);}
    group.leader=main.guid;main.tank=true;paladin.tank=true;paladin.playerClass=CLASS_PALADIN;
    auto& h=f.hatcher(true);auto& bird=f.hatch(1000);bird.victim=&main;bird.x=15;bird.z=19;
    bird.threats.values[&main]=50;bird.threats.values[&paladin]=120;
    f.add(NPC_HATCHLING).alive=false;f.add(NPC_AMANI_HATCHER_2);
    f.add(NPC_FIRE_BOMB).auras.insert(42629);f.add(NPC_FIRE_BOMB);
    f.add(NPC_FIRE_BOMB).world=false;Map other;f.add(NPC_HATCHLING).map=&other;
    f.boss.x=10;f.boss.y=1110;f.boss.z=19;f.boss.auras.insert(SPELL_FIRE_BOMB_CHANNEL);
    auto const beforeThreats=bird.threats.values;auto const beforeKeep=f.instance.GetJanalaiHatcherToKeep();
    for(auto* p:{&main,&paladin,&dps})JanalaiSnapshot(p,&f.boss,true);
    check(f.map.store.scans==1 && sLog.lines.size()==2,"one leader-only scene scan and one live hatchling row");
    auto const& row=sLog.lines.front();auto const& scene=sLog.lines.back();
    check(row.find("victim=201")!=std::string::npos && row.find("mainThreat=50.000")!=std::string::npos
        && row.find("paladinThreat=120.000")!=std::string::npos,"core victim and both tank threat values recorded");
    check(row.find("x=15.000 y=1000.000 z=19.000")!=std::string::npos,"actual hatchling position recorded");
    check(scene.find("hatchedLeft=0 hatchedRight=1")!=std::string::npos && scene.find("keepHatcher="+std::to_string(h.GetGUIDLow()))!=std::string::npos,"native egg and keep observations recorded");
    check(scene.find("hatchlings=1 hatchersRight=1 hatchersLeft=1 bombs=2 markedBombs=1")!=std::string::npos,"same-instance live actors and actual markers counted");
    check(scene.find("x=10.000 y=1110.000 z=19.000")!=std::string::npos && scene.find("bombChannel=1")!=std::string::npos,"native boss location and phase aura recorded");
    check(bird.victim==&main && bird.threats.values==beforeThreats && f.instance.GetJanalaiHatcherToKeep()==beforeKeep
        && f.instance.GetJanalaiHatchedEggs(false)==1,"observer retains victim, threat, hatcher and counters");
    sLog.lines.clear();
    JanalaiSnapshot(&main,&f.boss,false);f.map.id=585;JanalaiSnapshot(&main,&f.boss,true);f.map.id=568;
    f.boss.dbguid=0;JanalaiSnapshot(&main,&f.boss,true);
    check(sLog.lines.empty() && f.map.store.scans==1,"untracked, wrong map and non-native bosses do not scan or log");
}
int main(){nativeRelease();killedHatchlingsStillCount();nativeSummonWaves();readOnlyObserver();std::cout<<"{\"checks\":"<<checks<<",\"failed\":"<<failures
    <<",\"scope\":\"native production hatching and observer with explicit world/threat stubs\"}\n";return failures?1:0;}
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path)
    parser.add_argument('--boss-source', type=Path)
    parser.add_argument('--cxx', default='g++')
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[2]
    za = repo / 'src/game/AI/ScriptDevAI/scripts/eastern_kingdoms/zulaman'
    pb = repo / 'src/modules/PlayerBots/playerbot'
    header = (za / 'zulaman.h').read_text(encoding='utf-8-sig')
    instance = (za / 'zulaman.cpp').read_text(encoding='utf-8-sig')
    boss = (args.boss_source or za / 'boss_janalai.cpp').read_text(encoding='utf-8-sig')
    probe = (pb / 'SimMechanicProbe.h').read_text(encoding='utf-8-sig')
    tactics = (pb / 'JanalaiTactics.h').read_text(encoding='utf-8-sig')
    enum_sources = [header] + [(repo / path).read_text(encoding='utf-8-sig') for path in (
        'src/game/Entities/Unit.h', 'src/game/Spells/SpellDefines.h', 'src/game/Globals/SharedDefines.h',
    )]
    constants = []
    for name in ('TYPE_JANALAI', 'TYPE_EVENT_RUN', 'NPC_JANALAI', 'NPC_HATCHLING',
                 'GO_ALTAR_TORCH_DRAGONHAWK_GOD', 'INDEX_JANALAI', 'CLASS_PALADIN',
                 'CURRENT_GENERIC_SPELL', 'CURRENT_CHANNELED_SPELL', 'ATTACKING_TARGET_RANDOM',
                 'SELECT_FLAG_PLAYER', 'TRIGGERED_OLD_TRIGGERED'):
        found = next((re.search(r'\b'+name+r'\s*=\s*(0x[0-9a-fA-F]+|\d+)\b', text)
                      for text in enum_sources if re.search(r'\b'+name+r'\s*=', text)), None)
        if not found:
            raise ValueError('Missing explicit production constant: '+name)
        constants.append('constexpr uint32 '+name+'='+found[1]+';')
    constants.extend((block(boss, 'enum\n')+';', block(boss, 'enum JanalaiActions')+';',
        block((repo / 'src/game/AI/BaseAI/AIDefines.h').read_text(), 'enum AIEventType')+';',
        block((repo / 'src/game/AI/ScriptDevAI/include/sc_instance.h').read_text(), 'enum EncounterState')+';'))
    set_data = block(instance, 'void instance_zulaman::SetData(')
    start = set_data.index('case TYPE_JANALAI:')
    pieces = {
        'CONSTANTS': '\n'.join(constants),
        'INSTANCE_METHODS': '\n'.join(block(header, sig) for sig in (
            'void SetJanalaiHatcher(', 'void ReleaseJanalaiHatcher(', 'void SetJanalaiHatchedEggs(',
            'uint8 GetJanalaiHatchedEggs(', 'uint32 GetJanalaiHatcherWaves(',
            'void AdvanceJanalaiHatcherWave(', 'void ResetJanalaiHatcherWaves(', 'void FinishJanalaiHatching(')),
        'KEEP_METHOD': block(instance, 'ObjectGuid instance_zulaman::GetJanalaiHatcherToKeep('),
        'RESET_CASE': set_data[start:set_data.index('case TYPE_HALAZZI:', start)],
        'JUST_SUMMONED': block(boss, 'void JustSummoned('),
        'BOSS_RESET': block(boss, 'void Reset() override'),
        'SUMMON_ACTION': block(boss, 'case JANALAI_ACTION_SUMMON_HATCHER:').split(':', 1)[1],
        'TANKS': block(tactics, 'struct Tanks\n')+';',
        'ASSIGN_TANKS': block(tactics, 'inline Tanks AssignTanks('),
        'HATCHER_CONSTANTS': '\n'.join(re.search(r'constexpr uint32 '+name+r'\s*=\s*[^;]+;', tactics)[0]
                                      for name in ('HatcherRight', 'HatcherLeft')),
        'OBSERVER': block(probe, 'inline void JanalaiSnapshot('),
    }
    if block(probe, 'inline void Snapshot(').count('JanalaiSnapshot(bot, boss, p.nativeSpawn);') != 1:
        raise AssertionError('Expected exactly one observer call using the tracked native probe')
    cpp = HARNESS
    for name, code in pieces.items():
        cpp = cpp.replace('// '+name+'\n', code+'\n', 1)
    with tempfile.TemporaryDirectory(prefix='janalai-release-') as temporary:
        out = args.output_dir or Path(temporary)
        out.mkdir(parents=True, exist_ok=True)
        source, binary = out / 'janalai_hatcher_release.cpp', out / 'janalai_hatcher_release'
        source.write_text(cpp, encoding='utf-8')
        (out / 'extracted_sha256.json').write_text(json.dumps({
            name: hashlib.sha256(code.encode()).hexdigest() for name, code in pieces.items()
        }, indent=2)+'\n', encoding='utf-8')
        result = subprocess.run([args.cxx, '-std=c++17', '-Wall', '-Wextra', '-Werror', '-g', '-O1',
            '-fsanitize=address,undefined', '-fno-pie', '-no-pie', str(source), '-o', str(binary)],
            text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
        if result.returncode:
            print(result.stdout, end='')
            return result.returncode
        result = subprocess.run([str(binary)], text=True, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=20)
        print(result.stdout, end='')
        return result.returncode


if __name__ == '__main__':
    raise SystemExit(main())
