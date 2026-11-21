#!/usr/bin/env python3
"""Compile actual BossBurstControl and extracted FillExpectedDamage with explicit fake units.
This validates decision wiring, not a running server/DBC/encounter.
"""
from pathlib import Path
import re
import subprocess
import tempfile
root = Path(__file__).resolve().parents[2]
module = root / 'src/modules/PlayerBots'
control = (module / 'playerbot/BossBurstControl.h').read_text(encoding='utf-8')
control = '\n'.join(x for x in control.splitlines() if not x.startswith('#include') and x != '#pragma once')
admission = (module / 'playerbot/SpellTargetAdmission.h').read_text(encoding='utf-8')
admission = '\n'.join(x for x in admission.splitlines() if not x.startswith('#include') and x != '#pragma once')
fsm = (module / 'playerbot/strategy/DpsFsm.cpp').read_text(encoding='utf-8')
start = fsm.index('    float FillExpectedDamage(')
end = fsm.index('    // Sort viable candidates', start)
estimator = fsm[start:end]
start_gate = fsm.index('    bool FsmAreaCanAffect(')
end_gate = fsm.index('    bool MageAreaSafe(', start_gate)
fsm_gate = fsm[start_gate:end_gate]
constants = sorted(set(re.findall(r'\b(?:SPELL_AURA_\w+|CR_\w+)\b', control + estimator + fsm_gate)))
mock = r'''
#include <algorithm>
#include <cassert>
#include <cctype>
#include <cstdint>
#include <iostream>
#include <map>
#include <list>
#include <cmath>
#include <string>
#include <vector>
#include "playerbot/BossBurstPolicy.h"
#include "playerbot/FillDamagePolicy.h"
using uint32=uint32_t; using int32=int32_t;
using SpellSchoolMask=int; using SpellEffectIndex=int; using CurrentSpellTypes=int; using DamageEffectType=int;
constexpr int CURRENT_GENERIC_SPELL=0, CURRENT_CHANNELED_SPELL=1, SPELL_STATE_FINISHED=2,
    TYPEID_PLAYER=1, TYPEID_UNIT=2, MAX_EFFECT_INDEX=3, EFFECT_MASK_ALL=7,
    SPELL_EFFECT_SCHOOL_DAMAGE=1, SPELL_DAMAGE_CLASS_MAGIC=1, DOT=2, SPELL_DIRECT_DAMAGE=1,
    SPELLMOD_CRITICAL_CHANCE=1, SPELLMOD_CRIT_DAMAGE_BONUS=2, SPELL_ATTR_EX2_CANT_CRIT=1;
enum { SPELL_EFFECT_WEAPON_DAMAGE=2, SPELL_EFFECT_WEAPON_DAMAGE_NOSCHOOL,
    SPELL_EFFECT_NORMALIZED_WEAPON_DMG, SPELL_EFFECT_WEAPON_PERCENT_DAMAGE };
struct SpellEntry {
    uint32 Id=0; const char* SpellName[1]={"frostbolt"};
    int Effect[3]={}, EffectApplyAuraName[3]={}, EffectTriggerSpell[3]={}, EffectAmplitude[3]={}, EffectMiscValue[3]={};
    int EffectRadiusIndex[3]={1,1,1};
    int EffectDieSides[3]={1,1,1}, EffectBaseDice[3]={1,1,1}, base=100, school=1, duration=5000;
    bool noCrit=false, persistent=false; int32 CalculateSimpleValue(int) const {return base;}
    bool HasAttribute(int) const {return noCrit;}
};
struct Spell {SpellEntry* m_spellInfo; int state=0; int getState() const{return state;}};
struct Aura {bool isAffectedOnSpell(SpellEntry const*) const{return true;} void OnCritChanceCalculate(void*, float&, SpellEntry const*) {}};
struct Map;
struct PlayerbotAI;
struct Unit {
    int type=TYPEID_UNIT; bool alive=true, world=true, combat=true, aura=false, frozen=false, immune=false, damageImmune=false;
    int mapid=532, entry=15691; Spell* casts[2]={}; float damageMod=1, crit=0, resist=0;
    virtual ~Unit()=default;
    int GetTypeId() const{return type;} bool IsAlive() const{return alive;} bool IsInWorld() const{return world;}
    bool IsInCombat() const{return combat;} int GetEntry() const{return entry;}
    float GetHealthPercent() const{return 100;}
    bool HasAura(int id) const {return id==30254 && aura;}
    Spell* GetCurrentSpell(int slot) const{return casts[slot];}
    bool isFrozen() const{return frozen;}
    float x=0,y=0,z=0; float GetPositionX(){return x;} float GetPositionY(){return y;} float GetPositionZ(){return z;}
    float GetDistance(float a,float b,float c,int) {return (x-a)*(x-a)+(y-b)*(y-b)+(z-c)*(z-c);}
    float GetCombatReach(){return 1;} bool IsInMap(Unit*){return true;}
    bool CanAttack(Unit* other){return other->type!=TYPEID_PLAYER;}
    bool controlled=false, lineOfSight=true, threatHold=false;
    bool IsWithinLOS(float,float,float,bool) const {return lineOfSight;}
    bool IsWithinLOSInMap(Unit* unit,bool) const {return unit->lineOfSight;}
    bool HasBreakableByDamageCrowdControlAura() const {return controlled;}
    float GetCollisionHeight() const {return 1;}
    bool IsFriend(Unit* u){return u->type==TYPEID_PLAYER;}
    bool IsImmuneToSpell(SpellEntry const* s, bool, int, Unit*) {return immune && s->school==1;}
    bool IsImmuneToDamage(int school) {return damageImmune && school==1;}
    float GetCritTakenChance(int,int) const{return 0;}
    uint32 SpellDamageBonusTaken(Unit*,int,SpellEntry const*,int,uint32 damage,int,int stack,bool finalUse) {
        assert(stack==1 && !finalUse); return uint32(damage*damageMod);
    }
    float CalculateEffectiveMagicResistancePercent(Unit*,int,bool) const{return resist;}
    uint32 GetCreatureTypeMask() const{return 0;}
};
struct Player : Unit {
    bool healer=false, bot=true, party=true; Map* map=nullptr; float spellPower=0;
    Player(){type=TYPEID_PLAYER;}
    int GetMapId() const{return mapid;} Map* GetMap(){return map;}
    PlayerbotAI* GetPlayerbotAI();
    uint32 GetGUIDLow() const{return 1;}
    bool IsFriend(Unit* u){return u->type==TYPEID_PLAYER;}
    int CalculateSpellEffectValue(Unit*,SpellEntry const* s,int,void*,bool maximum,bool finalUse){assert(maximum && !finalUse);return s->base;}
    uint32 SpellDamageBonusDone(Unit*,int,SpellEntry const*,int,uint32 damage,int,int stack,bool finalUse) {
        assert(stack==1 && !finalUse);return uint32(damage*damageMod+spellPower);
    }
    float GetCritChance(int) const{return crit;}
    template<class T> void ApplySpellMod(uint32,int,T&,bool finalUse){assert(!finalUse);}
    int GetTotalAuraModifierByMiscMask(int,int) const{return 0;}
    std::vector<Aura*> GetScriptedLocationAuras(int) {return {};}
};
using Creature=Unit;
struct Store {std::vector<std::pair<int, Creature*>> c;template<class T> auto begin(){return c.begin();}template<class T> auto end(){return c.end();}};
struct Map {Store store;Store& GetObjectsStore(){return store;}};
struct PlayerbotAI {static bool IsHeal(Player* p){return p->healer;}};
PlayerbotAI* Player::GetPlayerbotAI(){static PlayerbotAI ai;return bot?&ai:nullptr;}
struct AttackAction {static bool WaitingForTankThreat(PlayerbotAI*,Player*,Unit* u){return u->threatHold;}};
namespace ai {
struct PossibleAttackTargetsValue {static bool AllowsTarget(Unit*, Player*){return true;}};
namespace partypos {bool EngagedByParty(Player* p,Creature* unit){return p->party && unit->combat;}}
namespace dpsfsm {
bool SkipEngine(uint32){return false;}
bool CanStartDamageArea(Player*,SpellEntry const*,Unit*);
}}
namespace dpsfsm=ai::dpsfsm;
namespace partypos=ai::partypos;
struct Item {};
struct Templates {std::map<int,SpellEntry*> entries;template<class T> T const* LookupEntry(int id){return entries[id];}} sSpellTemplate;
struct Facade {SpellEntry const* LookupSpellInfo(int id){return sSpellTemplate.entries[id];}} sServerFacade;
struct SpellMgr {uint32 GetFirstSpellInChain(uint32 id){return id;}} sSpellMgr;
struct Snapshot {Player* bot; Unit* target;};
int GetSpellSchoolMask(SpellEntry const* s){return s->school;}
int GetSpellDuration(SpellEntry const* s){return s->duration;}
bool IsBinarySpell(SpellEntry const&){return false;}
bool IsPositiveSpell(SpellEntry const* spell, Unit*, Unit*) {return ai::bossburst::OffensiveCooldown([&](){std::string n=spell->SpellName[0];for(char& c:n)c=char(std::tolower(c));return n;}());}
using SpellCastResult=int;
constexpr int DIST_CALC_NONE=0,SPELL_FAILED_IMMUNE=1,SPELL_CAST_OK=0,SPELLMOD_RADIUS=3;
int nativeCasts=0;
namespace ai {namespace bottrace {int Cast(Player*,char const*,Unit*,uint32,uint32){++nativeCasts;return SPELL_CAST_OK;}}}
namespace bottrace=ai::bottrace;
struct RadiusStore{int LookupEntry(int){return 10;}} sSpellRadiusStore;
float GetSpellRadius(int radius){return float(radius);}
bool IsAreaOfEffectSpell(SpellEntry const* s){return s->duration==12345;}
bool IsPositiveSpell(uint32){return false;}
bool HasPersistentAuraEffect(SpellEntry const* s){return s->persistent;}
bool IsSpellHaveEffect(SpellEntry const* s,int effect){
    return std::find(std::begin(s->Effect),std::end(s->Effect),effect)!=std::end(s->Effect);
}
struct SpellTargetMgr {static float GetJumpRadius(uint32){return 10;}};
namespace MaNGOS {
struct AnyUnitInObjectRangeCheck{AnyUnitInObjectRangeCheck(Player*,float){}};
template<class T> struct UnitListSearcher{std::list<Unit*>& units;UnitListSearcher(std::list<Unit*>& u,T&):units(u){}};
}
namespace Cell {template<class T> void VisitAllObjects(Player* bot,T& search,float){for(auto const& row:bot->map->store.c)search.units.push_back(row.second);}}
'''
# Core enum names are checked by full server compilation. Synthetic values here
# keep the fixture independent of unrelated game headers.
mock += '\nenum { SCRIPT_LOCATION_CRIT_CHANCE = 1000, ' + ', '.join(f'{x}={i+10}' for i,x in enumerate(constants)) + ' };\n'
area_entry_stub = '''
namespace ai::dpsfsm {
bool CanStartDamageArea(Player* bot, SpellEntry const* spell, Unit*){
    return FsmAreaCanAffect(bot,spell,bot->GetPositionX(),bot->GetPositionY(),bot->GetPositionZ());
}
}
'''
driver = r'''
int main(){
    unsigned checks=0;
    auto check=[&](bool v){assert(v);++checks;};
    Map room; Player bot;bot.map=&room; Unit boss, flare; flare.entry=19781;
    room.store.c={{1,&boss},{2,&flare}};
    using namespace ai::bossburst;
    SpellEntry power;power.SpellName[0]="Arcane Power";
    SpellEntry frost;frost.school=2;frost.Effect[0]=SPELL_EFFECT_SCHOOL_DAMAGE; frost.base=1800;
    SpellEntry ab=frost;ab.school=1;
    check(ForEncounter(&bot)==Decision::Hold);
    check(!AllowCast(&bot,&power,nullptr,&flare));
    check(AllowCast(&bot,&frost,nullptr,&boss));
    SpellEntry evo;evo.Id=30254;Spell channel{&evo};boss.casts[CURRENT_CHANNELED_SPELL]=&channel;
    check(ForEncounter(&bot)==Decision::Release);check(AllowCast(&bot,&power,nullptr,&flare));
    channel.state=SPELL_STATE_FINISHED;check(ForEncounter(&bot)==Decision::Hold);
    boss.aura=true;check(ForEncounter(&bot)==Decision::Release);boss.aura=false;
    boss.casts[CURRENT_CHANNELED_SPELL]=nullptr;
    boss.casts[CURRENT_GENERIC_SPELL]=&channel;channel.state=0;check(ForEncounter(&bot)==Decision::Release);
    boss.casts[CURRENT_GENERIC_SPELL]=nullptr;
    boss.alive=false;check(ForEncounter(&bot)==Decision::Inherit);boss.alive=true;
    boss.combat=false;check(ForEncounter(&bot)==Decision::Inherit);boss.combat=true;
    bot.party=false;check(ForEncounter(&bot)==Decision::Inherit);bot.party=true;
    bot.mapid=555;check(ForEncounter(&bot)==Decision::Inherit);bot.mapid=532;
    bot.healer=true;check(AllowCast(&bot,&power,nullptr,&bot));bot.healer=false;
    bot.bot=false;check(AllowCast(&bot,&power,nullptr,&boss));bot.bot=true;
    SpellEntry mana;mana.SpellName[0]="Super Mana Potion";Item item;
    check(AllowCast(&bot,&mana,&item,&bot));
    SpellEntry haste;haste.SpellName[0]="Haste Potion";haste.EffectApplyAuraName[0]=SPELL_AURA_MOD_MELEE_HASTE;
    check(!AllowCast(&bot,&haste,&item,&bot));
    SpellEntry trinket;trinket.SpellName[0]="Spell Damage Trinket";trinket.EffectApplyAuraName[0]=SPELL_AURA_MOD_DAMAGE_DONE;
    check(!AllowCast(&bot,&trinket,&item,&bot));
    SpellEntry defense;defense.EffectApplyAuraName[0]=SPELL_AURA_MOD_RATING;defense.EffectMiscValue[0]=1;
    check(AllowCast(&bot,&defense,&item,&bot));
    boss.immune=true;check(!AllowCast(&bot,&ab,nullptr,&boss));check(AllowCast(&bot,&frost,nullptr,&boss));boss.immune=false;
    boss.damageImmune=true;check(!AllowCast(&bot,&ab,nullptr,&boss));check(AllowCast(&bot,&frost,nullptr,&boss));boss.damageImmune=false;
    Snapshot s{&bot,&boss};
    check(FillExpectedDamage(s,&frost)==1800);
    boss.immune=true;check(FillExpectedDamage(s,&ab)==0);check(FillExpectedDamage(s,&frost)==1800);boss.immune=false;
    boss.damageImmune=true;check(FillExpectedDamage(s,&ab)==0);boss.damageImmune=false;
    bot.crit=20;check(FillExpectedDamage(s,&frost)>1800);bot.crit=0;
    boss.resist=25;check(FillExpectedDamage(s,&frost)==1350);boss.resist=0;
    SpellEntry missile;missile.EffectApplyAuraName[0]=SPELL_AURA_PERIODIC_TRIGGER_SPELL;missile.EffectAmplitude[0]=1000;missile.EffectTriggerSpell[0]=200;
    SpellEntry tick=frost;tick.base=500;sSpellTemplate.entries[200]=&tick;
    check(FillExpectedDamage(s,&missile)==2500);
    for(int powerValue=0;powerValue<=2000;powerValue+=10){bot.spellPower=powerValue;check(FillExpectedDamage(s,&frost)==1800+powerValue);}
    sSpellTemplate.entries[400]=&ab;
    boss.damageImmune=true;
    check(FsmCast(&bot,"fixture",&boss,400,0)==SPELL_FAILED_IMMUNE);check(nativeCasts==0);
    boss.damageImmune=false;
    check(FsmCast(&bot,"fixture",&boss,400,0)==SPELL_CAST_OK);check(nativeCasts==1);
    ab.duration=12345;boss.damageImmune=true;flare.damageImmune=true;
    check(!FsmAreaCanAffect(&bot,&ab,0,0,0));
    flare.damageImmune=false;check(!FsmAreaCanAffect(&bot,&ab,0,0,0));
    check(FsmAreaCanAffect(&bot,&ab,0,0,0,false));
    flare.x=100;check(!FsmAreaCanAffect(&bot,&ab,0,0,0));
    flare.x=0;boss.damageImmune=false;
    check(FsmAreaCanAffect(&bot,&ab,0,0,0));
    flare.threatHold=true;check(!FsmAreaCanAffect(&bot,&ab,0,0,0));flare.threatHold=false;
    flare.controlled=true;check(!FsmAreaCanAffect(&bot,&ab,0,0,0));flare.controlled=false;
    flare.lineOfSight=false;check(!FsmAreaCanAffect(&bot,&ab,0,0,0));flare.lineOfSight=true;
    flare.combat=false;check(!FsmAreaCanAffect(&bot,&ab,0,0,0));flare.combat=true;
    check(FsmCast(&bot,"fixture",&bot,400,0)==SPELL_CAST_OK);
    std::cout << "BossBurstControl/FillExpectedDamage: "<<checks<<" production-source fixture checks passed\n";
}
'''
with tempfile.TemporaryDirectory(prefix='bot-output-') as temp:
    source=Path(temp)/'fixture.cpp'
    source.write_text(mock+admission+control+'\n'+fsm_gate+area_entry_stub+estimator+driver,encoding='utf-8')
    exe=Path(temp)/'fixture'
    subprocess.run(['g++','-std=c++17','-Wall','-Wextra','-Werror','-O1','-fsanitize=undefined',f'-I{module}',str(source),'-o',str(exe)],check=True)
    subprocess.run([str(exe)],check=True,timeout=20)
