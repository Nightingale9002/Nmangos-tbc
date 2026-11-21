#!/usr/bin/env python3
"""Exercise Aran policy through extracted production C++ function bodies.

Run with Python 3 and g++ on local WSL. API stubs provide actors, spell records,
geometry, target admission, and observable movement/attack effects. The policy,
door destination, casting permission, add selection/cache, existing movement
admission, and aura lock decision bodies are read from the current source.
This is an offline behavioral check, not server, pathfinder, or encounter QA.
"""
from pathlib import Path
import hashlib
import os
import re
import subprocess
import tempfile


REPO = Path(__file__).resolve().parents[2]
MODULE = REPO / 'src/modules/PlayerBots'


def extract(text, signature, semicolon=False):
    """Keep production text verbatim; ignore comment/string braces when slicing."""
    start = text.index(signature)
    masked = re.sub(r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'',
                    lambda m: ' ' * len(m[0]), text)
    brace = masked.index('{', start)
    depth = 1
    end = brace + 1
    while depth:
        depth += (masked[end] == '{') - (masked[end] == '}')
        end += 1
    if semicolon:
        end = masked.index(';', end) + 1
    return text[start:end]


inputs = {
    'policy': MODULE / 'playerbot/EncounterSpreadPolicy.h',
    'position': MODULE / 'playerbot/EncounterPositioning.h',
    'focus': MODULE / 'playerbot/strategy/DpsFsm.cpp',
    'lock': MODULE / 'playerbot/EncounterMovementLock.h',
    'motion': REPO / 'src/game/MotionGenerators/MotionMaster.cpp',
    'motion_header': REPO / 'src/game/MotionGenerators/MotionMaster.h',
    'aoe': MODULE / 'playerbot/strategy/values/AoeValues.cpp',
    'executor': MODULE / 'playerbot/strategy/actions/PartyPositionActions.cpp',
}
texts = {name: path.read_text(encoding='utf-8-sig') for name, path in inputs.items()}
policy = '\n'.join([
    extract(texts['policy'], 'struct CombatRule', True),
    extract(texts['policy'], 'inline CombatRule const* CombatRules(size_t& count)'),
    extract(texts['policy'], 'inline bool AvoidGroundSpell('),
    extract(texts['policy'], 'struct MovementLockRule', True),
    extract(texts['policy'], 'inline MovementLockRule const* MovementLockRules(size_t& count)'),
])

source = r'''
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <limits>
#include <list>
#include <map>
#include <mutex>
#include <optional>
#include <stdexcept>
#include <string>
#include <tuple>
#include <utility>
#include <vector>
using uint8 = uint8_t;
using uint32 = uint32_t;
using uint64 = uint64_t;
struct ObjectGuid { void Clear() { *this = ObjectGuid(); }
    uint32 value = 0;
    ObjectGuid() = default;
    ObjectGuid(uint32 value) : value(value) {}
    bool operator<(ObjectGuid b) const { return value < b.value; }
    bool operator==(ObjectGuid b) const { return value == b.value; }
    bool operator!=(ObjectGuid b) const { return value != b.value; }
};
struct Unit; struct Player; struct Creature; struct Map; struct PlayerbotAI; struct DynamicObject;
enum CurrentSpellTypes { CURRENT_GENERIC_SPELL, CURRENT_CHANNELED_SPELL, CURRENT_AUTOREPEAT_SPELL };
constexpr int SPELL_STATE_FINISHED = 1;
constexpr uint32 SPELL_ATTR_USES_RANGED_SLOT = 1;
constexpr uint32 SPELL_RANGE_FLAG_MELEE = 1;
constexpr int PLAYERSPELL_REMOVED = 1, RANGED_ATTACK = 2, SPELLMOD_RANGE = 3;
constexpr int DIST_CALC_COMBAT_REACH = 0;
constexpr uint32 UNIT_STAT_CAN_NOT_MOVE = 1, UNIT_STAT_PROPELLED = 2;
constexpr uint32 UNIT_STAT_CHASE = 4, UNIT_STAT_FOLLOW = 8, UNIT_STAT_CHASE_MOVE = 16, UNIT_STAT_FOLLOW_MOVE = 32;
enum MovementType { IDLE_MOTION_TYPE, CHASE_MOTION_TYPE, FOLLOW_MOTION_TYPE,
    EFFECT_MOTION_TYPE, FALL_MOTION_TYPE, TAXI_MOTION_TYPE, CONFUSED_MOTION_TYPE,
    FLEEING_MOTION_TYPE, TIMED_FLEEING_MOTION_TYPE };
enum class MovementOwner { Native, Seat };
struct MovementGenerator {
    MovementType type = IDLE_MOTION_TYPE;
    MovementType GetMovementGeneratorType() const { return type; }
};
struct Ownership { bool MaySubmit(MovementOwner) const { return true; } };
struct MotionMaster {
    Unit* m_owner = nullptr;
    bool m_botMovementEnabled = true;
    MovementOwner m_requestedOwner = MovementOwner::Seat;
    Ownership m_movementOwnership;
    MovementGenerator generator;
    unsigned clears = 0, launches = 0, adopts = 0;
    using BotMovementLock = bool (*)(Unit*);
    static BotMovementLock& BotMovementLockProvider() { static BotMovementLock f = nullptr; return f; }
    @LOCK_CHECK@
    bool CanChangeMovement();
    void RefreshBotMotion() {}
    bool empty() const { return generator.type == IDLE_MOTION_TYPE; }
    MovementGenerator* top() { return &generator; }
    MovementType GetCurrentMovementGeneratorType() const { return generator.type; }
    void Clear(bool, bool = false) { ++clears; generator.type = IDLE_MOTION_TYPE; }
    void MoveIdle() { generator.type = IDLE_MOTION_TYPE; }
    void AdoptBotSpline() { ++adopts; }
};
struct SpellEntry {
    uint32 Id = 0, rangeIndex = 0, attributes = 0;
    bool passive = false, positive = false, area = false, direct = true, periodic = false;
    bool HasAttribute(uint32 bit) const { return (attributes & bit) != 0; }
};
struct Spell { SpellEntry const* m_spellInfo = nullptr; int state = 0; int getState() const { return state; } };
struct SpellRangeEntry { float minRange = 0, maxRange = 0; uint32 Flags = 0; };
bool IsPassiveSpell(SpellEntry const* s) { return s->passive; }
bool IsPositiveSpell(SpellEntry const* s) { return s->positive; }
bool IsAreaOfEffectSpell(SpellEntry const* s) { return s->area; }
bool SpellHasDirectDamage(SpellEntry const* s) { return s->direct; }
bool SpellHasPeriodicDamage(SpellEntry const* s) { return s->periodic; }
struct ItemPrototype { float RangedModRange = 100; };
struct Item { ItemPrototype proto; ItemPrototype const* GetProto() const { return &proto; } };
struct WorldObject {
    float x = 0, y = 0, z = 0;
    virtual ~WorldObject() = default;
    float GetPositionX() const { return x; }
    float GetPositionY() const { return y; }
    float GetPositionZ() const { return z; }
};
struct Unit : WorldObject {
    ObjectGuid guid;
    uint32 entry = 0;
    Map* map = nullptr;
    bool alive = true, world = true, player = false, combat = true, engaged = true;
    bool urgent = false, allowed = true, immune = false, attackable = true, los = true;
    float anchorDistance = 0;
    Unit* anchor = nullptr;
    Unit* victim = nullptr;
    uint32 castId = 0, auraId = 0, states = 0;
    std::map<CurrentSpellTypes, Spell*> casts;
    MotionMaster motion;
    Unit() { motion.m_owner = this; }
    bool IsAlive() const { return alive; }
    bool IsInWorld() const { return world; }
    bool IsPlayer() const { return player; }
    bool IsInCombat() const { return combat; }
    uint32 GetEntry() const { return entry; }
    uint32 GetGUIDLow() const { return guid.value; }
    ObjectGuid GetObjectGuid() const { return guid; }
    uint32 GetMapId() const;
    uint32 GetInstanceId() const;
    Map* GetMap() const { return map; }
    bool HasAura(uint32 id) const { return auraId == id; }
    float meleeReach = 5;
    float GetCombatReach() const { return 1; }
    float GetCombinedCombatReach(Unit*,bool) const { return meleeReach; }
    bool IsInMap(Unit const* other) const { return map == other->map; }
    bool IsWithinDistInMap(Unit const* other, float radius) const;
    float GetDistance(Unit const* other) const {
        return std::sqrt((x-other->x)*(x-other->x)+(y-other->y)*(y-other->y)+(z-other->z)*(z-other->z));
    }
    bool hasUnitState(uint32 mask) const { return (states & mask) != 0; }
    void clearUnitState(uint32 mask) { states &= ~mask; }
    MotionMaster* GetMotionMaster() { return &motion; }
    Unit* GetVictim() const { return victim; }
    Spell* GetCurrentSpell(CurrentSpellTypes type) const {
        auto i=casts.find(type); return i==casts.end() ? nullptr : i->second;
    }
};
struct Creature : Unit {};
struct GroupReference {
    Player* member = nullptr;
    GroupReference* following = nullptr;
    Player* getSource() const { return member; }
    GroupReference* next() const { return following; }
};
struct Group {
    uint32 id = 1;
    GroupReference* first = nullptr;
    uint32 GetId() const { return id; }
    GroupReference* GetFirstMember() const { return first; }
};
struct KnownSpell { int state = 0; bool disabled = false; };
constexpr int MOVE_RUN_BACK = 1;
struct Player : Unit {
    float GetSpeed(int) const { return 4.5f; }
    void SetFacingToObject(WorldObject*) {}
    PlayerbotAI* ai = nullptr;
    Group* group = nullptr;
    Unit* manual = nullptr;
    int role = 3;
    bool teleported = false, lastMelee = false;
    unsigned attacks = 0, interrupts = 0;
    float rangeMod = 0;
    Player* modOwner = this;
    Item* weapon = nullptr;
    ObjectGuid selected;
    std::map<uint32, KnownSpell> known;
    Player() { player = true; }
    PlayerbotAI* GetPlayerbotAI() const { return ai; }
    Group* GetGroup() const { return group; }
    bool IsBeingTeleported() const { return teleported; }
    auto const& GetSpellMap() const { return known; }
    Item* GetWeaponForAttack(int) { return weapon; }
    Player* GetSpellModOwner() { return modOwner; }
    void ApplySpellMod(uint32, int, float& maximum) { maximum += rangeMod; }
    bool IsWithinLOSInMap(Unit const* target, bool) const { return target->los; }
    bool CanAttack(Unit const* target) const { return target && target->attackable; }
    void InterruptSpell(CurrentSpellTypes type, bool = true) { ++interrupts; casts.erase(type); }
    bool Attack(Unit* target, bool melee) { ++attacks; victim=target; lastMelee=melee; return true; }
    void AttackStop() { victim=nullptr; }
    void SetSelectionGuid(ObjectGuid value) { selected=value; }
    char const* GetName() const { return "fixture"; }
};
struct Store {
    std::map<ObjectGuid, Creature*> creatures;
    template<class T> auto begin() { return creatures.begin(); }
    template<class T> auto end() { return creatures.end(); }
};
struct Map {
    uint32 id = 532, instance = 1;
    float height = 10;
    bool terrainOk = true, pointLos = true;
    // Route boundary controls: 0 normal; 1 reject; 2 horizontal excursion;
    // 3 vertical excursion; 4 actual endpoint differs from requested point.
    int routeMode = 0;
    unsigned routeCalls = 0;
    Store store;
    Unit* policyBoss = nullptr;
    std::map<ObjectGuid,DynamicObject*> dynamics;
    Store& GetObjectsStore() { return store; }
    Unit* GetUnit(ObjectGuid guid) { auto i=store.creatures.find(guid); return i==store.creatures.end()?nullptr:i->second; }
    float GetHeight(float, float, float, bool) const { return height; }
    DynamicObject* GetDynamicObject(ObjectGuid guid) {
        auto i=dynamics.find(guid);return i==dynamics.end()?nullptr:i->second;
    }
};
uint32 Unit::GetMapId() const { return map ? map->id : 0; }
uint32 Unit::GetInstanceId() const { return map ? map->instance : 0; }
bool Unit::IsWithinDistInMap(Unit const* other, float radius) const {
    return IsInMap(other) && GetDistance(other)<=radius;
}
struct Context {
    template<class T> struct Value {
        T* data;
        T& Get() { return *data; }
        operator T const&() const { return *data; }
    };
    std::map<std::string,ObjectGuid> targets;
    std::list<ObjectGuid> dynamics;
    Value<std::list<ObjectGuid>> dynamicValue{&dynamics};
    template<class T> Value<T>* GetValue(char const*) { return &dynamicValue; }
};
using AiObjectContext = Context;
struct PlayerbotAI {
    Player* bot;
    Context context;
    unsigned stops = 0;
    explicit PlayerbotAI(Player* bot) : bot(bot) { bot->ai=this; }
    Player* GetBot() { return bot; }
    static bool IsTank(Player* p) { return p->role==0; }
    static bool IsHeal(Player* p) { return p->role==4; }
    bool IsRanged(Player* p) { return p->role==2 || p->role==3; }
    bool IsMelee(Player* p) { return p->role==1; }
    bool CanMove() { return bot->motion.CanChangeMovement(); }
    void StopMoving() { ++stops; }
    Context* GetAiObjectContext() { return &context; }
};
template<class T> void AiSetValue(Context* c, char const* name, T value) { c->targets[name]=value; }
struct Facade {
    std::map<uint32, SpellEntry> spells;
    std::map<uint32, SpellRangeEntry> ranges;
    SpellEntry const* LookupSpellInfo(uint32 id) const {
        auto i=spells.find(id);return i==spells.end()?nullptr:&i->second;
    }
    SpellRangeEntry const* LookupSpellRangeEntry(uint32 id) const {
        auto i=ranges.find(id);return i==ranges.end()?nullptr:&i->second;
    }
    bool IsAlive(Player* p) const { return p->alive; }
    bool IsHostileTo(Player*,Unit* caster) const { return !caster->player; }
} sServerFacade;
struct SpellTemplate {
    template<class T> T const* LookupEntry(uint32 id) const { return sServerFacade.LookupSpellInfo(id); }
} sSpellTemplate;
bool IsPositiveEffect(SpellEntry const* s,int) { return s->positive; }
struct DynamicObject : WorldObject {
    uint32 spell=0,mapId=532;
    Map* map=nullptr;
    bool world=true;
    uint32 duration=2000;
    Unit* caster=nullptr;
    float radius=10;
    bool affects=true;
    uint32 GetSpellId() const { return spell; }
    bool IsInWorld() const { return world; }
    Map* GetMap() const { return map; }
    uint32 GetDuration() const { return duration; }
    int GetEffIndex() const { return 0; }
    Unit* GetCaster() const { return caster; }
    float GetRadius() const { return radius; }
    float GetCombatReach() const { return 0; }
    bool IsAffecting(Unit*) const { return affects; }
    uint32 GetMapId() const { return mapId; }
    float GetDistance(Unit* p,bool,int) const {
        return std::sqrt((x-p->x)*(x-p->x)+(y-p->y)*(y-p->y)+(z-p->z)*(z-p->z));
    }
};
struct WorldLocation {
    uint32 map=0;float x=0,y=0,z=0;
    WorldLocation()=default;
    WorldLocation(uint32 map,float x,float y,float z,float) : map(map),x(x),y(y),z(z) {}
};
struct HostileAoeCircle { WorldLocation center;float radius=0; };
struct Config { float aoeRadius=10; } sPlayerbotAIConfig;
struct Logger { template<class... Args> void outError(char const*, Args...) {} } sLog;
struct PossibleAttackTargetsValue {
    static bool AllowsTarget(Unit* target, Player*) { return target && target->allowed; }
    static bool IsImmuneToDamage(Unit* target, Player*) { return target && target->immune; }
};
namespace encounteradds {
    struct Inspection { bool urgent=false; Unit* anchor=nullptr; float distance=0; };
    Unit* PolicyBoss(Player* p) { return p->map ? p->map->policyBoss : nullptr; }
    Inspection Inspect(Unit* u) { return u ? Inspection{u->urgent && u->alive && u->world,u->anchor,u->anchorDistance} : Inspection{}; }
}
namespace encountertactics { Unit* ManualFocus(Player* p) { return p->manual; } }
struct AttackAction { static bool WaitingForTankThreat(PlayerbotAI*, Player*, Unit*) { return false; } };
namespace behavoraudit { enum class Kind { Target }; void Note(Player*, Kind, char const*, char const*, char const*) {} }
namespace ai { namespace spread {
    struct Point { float x=0,y=0,z=0; };
    @POLICY@
} }
namespace ai { namespace encounterlock { @ACTIVE@ } }
@CAN_CHANGE@
namespace Movement {
    using PointsArray = std::vector<ai::spread::Point>;
    struct MoveSplineInit {
        Player& bot;
        explicit MoveSplineInit(Player& bot) : bot(bot) {}
        void MovebyPath(PointsArray const&) {}
        void SetFacing(WorldObject*) {}
        void SetWalk(bool) {}
        void SetVelocity(float) {}
        int Launch() { ++bot.motion.launches;return 1; }
    };
}
namespace ai { namespace spread {
    Point At(Unit* unit) { return {unit->x,unit->y,unit->z}; }
    float Distance(Point const& a,Point const& b) { return std::sqrt((a.x-b.x)*(a.x-b.x)+(a.y-b.y)*(a.y-b.y)+(a.z-b.z)*(a.z-b.z)); }
    bool Route(Player* bot, Point const& point, Movement::PointsArray& path, float& cost, float) {
        ++bot->map->routeCalls;
        if(bot->map->routeMode==1)return false;
        path.push_back(At(bot));
        if(bot->map->routeMode==2)path.push_back({bot->map->policyBoss->x+bot->meleeReach+1,bot->y,bot->z});
        if(bot->map->routeMode==3)path.push_back({bot->x,bot->y,bot->z+bot->meleeReach+1});
        path.push_back(bot->map->routeMode==4?At(bot):point);cost=1;return true;
    }
} namespace pullback { bool MoveAllowed(Player*, float, float, float) { return true; } } }
namespace partypos {
    struct Slot { uint32 guid=0;uint8 role=0;float x=0,y=0,z=0; };
    bool EngagedByParty(Player* p, Creature* boss) { return boss->alive && boss->world && boss->engaged && boss->map==p->map; }
    bool LiveMechanicCast(Creature* boss, uint32 id) { return boss->castId==id; }
    uint8 RoleOf(Player* p, Creature*) { return uint8(p->role); }
    bool TerrainOK(Map* map,float,float,float,float& z) { z=map->height;return map->terrainOk; }
    bool SlotHasLosTo(Unit*,Map* map,float,float,float) { return map->pointLos; }
}
namespace mechanics {
    struct State { bool boom=false,returning=false; };
    std::mutex& Mutex() { static std::mutex m;return m; }
    std::map<uint32,State>& States() { static std::map<uint32,State> m;return m; }
    bool DoorBacklineSlot(Player*,partypos::Slot&,bool=false);
    @DOOR@
    @MELEE_GROUND@
    @CAST_MOVE@
    @MOVE_POINT@
    bool MurmurActive(Player*) { return false; }
    bool MurmurSlot(Player*,partypos::Slot&) { return false; }
    @MECHANIC_SLOT@
    @MECHANIC_ACTIVE@
}
namespace ai { namespace encounterposition { namespace mechanics {
    using ::mechanics::MeleeGroundSlot;
    using ::mechanics::MoveToPoint;
} } }
struct BotMem { int spec=0;uint32 lastDecisionMs=100;ObjectGuid encounterFocus; };
bool IsMeleeSpec(int spec) { return spec==1; }
@FOCUS@
@COLLECT_AOE@
struct HasAreaDebuffValue {
    Unit* target=nullptr;
    Context* context=nullptr;
    Unit* GetTarget() const { return target; }
    bool Calculate();
};
@AREA_DEBUFF@
unsigned checks=0;
void check(bool condition, char const* label) {
    ++checks;if (!condition) throw std::runtime_error(label);
}
void close(float actual,float expected,char const* label) { check(std::fabs(actual-expected)<0.001f,label); }
struct Fixture {
    Map map;
    Creature boss, water, alternate;
    Group group;
    Player bot, peer, human;
    PlayerbotAI ai{&bot}, peerAI{&peer};
    BotMem memory, peerMemory;
    GroupReference member{&human,nullptr};
    Fixture() {
        static uint32 id=100;
        map.instance=++id;group.id=id;
        boss.guid=++id;boss.entry=16524;boss.z=10;boss.map=&map;
        water.guid=++id;water.entry=17167;water.x=25;water.z=10;water.map=&map;
        alternate.guid=++id;alternate.entry=17167;alternate.x=20;alternate.z=10;alternate.map=&map;
        for (auto* add : {&water,&alternate}) { add->urgent=true;add->anchor=&boss;add->anchorDistance=add->x; }
        alternate.allowed=false;
        bot.guid=++id;peer.guid=++id;human.guid=++id;
        for (auto* p : {&bot,&peer,&human}) { p->map=&map;p->group=&group;p->z=10;p->victim=&boss; }
        group.first=&member;
        map.policyBoss=&boss;
        map.store.creatures={{boss.guid,&boss},{water.guid,&water},{alternate.guid,&alternate}};
        bot.known={{101,{}}};peer.known={{102,{}}};
        sServerFacade.spells.clear();sServerFacade.ranges.clear();
        sServerFacade.spells[101]={101,101};sServerFacade.ranges[101]={0,30,0};
        sServerFacade.spells[102]={102,102};sServerFacade.ranges[102]={0,40,0};
        MotionMaster::BotMovementLockProvider()=&ai::encounterlock::Active;
        mechanics::States().clear();
    }
    bool focus() { return TryEncounterAddFocus(&ai,&memory); }
};
void testDoor() {
    Fixture f;partypos::Slot slot;
    constexpr float retreatX = -11186.568f, retreatY = -1884.603f, retreatZ = 231.722f;
    f.boss.x = -11164.800f;
    f.boss.y = -1912.010f;
    f.boss.z = 232.092f;
    for (int role : {0,1,2,3,4}) {
        f.bot.role=role;f.boss.castId=0;
        check(mechanics::DoorBacklineSlot(&f.bot,slot)==(role==4),"only the healer uses the routine door slot");
        if (role == 4) {
            close(slot.x,retreatX,"routine uses the fixed retreat x");
            close(slot.y,retreatY,"routine uses the fixed retreat y");
            close(slot.z,retreatZ,"routine uses the fixed retreat floor");
        }
        check(!mechanics::MurmurMayMoveWhileCasting(&f.bot),"routine slot cannot interrupt");
        f.boss.castId=29973;
        check(mechanics::DoorBacklineSlot(&f.bot,slot),"AE gives every role a door slot");
        check(slot.role==role && slot.guid==f.bot.guid.value,"slot keeps role and actor");
        close(slot.x,retreatX,"shared retreat x");close(slot.y,retreatY,"shared retreat y");close(slot.z,retreatZ,"shared retreat floor");
        close(std::hypot(slot.x-f.boss.x,slot.y-f.boss.y),35,"35yd from the Blink marker");
        check(mechanics::MurmurMayMoveWhileCasting(&f.bot),"AE interrupts casting for every role");
        f.boss.castId=29969;
        check(!mechanics::MurmurMayMoveWhileCasting(&f.bot),"Blizzard alone cannot interrupt");
    }
    f.bot.role=0;f.boss.castId=29973;
    // First failed cast in the trial: the old 35yd projection overshot the door.
    f.boss.x = -11171.675f;
    f.boss.y = -1909.372f;
    f.boss.z = 232.009f;
    check(mechanics::DoorBacklineSlot(&f.bot,slot),"retreat still assigned when the boss moves toward the door");
    close(slot.x,retreatX,"boss movement leaves retreat x fixed");
    close(slot.y,retreatY,"boss movement leaves retreat y fixed");
    close(slot.z,retreatZ,"boss movement leaves retreat floor fixed");
    f.boss.engaged=false;check(!mechanics::DoorBacklineSlot(&f.bot,slot),"party encounter required");
    f.boss.engaged=true;f.map.id=555;check(!mechanics::DoorBacklineSlot(&f.bot,slot),"policy map scope");
    mechanics::States()[f.bot.guid.value].boom=true;
    check(mechanics::MurmurMayMoveWhileCasting(&f.bot),"existing Murmur boom permission preserved");
    mechanics::States()[f.bot.guid.value]={false,true};
    check(mechanics::MurmurMayMoveWhileCasting(&f.bot),"existing Murmur return permission preserved");
    check(!mechanics::MurmurMayMoveWhileCasting(nullptr),"null actor");
}
void testExistingLock() {
    Fixture f;f.boss.castId=29973;partypos::Slot slot;
    check(mechanics::DoorBacklineSlot(&f.bot,slot),"AE destination exists before lock check");
    ai::spread::Point goal{slot.x,slot.y,slot.z};
    check(mechanics::MoveToPoint(&f.bot,goal,&f.boss),"unlocked shared movement allowed");
    check(f.bot.motion.launches==1,"shared mover launches once");
    f.human.auraId=29946;
    check(ai::encounterlock::Active(&f.bot),"human party wreath locks actor");
    check(mechanics::DoorBacklineSlot(&f.bot,slot),"slot generation leaves lock to shared mover");
    check(!mechanics::MoveToPoint(&f.bot,goal,&f.boss),"existing movement admission blocks AE under wreath");
    check(f.bot.motion.launches==1,"wreath prevents new displacement");
    f.human.auraId=0;check(mechanics::MoveToPoint(&f.bot,goal,&f.boss),"aura expiry permits AE escape");
    check(f.bot.motion.launches==2,"movement resumes after actual expiry");
}
void testFocus() {
    { Fixture f;check(f.focus(),"encounter focus handled");check(f.bot.victim==&f.water,"in-range water selected");
      check(!f.bot.lastMelee,"ranged attack stays ranged");
      check(f.ai.context.targets["current target"]==f.water.guid && f.ai.context.targets["attack target"]==f.water.guid,"AI target bookkeeping");
      f.water.x=31;check(f.focus(),"old water range rechecked");check(f.bot.victim==&f.water,"last eligible water remains selected for movement");
      f.water.x=25;f.focus();f.water.los=false;f.focus();check(f.bot.victim==&f.water,"last eligible water stays selected across LOS loss"); }
    // Both actors can initially reach two adds. Long-range actor's cache must
    // not make the short-range actor inherit a farther selection on next tick.
    { Fixture f;f.water.x=35;f.water.anchorDistance=1;f.alternate.allowed=true;f.alternate.x=20;f.alternate.anchorDistance=2;
      check(TryEncounterAddFocus(&f.peerAI,&f.peerMemory),"long-range peer handled");check(f.peer.victim==&f.water,"long-range actor picks nearer-to-boss water");
      f.focus();check(f.bot.victim==&f.water,"short-range actor keeps the shared water target");
      f.focus();check(f.bot.victim==&f.water,"shared cache stable");
      TryEncounterAddFocus(&f.peerAI,&f.peerMemory);check(f.peer.victim==&f.water,"both casters keep one shared target"); }
    { Fixture f;f.boss.entry=15688;f.water.entry=17248;f.map.policyBoss=nullptr;
      f.bot.manual=&f.boss;f.water.x=35;
      check(f.focus(),"Illhoof chain claims the target");check(f.bot.victim==&f.water,"chain preempts boss mark even outside range");
      f.water.alive=false;
      check(f.focus() && f.bot.victim==&f.boss,"dead chain returns to Illhoof"); }
    { Fixture f;f.water.x=90;f.memory.spec=1;f.bot.role=1;f.focus();
      check(f.bot.victim==&f.water && f.bot.lastMelee,"melee selects distant water for melee chase"); }
    for (bool safe : {false,true}) { Fixture f;f.memory.spec=1;f.bot.role=1;
      DynamicObject ground;ground.map=&f.map;ground.z=10;ground.spell=29951;ground.radius=1;
      f.map.dynamics[900]=&ground;f.ai.context.dynamics={900};f.map.routeMode=safe?0:1;
      f.focus();check(f.bot.victim==&f.boss,"affected melee attacks boss with or without safe ground slot");
      f.bot.manual=&f.water;f.focus();check(f.bot.victim==&f.water,"manual skull wins over ground fallback");
      f.water.immune=true;f.focus();check(f.bot.victim==&f.boss,"banished water is skipped even when marked"); }
    { Fixture f;f.water.x=35;f.bot.manual=&f.water;f.focus();check(f.bot.victim==&f.water,"manual skull overrides automatic range choice"); }
    for (int role : {0,4}) { Fixture f;f.bot.role=role;check(!f.focus(),"tank and healer excluded");check(f.bot.victim==&f.boss,"support role victim unchanged"); }
    for (int reason=0;reason<5;++reason) { Fixture f;
      if(reason==0)f.water.allowed=false;if(reason==1)f.water.immune=true;if(reason==2)f.water.attackable=false;
      if(reason==3)f.water.entry=999;if(reason==4)f.water.urgent=false;
      f.focus();check(f.bot.victim==&f.boss,"target admission and priority preserved"); }
    { Fixture f;f.boss.entry=15688;f.water.entry=17248;f.alternate.entry=17248;f.water.los=false;f.alternate.allowed=true;f.alternate.x=20;f.focus();check(f.bot.victim==&f.alternate,"in-LOS water has priority"); }
    { Fixture f;f.boss.entry=15688;f.water.entry=17248;f.alternate.entry=17248;f.water.x=35;f.bot.rangeMod=6;f.focus();check(f.bot.victim==&f.water,"spell range talent modifier applied"); }
    { Fixture f;f.boss.entry=15688;f.water.entry=17248;f.alternate.entry=17248;Item weapon;weapon.proto.RangedModRange=150;f.bot.weapon=&weapon;
      sServerFacade.spells[101].attributes=SPELL_ATTR_USES_RANGED_SLOT;f.water.x=44;f.focus();
      check(f.bot.victim==&f.water,"ranged weapon range modifier applied"); }
    { Fixture f;f.boss.entry=15688;f.water.entry=17248;f.alternate.entry=17248;sServerFacade.ranges[101]={8,30,0};f.water.x=7;f.alternate.allowed=true;f.alternate.x=20;f.focus();check(f.bot.victim==&f.alternate,"ranged minimum range respected"); }
    for (float range : {20,30,40}) for (float distance : {19.9f,20.f,20.1f,29.9f,30.f,30.1f,39.9f,40.f,40.1f}) {
      Fixture f;f.boss.entry=15688;f.water.entry=17248;f.alternate.entry=17248;sServerFacade.ranges[101].maxRange=range;f.water.x=distance;f.water.anchorDistance=1;
      f.alternate.allowed=true;f.alternate.x=20;f.alternate.anchorDistance=2;f.focus();
      check(f.bot.victim==(distance<=range ? static_cast<Unit*>(&f.water) : &f.alternate),"per-spell range boundary"); }
    for (int reason=0;reason<9;++reason) { Fixture f;f.boss.entry=15688;f.water.entry=17248;f.alternate.entry=17248;
      if(reason==0)f.bot.known[101].state=PLAYERSPELL_REMOVED;
      if(reason==1)f.bot.known[101].disabled=true;
      if(reason==2)sServerFacade.spells[101].passive=true;
      if(reason==3)sServerFacade.spells[101].positive=true;
      if(reason==4)sServerFacade.spells[101].area=true;
      if(reason==5)sServerFacade.spells[101].direct=false;
      if(reason==6)sServerFacade.ranges[101].Flags=SPELL_RANGE_FLAG_MELEE;
      if(reason==7)sServerFacade.ranges.erase(101);
      if(reason==8)sServerFacade.spells.erase(101);
      f.focus();check(f.bot.victim==&f.water,"last eligible water remains the movement target without a ready range"); }
    { Fixture f;f.boss.entry=15688;f.water.entry=17248;f.alternate.entry=17248;sServerFacade.spells[101].direct=false;sServerFacade.spells[101].periodic=true;
      f.focus();check(f.bot.victim==&f.water,"periodic damage spell range accepted"); }
    { Fixture f;SpellEntry offensive{200,0};SpellEntry helpful{201,0};helpful.positive=true;
      Spell bad{&offensive},good{&helpful};f.bot.casts[CURRENT_GENERIC_SPELL]=&bad;f.bot.casts[CURRENT_CHANNELED_SPELL]=&good;
      f.bot.motion.generator.type=CHASE_MOTION_TYPE;f.focus();
      check(!f.bot.GetCurrentSpell(CURRENT_GENERIC_SPELL),"old offensive cast cancelled on switch");
      check(f.bot.GetCurrentSpell(CURRENT_CHANNELED_SPELL)==&good,"friendly support cast preserved");
      check(f.ai.stops==1 && f.bot.motion.clears==1,"old chase stopped when focus changes"); }
}
void testMeleeGround() {
    Fixture f;f.bot.role=1;f.memory.spec=1;f.bot.x=2;
    DynamicObject ground;ground.map=&f.map;ground.x=2;ground.z=10;ground.spell=29951;ground.radius=1;
    f.map.dynamics[900]=&ground;f.ai.context.dynamics={900};
    partypos::Slot slot;bool affected=false;
    auto plan=[&]() { return mechanics::MeleeGroundSlot(&f.bot,slot,&affected); };
    check(plan() && affected,"actual Blizzard circle affects melee");
    check(std::hypot(slot.x-f.boss.x,slot.y-f.boss.y)<f.bot.meleeReach,"sidestep remains strictly inside boss melee");
    check(std::hypot(slot.x-ground.x,slot.y-ground.y)>ground.radius+f.bot.GetCombatReach(),"sidestep exits combat-reach Blizzard sphere");
    close(slot.z,10,"sidestep stays on floor");
    check(mechanics::MurmurMayMoveWhileCasting(&f.bot),"Blizzard melee escape may interrupt casting");
    check(mechanics::MechanicActive(&f.bot),"ground sidestep owns mechanic position");
    check(mechanics::MechanicSlot(&f.bot,slot),"ground sidestep supplied by shared mechanic provider");
    f.boss.castId=29973;check(mechanics::MechanicSlot(&f.bot,slot),"AE plus Blizzard has mechanic slot");
    close(slot.x,-11186.568f,"AE door escape takes precedence over melee ground dodge");
    close(slot.y,-1884.603f,"AE precedence keeps the fixed retreat y");f.boss.castId=0;
    for(int mode : {1,2,3,4}) {
        f.map.routeMode=mode;f.map.routeCalls=0;
        check(plan() && affected,"no admissible route keeps affected melee hold slot");
        close(slot.x,f.bot.x,"rejected/detouring/unsafe-end route holds current x");
        close(slot.y,f.bot.y,"rejected/detouring/unsafe-end route holds current y");
        check(f.map.routeCalls>0,"planner consulted real route boundary");
    }
    f.map.routeMode=0;ground.radius=100;
    check(plan() && affected,"Blizzard covering all melee points returns hold");
    close(slot.x,f.bot.x,"no-safe ground fallback holds inside melee");
    f.focus();check(f.bot.victim==&f.boss,"affected melee holds at boss when the ground route is unsafe");
    f.bot.x=6;check(!plan() && affected,"affected actor outside melee receives no outbound slot");
    ground.radius=1;f.bot.x=2;
    for(int invalid : {0,1,2,3,4,5,6}) {
        ground.world=true;ground.duration=2000;ground.spell=29951;ground.map=&f.map;ground.z=10;ground.radius=1;
        if(invalid==0)ground.world=false;
        if(invalid==1)ground.duration=0;
        if(invalid==2)ground.spell=30010;
        if(invalid==3)ground.map=nullptr;
        if(invalid==4)ground.z=20;
        if(invalid==5)ground.radius=std::numeric_limits<float>::quiet_NaN();
        if(invalid==6)ground.radius=std::numeric_limits<float>::infinity();
        affected=true;check(!plan() && !affected,"invalid/expired/other-floor ground does not create mechanic");
    }
    ground.z=10;ground.radius=1;ground.map=&f.map;
    for(int role : {2,3,4}) { f.bot.role=role;affected=true;
        check(!plan() && !affected,"ground sidestep limited to tank and melee actors"); }
    f.bot.role=0;check(plan() && affected,"tank can sidestep within its melee reach");
    f.bot.role=1;f.map.height=16;
    check(plan() && affected,"out-of-melee height candidates leave current hold");close(slot.x,f.bot.x,"height reject hold");
    f.map.height=10;f.map.pointLos=false;
    check(plan() && affected,"all candidate LOS failures leave current hold");close(slot.x,f.bot.x,"LOS reject hold");
    f.map.pointLos=true;f.map.id=555;affected=true;check(!plan() && !affected,"ground planner respects policy map");
}
void testGroundPolicy() {
    check(!ai::spread::AvoidGroundSpell(532,29951),"Aran Blizzard no-dodge experiment enabled");
    check(ai::spread::AvoidGroundSpell(555,29951),"Blizzard no-dodge limited to configured map");
    check(ai::spread::AvoidGroundSpell(532,30010),"unrelated ground spell unchanged");
    Fixture f;
    DynamicObject ground;ground.z=10;ground.caster=&f.boss;
    f.map.dynamics[900]=&ground;f.ai.context.dynamics={900};
    HasAreaDebuffValue debuff;debuff.target=&f.bot;debuff.context=&f.ai.context;
    for (uint32 spell : {29951u,30010u,29946u,29882u}) {
        ground.spell=spell;sServerFacade.spells[spell]={spell,0};
        bool expected=spell==30010;
        check(debuff.Calculate()==expected,"production area-debuff path suppresses only configured/existing exceptions");
        check(!CollectHostileAoeCircles(&f.ai,true,true).empty()==expected,"production hazard collection honors the same policy");
    }
    f.map.id=555;ground.mapId=555;ground.spell=29951;
    check(debuff.Calculate(),"other-map Blizzard area-debuff behavior preserved");
    check(!CollectHostileAoeCircles(&f.ai,true,true).empty(),"other-map Blizzard hazard behavior preserved");
}
int main() {
    try { testDoor();testExistingLock();testFocus();testGroundPolicy();testMeleeGround(); }
    catch(std::exception const& e) { std::cerr<<"FAIL after "<<checks<<" checks: "<<e.what()<<"\n";return 1; }
    std::cout<<"Aran combat policy: "<<checks<<" production-body checks passed\n";
}
'''

replacements = {
    '@POLICY@': policy,
    '@ACTIVE@': extract(texts['lock'], 'inline bool Active(Unit* unit)'),
    '@LOCK_CHECK@': extract(texts['motion_header'], 'bool IsBotMovementLocked() const'),
    '@CAN_CHANGE@': extract(texts['motion'], 'bool MotionMaster::CanChangeMovement()'),
    '@DOOR@': extract(texts['position'], 'inline bool DoorBacklineSlot(Player* bot, partypos::Slot& out, bool escapeOnly)'),
    '@MELEE_GROUND@': extract(texts['position'], 'inline bool MeleeGroundSlot(Player* bot,'),
    '@MECHANIC_SLOT@': extract(texts['position'], 'inline bool MechanicSlot(Player* bot,'),
    '@MECHANIC_ACTIVE@': extract(texts['position'], 'inline bool MechanicActive(Player* bot)'),
    '@CAST_MOVE@': extract(texts['position'], 'inline bool MurmurMayMoveWhileCasting(Player* bot)'),
    '@MOVE_POINT@': extract(texts['position'], 'inline bool MoveToPoint(Player* bot,'),
    '@FOCUS@': extract(texts['focus'], 'static bool TryEncounterAddFocus(PlayerbotAI* ai, BotMem* m)'),
    '@COLLECT_AOE@': extract(texts['aoe'], 'std::list<HostileAoeCircle> CollectHostileAoeCircles('),
    '@AREA_DEBUFF@': extract(texts['aoe'], 'bool HasAreaDebuffValue::Calculate()'),
}
for marker, body in replacements.items():
    source = source.replace(marker, body)

with tempfile.TemporaryDirectory(prefix='aran-policy-') as directory:
    temp = Path(directory)
    cpp = temp / 'test.cpp'
    cpp.write_text(source, encoding='utf-8')
    executable = temp / 'test'
    env = os.environ.copy()
    # Inherited injection affects the compiler too and can prevent ASan from
    # starting. The fixture binary links its own sanitizer runtime explicitly.
    env.pop('LD_PRELOAD', None)
    env['ASAN_OPTIONS'] = 'detect_leaks=0:abort_on_error=1'
    subprocess.run(['g++', '-std=c++17', '-Wall', '-Wextra', '-Werror',
                    '-Wno-misleading-indentation', '-fsanitize=address,undefined', '-fno-pie', '-no-pie', '-g',
                    str(cpp), '-o', str(executable)], check=True,env=env,timeout=60)
    # Keep sanitizer diagnostics bounded in the console even if runtime startup
    # fails on a host. The log itself remains in this temporary test directory.
    output = temp / 'execution.log'
    with output.open('w') as log:
        try:
            subprocess.run([str(executable)],check=True,env=env,timeout=15,stdout=log,stderr=subprocess.STDOUT)
        except (subprocess.CalledProcessError,subprocess.TimeoutExpired):
            with output.open('rb') as diagnostics:
                diagnostics.seek(max(0, output.stat().st_size - 8000))
                print(diagnostics.read().decode(errors='replace'))
            raise
    print(output.read_text(errors='replace'),end='')
    print('Extracted production input SHA256:')
    for name, path in inputs.items():
        print(hashlib.sha256(path.read_bytes()).hexdigest(), path.relative_to(REPO))
