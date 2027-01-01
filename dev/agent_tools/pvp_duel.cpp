// Standalone subset. See PVP_LAB.md for the boundary of the model.
#include "Spells/CombatCooldowns.h"
#include "Spells/CombatMath.h"
#include "Spells/CombatProjectile.h"
#include "Spells/CombatRage.h"
#include "Spells/CombatFrozen.h"
#include "Combat/CombatTimers.h"
#include "Combat/CombatReach.h"
#include "Movement/LinearSegment.h"
#include "playerbot/PvPDuelPosition.h"
#include "Spells/SpellEffectDefines.h"
#include "Spells/SpellAuraDefines.h"
#include "json/json.hpp"
#include <array>
#include <cmath>
#include <fstream>
#include <iostream>
#include <iomanip>
#include <memory>
#include <set>
#include <random>

using Json = nlohmann::json;
using namespace GameplayClock;
using std::to_string;
constexpr int Tick = 50;

void require(bool valid, std::string const& reason)
{
    if (!valid)
        throw std::runtime_error(reason);
}

Json read(char const* file)
{
    std::ifstream stream(file);
    require(bool(stream), file);
    return Json::parse(stream);
}

struct Effect
{
    int type, aura, base, dice, sides;
    float perLevel, dicePerLevel;
    int first = 0;
    std::vector<int> normalHits, frozenHits;
    unsigned crit=0, critFrozen=0;
    int nativeSlow=0;
    std::vector<int> criticalHits, frozenCriticalHits;
};

struct TalentProc
{
    int talent=0, id=0, duration=0, cooldown=0, amount=0, maxStacks=0, dr=0;
    unsigned flags=0, resist=0, school=0;
    double chance=0;
};

struct Ability
{
    int id, item, category, cooldown, categoryTime, gcd, gcdTime, cast, duration, school;
    int power, cost, rank, maxLevel, baseLevel, spellLevel;
    float range, radius, speed;
    bool global, freezes = false, allowed = true, ground = false;
    bool controlProc = false, critProc = false, blocksRegen = false;
    bool melee=false, unitRange=false;
    bool triggered=false;
    bool noThreat=false, ignoreInitialThreat=false;
    int child=0;
    float minRange=0, chargeSpeed=0, offset=0;
    TalentProc winter, clearcasting, frostbite;
    struct Miss { unsigned last, reason; int refund; };
    std::vector<Miss> missRolls;
    int dr = 0;
    unsigned procFlags = 0;
    std::array<Effect, 3> effects;
};

struct Arena
{
    float cx,cy,step;
    int width;
    std::vector<float> heights;
    std::vector<std::array<float,3>> nodes;
    std::set<std::pair<int,int>> blocked;
    explicit Arena(Json const& grid)
        : cx(grid.at("center").at(0)), cy(grid.at("center").at(1)), step(grid.at("step")), width(grid.at("width"))
    {
        require(width==101 && step==0.5f && grid.at("z").size()==size_t(width*width), "bad duel floor");
        for (auto const& v : grid.at("z"))
            heights.push_back(v.is_null() ? NAN : v.get<float>());
        if (grid.contains("nodes"))
        {
            nodes=grid.at("nodes").get<std::vector<std::array<float,3>>>();
            for (auto const& pair : grid.at("blocked"))
                blocked.emplace(pair[0].get<int>(),pair[1].get<int>());
        }
    }
    int closest(float x,float y) const
    {
        float best=INFINITY; int result=-1;
        for (int i=0;i<int(nodes.size());++i)
        {
            float dx=x-nodes[i][0], dy=y-nodes[i][1], d=dx*dx+dy*dy;
            if (d<best) { best=d; result=i; }
        }
        return result;
    }
    bool visible(float x,float y,float tx,float ty) const
    {
        return blocked.empty() || !blocked.count({closest(x,y),closest(tx,ty)});
    }
    float height(float x,float y) const
    {
        int i=int(std::round((x-cx)/step))+width/2, j=int(std::round((y-cy)/step))+width/2;
        if (i<0 || j<0 || i>=width || j>=width) return NAN;
        return heights[j*width+i];
    }
};

struct Profile
{
    Arena const* arena = nullptr;
    int guid, health, powerType, mana, rage, armor = 0, delay = 0;
    unsigned level, stance = 0;
    float x, y, z, low = 0, high = 0;
    float normLow = 0, normHigh = 0, speed = 7.f;
    int rageBonus = 0;
    float reach=5.f, leeway=0.f;
    int splineRemaining=-1;
    struct Chill
    {
        int id=0, remaining=0, duration=0, slow=0, delayChange=0;
        unsigned resist=0;
        bool swing=false, melee=false;
    } chill;
    TalentProc chillRoot;
    struct Regeneration
    {
        int limit=0, elapsed=0, period=0, interrupted=0;
        float normal=0, casting=0, rate=0;
        int peaceHp=0, combatHp=0, rageLoss=0;
    } regen;
    struct RageRegen { int id=0, remaining=0, period=0, amount=0; } rageRegen;
    std::map<int, Ability> abilities;
    std::map<int, int> inventory;
    std::set<int> virtualItems;
    std::map<int,Profile> variants;
    struct Change { int category, duration, form; bool global; };
    std::map<int,Change> changes;
    std::map<int,int> retention;
    int initialForm = 0;
    struct Periodic { int id=0, duration=0, interval=0, rage=0, healthPct=0; } onControl, onCrit;
    struct Shield { int id, capacity, schools, remaining; };
    std::vector<Shield> shields;
};

Json const& lookup(Json const& data, char const* name, int id)
{
    return data.at(name).at(to_string(id));
}

Profile profile(Json const& data, Json const& actor)
{
    Profile p{};
    p.guid = actor.at("guid");
    p.powerType = actor.at("powerType");
    require(p.powerType == 0 || p.powerType == 1, "unsupported resource");
    p.health = actor.at("health");
    p.mana = actor.at("power1");
    p.rage = actor.at("power2");
    p.level = actor.at("level");
    p.x = actor.at("position_x");
    p.y = actor.at("position_y");
    p.z = actor.at("position_z");
    if (actor.contains("stanceSpell"))
    {
        auto const& s = lookup(data, "spells", actor.at("stanceSpell"));
        unsigned form = s.at("EffectMiscValue1");
        require(form && form <= 32 && s.at("EffectApplyAuraName1") == SPELL_AURA_MOD_SHAPESHIFT, "invalid stance");
        p.stance = 1u << (form - 1);
    }
    auto add = [&](int id, int item, bool triggered=false)
    {
        auto const& s = lookup(data, "spells", id);
        Ability a{};
        a.id = id;
        a.item = item;
        a.triggered=triggered;
        a.noThreat=(s.at("AttributesEx").get<unsigned>() & Combat::NoThreat)!=0;
        a.ignoreInitialThreat=Combat::IgnoreInitialThreat(s.at("AttributesEx2"),s.at("AttributesEx3"));
        if (s.at("Effect1")==int(SPELL_EFFECT_CHARGE))
        {
            require(!item && !triggered && actor.contains("native") &&
                    s.at("Effect2")==int(SPELL_EFFECT_TRIGGER_SPELL) && s.at("Effect3")==0 &&
                    s.at("EffectTriggerSpell2")>0, "unsupported charge chain");
            a.child=s.at("EffectTriggerSpell2");
        }
        a.cooldown = s.at("RecoveryTime");
        a.category = s.at("Category");
        a.categoryTime = s.at("CategoryRecoveryTime");
        a.gcd = s.at("StartRecoveryCategory");
        a.gcdTime = s.at("StartRecoveryTime");
        a.power = s.at("PowerType");
        a.cost = s.at("ManaCost");
        a.school = s.at("SchoolMask");
        a.procFlags = s.at("ProcFlags");
        a.speed = s.at("Speed");
        a.spellLevel = s.at("SpellLevel");
        a.maxLevel = s.at("MaxLevel");
        a.baseLevel = s.at("BaseLevel");
        unsigned forms = s.at("Stances");
        a.allowed = (!forms || (forms & p.stance)) && !(s.at("StancesNot").get<unsigned>() & p.stance);
        a.ground = item && s.at("Targets")==64;
        require(a.power == 0 || a.power == 1 || !a.cost, "unsupported power");
        if (item)
        {
            auto const& t = lookup(data, "items", item);
            require(t.at("RequiredLevel").get<unsigned>() <= p.level && t.at("spelltrigger_1") == 0,
                    "item unavailable");
            if (t.at("spellcategory_1") != 0) a.category = t.at("spellcategory_1");
            if (t.at("spellcooldown_1") >= 0) a.cooldown = t.at("spellcooldown_1");
            if (t.at("spellcategorycooldown_1") >= 0) a.categoryTime = t.at("spellcategorycooldown_1");
        }
        a.global = a.category && (lookup(data, "SpellCategory", a.category).at(0).get<int>() & 2);
        a.cast = lookup(data, "SpellCastTimes", s.at("CastingTimeIndex")).at(0);
        a.range = lookup(data, "SpellRange", s.at("RangeIndex")).at(1);
        if (int duration = s.at("DurationIndex"))
            a.duration = lookup(data, "SpellDuration", duration).at(0);
        for (int i = 0; i < 3; ++i)
        {
            auto field = [&](char const* key) -> Json const& { return s.at(key + to_string(i+1)); };
            Effect& e = a.effects[i];
            e = {field("Effect"), field("EffectApplyAuraName"), field("EffectBasePoints"),
                 field("EffectBaseDice"), field("EffectDieSides"), field("EffectRealPointsPerLevel"),
                 field("EffectDicePerLevel")};
            if (e.perLevel)
                a.rank = actor.at("skills").at(to_string(lookup(data, "skillLines", id).get<int>())).get<int>() / 5;
            if (int radius = field("EffectRadiusIndex"))
                a.radius = lookup(data, "SpellRadius", radius).at(0);
            require(!e.type || (a.child && (e.type==SPELL_EFFECT_CHARGE || e.type==SPELL_EFFECT_TRIGGER_SPELL)) ||
                    e.type == SPELL_EFFECT_SCHOOL_DAMAGE || e.type == SPELL_EFFECT_HEAL ||
                    e.type == SPELL_EFFECT_INTERRUPT_CAST || e.type == SPELL_EFFECT_NORMALIZED_WEAPON_DMG ||
                    (e.type == SPELL_EFFECT_APPLY_AURA && (e.aura == SPELL_AURA_MOD_ROOT || e.aura == SPELL_AURA_MOD_STUN ||
                    e.aura == SPELL_AURA_MOD_HEALING_PCT || e.aura == SPELL_AURA_MOD_DECREASE_SPEED)),
                    "unsupported effect in " + to_string(id));
        }
        require(p.abilities.emplace(item ? -item : id, a).second, "duplicate action");
    };
    for (auto const& row : actor.at("gear"))
    {
        int entry = row.at("itemEntry");
        auto const& t = lookup(data, "items", entry);
        if (row.at("bag") == 0 && row.at("slot") < 19)
        {
            p.armor += t.at("armor").get<int>();
            if (row.at("slot") == 15)
            {
                p.delay = t.at("delay");
                p.low = t.at("dmg_min1");
                p.high = t.at("dmg_max1");
            }
        }
        else
            p.inventory[entry] += row.at("count").get<int>();
    }
    require(p.delay > 0 && p.health > 0, "missing weapon or health");
    for (int id : actor.at("actions")) add(id, 0);
    for (int id : actor.at("actions"))
        if (int child=p.abilities.at(id).child)
            add(child,0,true);
    for (int item : actor.at("items")) add(lookup(data, "items", item).at("spellid_1"), item);
    if (actor.contains("native") && actor.at("native").contains("item_spells") && actor.contains("reserveItems"))
        for (int item : actor.at("reserveItems")) add(lookup(data, "items", item).at("spellid_1"), item);
    p.normLow = p.low;
    p.normHigh = p.high;
    if (actor.contains("native"))
    {
        auto const& n = actor.at("native");
        require(n.at("guid") == p.guid && n.at("level") == p.level && n.at("class") == actor.at("class"),
                "native actor mismatch");
        p.health = n.at("hp");
        p.mana = n.at("mana");
        p.rage = n.at("rage");
        if (n.contains("manaRegen"))
        {
            auto const& info=n.at("manaRegen");
            auto& m=p.regen;
            m={info.at("max"),info.at("elapsed"),info.at("period"),info.at("interrupted"),
               info.at("normal"),info.at("casting"),info.at("rate")};
            require(p.powerType==0 && m.limit>=p.mana && m.period>=100 && m.elapsed>=0 && m.elapsed<m.period &&
                    m.interrupted>=0 && m.interrupted<=int(Combat::ManaUseWindowMs) &&
                    m.normal>=0 && m.casting>=0 && m.rate>=0,"invalid mana regeneration");
        }
        if (n.contains("regen"))
        {
            auto const& v=n.at("regen");
            auto& m=p.regen;
            m.period=v.at("period");
            m.elapsed=v.at("elapsed");
            m.peaceHp=v.at("peaceHp");
            m.combatHp=v.at("combatHp");
            m.rageLoss=v.at("rageLoss");
            require(m.period>=100 && m.period%100==0 && m.elapsed>=0 && m.elapsed<m.period &&
                    m.peaceHp>=0 && m.combatHp>=0 && m.rageLoss>=0,"invalid regeneration clock");
        }
        if (n.contains("rageRegen"))
        {
            auto const& info=n.at("rageRegen");
            auto& r=p.rageRegen;
            r={info.at("id"),info.at("remaining"),info.at("period"),info.at("amount")};
            auto const& passive=lookup(data,"spells",r.id);
            require(p.powerType==1 && r.period>0 && r.remaining>=0 &&
                    passive.at("EffectApplyAuraName1")==int(SPELL_AURA_MOD_POWER_REGEN) &&
                    passive.at("EffectMiscValue1")==p.powerType,"invalid rage regeneration");
        }
        p.armor = n.at("armor");
        p.speed = n.at("speed");
        p.delay = n.at("delay");
        p.low = n.at("min");
        p.high = n.at("max");
        p.normLow = n.at("normMin");
        p.normHigh = n.at("normMax");
        p.rageBonus = n.at("rageBonus");
        p.reach=n.value("reach",p.reach);
        if (n.contains("spline_sync_remaining"))
        {
            p.splineRemaining=n.at("spline_sync_remaining");
            require(p.splineRemaining>=0 && unsigned(p.splineRemaining)<=Movement::NativePositionDelayMs,
                    "invalid native position timer");
        }
        p.leeway=n.value("leeway",0.f);
        auto talentProc=[&](Json const& origin, char const* key, int expected) {
            TalentProc t;
            if (!origin.contains(key)) return t;
            auto const& proc=origin.at(key);
            t.talent=proc.at("talent");
            t.id=proc.at("spell");
            auto const& spell=lookup(data,"spells",t.id);
            t.duration=proc.at("duration");
            t.chance=proc.at("chance");
            t.cooldown=proc.value("cooldown",0);
            t.amount=proc.value("amount",0);
            t.flags=spell.at("ProcFlags");
            t.maxStacks=spell.at("StackAmount");
            t.school=spell.at("EffectMiscValue1");
            t.dr=proc.value("dr",0);
            t.resist=proc.value("resist",0u);
            require(t.id==expected && lookup(data,"spells",t.talent).at("EffectTriggerSpell1")==t.id &&
                    t.chance>=0 && t.chance<=100 && t.duration>0 && t.cooldown>=0 && t.resist<=10000,
                    "invalid talent proc");
            if (t.id==12579) require(t.maxStacks>0 && t.amount>0 && t.school!=0,"invalid stacking crit aura");
            if (t.id==12536) require(t.amount<=-100 && spell.at("ProcCharges")==1,"invalid free cast aura");
            if (t.id==12494) require(spell.at("EffectApplyAuraName1")==int(SPELL_AURA_MOD_ROOT),"invalid triggered root");
            return t;
        };
        if (n.contains("chill"))
        {
            auto const& v=n.at("chill");
            p.chillRoot=talentProc(v,"frostbite",12494);
            auto& c=p.chill;
            c={v.at("spell"),v.at("remaining"),v.at("duration"),v.at("slow"),
               v.at("delayChange"),v.at("resist"),v.at("swing"),v.at("melee")};
            auto const& armor=lookup(data,"spells",v.at("armor"));
            auto const& proc=lookup(data,"spells",c.id);
            require(armor.at("EffectTriggerSpell2")==c.id &&
                    proc.at("EffectApplyAuraName1")==int(SPELL_AURA_MOD_DECREASE_SPEED) &&
                    proc.at("EffectApplyAuraName2")==int(SPELL_AURA_MOD_MELEE_HASTE) &&
                    c.duration>0 && c.resist<=10000 && c.slow<0 && c.delayChange>0,"invalid armor proc");
        }
        p.x = n.at("position").at(0);
        p.y = n.at("position").at(1);
        p.z = n.at("position").at(2);
        unsigned form = n.at("form");
        p.initialForm = int(form);
        if (n.contains("shields"))
            for (auto const& q : n.at("shields"))
            {
                require(q.at("charges")==0 && q.at("passive")==false && q.at("remaining")>0 &&
                        q.at("capacity")>0, "unsupported charged or permanent absorb");
                p.shields.push_back({q.at("id"),q.at("capacity"),q.at("schools"),q.at("remaining")});
            }
        if (n.contains("controlProc"))
        {
            auto const& proc=n.at("controlProc");
            auto& periodic=p.onControl;
            periodic.id=proc.at("spell");
            require(Combat::SecondWindProc(proc.at("talent"))==unsigned(periodic.id),"invalid control proc");
            auto const& effect=lookup(data,"spells",periodic.id);
            periodic.duration=lookup(data,"SpellDuration",effect.at("DurationIndex")).at(0);
            periodic.interval=effect.at("EffectAmplitude1");
            require(periodic.interval>0 && periodic.interval==effect.at("EffectAmplitude2") &&
                    effect.at("EffectApplyAuraName1")==int(SPELL_AURA_PERIODIC_ENERGIZE) &&
                    effect.at("EffectMiscValue1")==p.powerType &&
                    effect.at("EffectApplyAuraName2")==int(SPELL_AURA_OBS_MOD_HEALTH),"unsupported control proc");
            auto fixed=[&](std::string const& line) {
                require(effect.at("EffectDieSides"+line)==1 && effect.at("EffectRealPointsPerLevel"+line)==0,
                        "nonconstant periodic effect");
                return effect.at("EffectBasePoints"+line).get<int>()+effect.at("EffectBaseDice"+line).get<int>();
            };
            periodic.rage=fixed("1");
            periodic.healthPct=fixed("2");
        }
        if (n.contains("critProc"))
        {
            auto const& proc=n.at("critProc");
            auto& periodic=p.onCrit;
            periodic.id=proc.at("spell");
            auto const& talent=lookup(data,"spells",proc.at("talent"));
            auto const& effect=lookup(data,"spells",periodic.id);
            periodic.duration=lookup(data,"SpellDuration",effect.at("DurationIndex")).at(0);
            periodic.interval=effect.at("EffectAmplitude1");
            require(talent.at("EffectTriggerSpell1")==periodic.id && periodic.interval>0 &&
                    periodic.duration>=periodic.interval && effect.at("EffectDieSides1")==1 &&
                    effect.at("EffectRealPointsPerLevel1")==0 &&
                    effect.at("EffectApplyAuraName1")==int(SPELL_AURA_OBS_MOD_HEALTH),"unsupported critical proc");
            periodic.healthPct=effect.at("EffectBasePoints1").get<int>()+effect.at("EffectBaseDice1").get<int>();
        }
        require(!p.stance || (form && form <= 32 && p.stance == (1u << (form-1))), "native stance mismatch");
        for (auto& entry : p.abilities)
        {
            auto& a = entry.second;
            if (a.item)
            {
                if (n.contains("items"))
                {
                    auto const& access=lookup(n,"items",a.item);
                    require(access.at("usable").get<bool>(), "native item unavailable");
                    if (!access.value("requires_item",true)) p.virtualItems.insert(a.item);
                }
                require(p.virtualItems.count(a.item) || p.inventory.count(a.item), "item not owned");
                if (!a.ground) continue;
            }
            auto const& skill = lookup(n, a.triggered ? "triggered" : a.item ? "item_spells" : "abilities", a.id);
            a.allowed = skill.value("allowed",a.allowed);
            a.controlProc = skill.value("triggers_control_proc",false);
            a.critProc = skill.value("triggers_crit_proc",false);
            a.blocksRegen = skill.value("blocks_regen",false);
            a.melee=skill.value("melee",false);
            a.winter=talentProc(skill,"winter",12579);
            a.clearcasting=talentProc(skill,"clearcasting",12536);
            a.frostbite=talentProc(skill,"frostbite",12494);
            a.unitRange=skill.contains("maxRange");
            if (a.unitRange) a.range=skill.at("maxRange");
            a.minRange=skill.value("minRange",0.f);
            if (a.child)
            {
                auto const& charge=skill.at("charge");
                a.chargeSpeed=charge.at("speed");
                a.offset=charge.at("offset");
                require(a.unitRange && a.minRange>a.offset && a.range>a.minRange && a.chargeSpeed>0 &&
                        charge.at("trigger")==a.child && a.speed==0 && skill.at("cast")==0,
                        "invalid native charge");
            }
            if (a.triggered)
                require(a.speed==0 && skill.at("cast")==0 && skill.at("cost")==0 &&
                        a.effects[0].aura==SPELL_AURA_MOD_STUN && a.effects[1].type==SPELL_EFFECT_SCHOOL_DAMAGE &&
                        !a.effects[2].type && skill.contains("direct"),"unsupported triggered effect");
            if (skill.contains("aura_values"))
                for (auto const& entry : skill.at("aura_values").items())
                {
                    auto& effect=a.effects.at(std::stoul(entry.key()));
                    effect.nativeSlow=entry.value();
                    require(effect.type==SPELL_EFFECT_APPLY_AURA && effect.aura==SPELL_AURA_MOD_DECREASE_SPEED &&
                            effect.nativeSlow<0 && (effect.sides==1 || effect.sides==0),"invalid native slow");
                }
            if (skill.contains("miss_rolls"))
                for (auto const& row : skill.at("miss_rolls"))
                {
                    Ability::Miss miss{row.at(0),row.at(1),row.at(2)};
                    require(miss.last && miss.reason && miss.refund>=0 && miss.refund<=a.cost &&
                            (a.missRolls.empty() || a.missRolls.back().last<miss.last),"invalid native hit die");
                    a.missRolls.push_back(miss);
                }
            a.dr = skill.value("dr",int(SPELL_AURA_MOD_ROOT));
            a.freezes = skill.value("freezes",false);
            a.cast = skill.at("cast");
            a.cost = skill.at("cost");
            a.duration = skill.at("duration");
            a.gcdTime = skill.at("gcd");
            if (!a.item)
            {
                a.cooldown = skill.at("cooldown");
                a.categoryTime = skill.at("category");
            }
            if (skill.contains("direct"))
            {
                for (auto const& line : skill.at("direct").items())
                {
                    auto& e = a.effects.at(std::stoul(line.key()));
                    e.first = line.value().at("first");
                    e.normalHits = line.value().at("values").get<std::vector<int>>();
                    require(!e.normalHits.empty(), "empty native hit table");
                    if (line.value().contains("frozen"))
                    {
                        e.frozenHits = line.value().at("frozen").get<std::vector<int>>();
                        require(e.frozenHits.size()==e.normalHits.size(), "incomplete frozen hit table");
                    }
                    if (line.value().contains("crit"))
                    {
                        e.crit=line.value().at("crit");
                        e.critFrozen=line.value().at("crit_frozen");
                        e.criticalHits=line.value().at("crit_values").get<std::vector<int>>();
                        if (!e.frozenHits.empty())
                            e.frozenCriticalHits=line.value().at("crit_frozen_values").get<std::vector<int>>();
                        require(e.crit<=10000 && e.critFrozen<=10000 && e.criticalHits.size()==e.normalHits.size()
                                && e.frozenCriticalHits.size()==e.frozenHits.size(), "invalid critical hit table");
                    }
                }
            }
        }
    }
    return p;
}

struct DR
{
    int DRGroup, stack = 0;
    unsigned hitTime, hitCount;
    DR(int group, unsigned time, unsigned count) : DRGroup(group), hitTime(time), hitCount(count) {}
};

struct Aura { int left, value, spell, total; bool freezes; int dr; unsigned flags; };
struct Actor
{
    Profile const& p;
    Profile const* active;
    int hp, mana, rage, swing = 0, finish = 0, lock = 0, school = 0;
    float x, y, z;
    float splineX, splineY, splineZ, destX=0, destY=0;
    bool moving=false, inCombat=false;
    float chargeSpeed=0;
    float launchX=0, launchY=0;
    int launchTime=0;
    std::uint32_t positionTimer=0;
    bool autoAttack=false;
    int chillEnd=0, chillSlow=0, swingChange=0;
    int freeEnd=0, freeReady=0, winterEnd=0, winterStacks=0;
    int freeDuration=0, winterDuration=0;
    std::uint32_t syncElapsed=0, combatCheck=0, combatTimer=0;
    int movedAt = -1, stanceIntent = -1;
    struct PeriodicTimer { int next=0, end=0; } controlHeal, critHeal;
    int regenElapsed, manaInterruptedUntil, rageNext, regeneratedHp=0, decayedRage=0;
    float aimX=0, aimY=0;
    Ability const* casting = nullptr;
    GCDMap gcd;
    CooldownContainer cds;
    std::map<int, Aura> auras;
    std::vector<DR> dr;
    std::map<int, int> items;
    std::vector<Profile::Shield> shields;
    explicit Actor(Profile const& src) : p(src), active(&src), hp(p.health), mana(p.mana), rage(p.rage),
        x(p.x), y(p.y), z(p.z), splineX(p.x), splineY(p.y), splineZ(p.z),
        positionTimer(std::uint32_t(std::max(0,p.splineRemaining))),
        regenElapsed(p.regen.elapsed), manaInterruptedUntil(p.regen.interrupted),
        rageNext(p.rageRegen.remaining), items(p.inventory), shields(p.shields) {}
    void publish(bool stop)
    {
        x=splineX; y=splineY; z=splineZ;
        if (stop) { moving=false; syncElapsed=0; chargeSpeed=0; }
    }
    void engage()
    {
        if (!inCombat) combatCheck=Combat::CombatCheckMs;
        inCombat=true;
        combatTimer=Combat::PvPCombatMs;
    }
    void updateCombat()
    {
        if (!inCombat) return;
        Combat::AdvanceCombatTimer(combatTimer,Tick);
        if (Combat::CombatCheckDue(combatCheck,Tick) && !combatTimer) inCombat=false;
    }
    bool frozen() const
    {
        auto root = auras.find(SPELL_AURA_MOD_ROOT);
        return root != auras.end() && root->second.freezes;
    }
    int modifier(int type) const { return auras.count(type) ? auras.at(type).value : 0; }
    float runSpeed() const
    {
        return p.speed*(100.f+std::min(chillSlow,modifier(SPELL_AURA_MOD_DECREASE_SPEED)))/100.f;
    }
};

struct Action { std::string op; int actor, key, threshold; };
struct Flight { int at, actor; Ability const* spell; float x,y; };

class Duel
{
    Simulation clock{Steady::time_point{Milliseconds{1}}, CalendarTime{Milliseconds{1700000000000LL}}};
    std::mt19937 rng;
    // Only --audit-draws can supply native variates. Every channel is FIFO.
    // Do not consume a different spell's draw or fall back to the training RNG.
    Json* inputs=nullptr;
    size_t consumed=0;
    Actor units[2];
    std::vector<Flight> flights;
    std::ostream* log;
    Json spellDamage;
    std::map<std::pair<int,int>,std::string> lastFailure;
    int time = 0;
    unsigned hits = 0;
    unsigned untracedSwings = 0;

    double draw(int actor, int spell, char const* kind, int index, int low, int high)
    {
        int source=units[actor].p.guid, target=units[1-actor].p.guid;
        for (auto it=inputs->begin(); it!=inputs->end(); ++it)
        {
            auto const& row=*it;
            require(row.is_array() && row.size()==8,"malformed draw");
            if (row[0]!=source || row[1]!=target || row[2]!=spell || row[3]!=kind || row[4]!=index)
                continue;
            double raw=row.at(7).get<double>();
            require(row[5]==low && row[6]==high && std::isfinite(raw) && low<=raw && raw<=high &&
                    (std::string(kind)=="break" || std::string(kind)=="proc" || raw==std::floor(raw)),
                    "native draw bounds mismatch for "+to_string(spell));
            inputs->erase(it);
            ++consumed;
            return raw;
        }
        throw std::runtime_error("missing "+std::string(kind)+" draw for "+to_string(spell)+" effect "+to_string(index));
    }

    void event(int who, char const* what, int id, int amount = 0)
    {
        if (!log) return;
        auto& a = units[who];
        *log << time << ',' << a.p.guid << ',' << what << ',' << id << ',' << amount << ','
             << a.hp << ',' << a.mana << ',' << a.rage << ',' << std::fixed << std::setprecision(4)
             << a.x << ',' << a.y << ',' << a.z << '\n';
    }

    float distance() const
    {
        return std::hypot(units[0].x-units[1].x, units[0].y-units[1].y);
    }

    float weapon(Actor const& a, bool normalized = false)
    {
        return Combat::RollWeapon(normalized ? a.active->normLow : a.active->low, normalized ? a.active->normHigh : a.active->high, [&](float lo, float hi) {
            return lo + (hi-lo) * float(rng() >> 8) / 16777216.f;
        });
    }

    void adjustSwing(Actor& target, int change)
    {
        target.swing=time+int(Combat::AdjustedSwingTimer(std::max(0,target.swing-time),change-target.swingChange));
        target.swingChange=change;
    }

    void frostbite(int actor, int spell, TalentProc const& t)
    {
        if (!t.id || !units[1-actor].hp) return;
        int raw=inputs ? int(draw(actor,spell,"target",t.talent,0,99)) :
            std::uniform_int_distribution<int>(0,99)(rng);
        if (raw>=t.chance) return;
        unsigned roll=inputs ? unsigned(draw(actor,t.id,"hit",0,1,10000)) :
            std::uniform_int_distribution<unsigned>(1,10000)(rng);
        if (roll<=t.resist) { event(1-actor,"resist",t.id); return; }
        Ability root{};
        root.id=t.id;
        root.duration=t.duration;
        root.dr=t.dr;
        root.freezes=true;
        root.controlProc=true;
        root.procFlags=t.flags;
        root.effects[0].type=SPELL_EFFECT_APPLY_AURA;
        root.effects[0].aura=SPELL_AURA_MOD_ROOT;
        apply(actor,root);
    }

    void chilled(int victim, bool swing)
    {
        auto const& c=units[victim].active->chill;
        auto& attacker=units[1-victim];
        if (!c.id || (c.remaining>=0 && time>=c.remaining) || !(swing ? c.swing : c.melee)
            || !attacker.hp || !units[victim].hp) return;
        unsigned roll=inputs ? unsigned(draw(victim,c.id,"hit",0,1,10000)) :
            std::uniform_int_distribution<unsigned>(1,10000)(rng);
        if (roll<=c.resist) { event(1-victim,"resist",c.id); return; }
        adjustSwing(attacker,c.delayChange);
        attacker.chillEnd=time+c.duration;
        attacker.chillSlow=c.slow;
        event(1-victim,"aura",c.id,c.duration);
        frostbite(victim,c.id,units[victim].active->chillRoot);
    }

    void damage(int i, int id, float raw, int school, bool critical=false, Ability const* spell=nullptr)
    {
        auto& a = units[i];
        auto& b = units[1-i];
        bool physical=(school&1)!=0;
        int amount = int(physical ? Combat::ArmorDamage(float(b.p.armor), float(a.p.level), raw) : raw);
        int absorbed=0;
        for (auto& shield : b.shields)
        {
            if (shield.remaining<=time || !shield.capacity || !(shield.schools&school) || !amount) continue;
            int used=Combat::SchoolAbsorb(amount,shield.capacity);
            shield.capacity-=used;
            amount-=used;
            absorbed+=used;
            event(1-i,"absorb",shield.id,used);
        }
        if (id && spellDamage.is_array())
            spellDamage.push_back({{"ms",time},{"source",a.p.guid},{"target",b.p.guid},
                                   {"spell",id},{"amount",amount},{"absorbed",absorbed},{"critical",critical}});
        b.hp = std::max(0, b.hp - amount);
        // CasterHitTargetWithSpell may be suppressed, while nonzero direct
        // damage can still enter combat independently via DealDamageAlive.
        if (!spell || (!spell->noThreat && (!spell->ignoreInitialThreat || amount)))
        {
            a.engage();
            b.engage();
        }
        ++hits;
        if (!id && a.p.powerType == 1)
            a.rage = std::min(1000, a.rage + int(10 * Combat::Rage(a.p.level, amount,
                unsigned(a.p.delay / 1000.f * 3.5f), true, a.p.rageBonus, false, 1.f)));
        if (b.p.powerType == 1)
            b.rage = std::min(1000, b.rage + int(10 * Combat::Rage(b.p.level, amount, 0, false, 0, false, 1.f)));
        event(1-i, "damage", id, amount);
        if (!id) chilled(1-i,true);
        auto root=b.auras.find(SPELL_AURA_MOD_ROOT);
        if (root!=b.auras.end() && amount>0 && root->second.spell!=id)
        {
            // ProcFlags from SpellMgr.h for the supported melee and magic direct hits.
            unsigned hitFlag=!id ? 0x8u : physical ? 0x20u : 0x20000u;
            if ((root->second.flags & (hitFlag | 0x100000u)) &&
                Combat::DamageBreakChance(b.p.level,amount)>(inputs ? draw(i,root->second.spell,"break",0,0,100) :
                    std::uniform_real_distribution<float>(0.f,100.f)(rng)))
            {
                event(1-i,"break",root->second.spell,amount);
                Combat::AuraStack(b.dr,root->second.dr,false,[&] { return time+1u; });
                b.auras.erase(root);
            }
        }
    }

    void apply(int i, Ability const& s)
    {
        auto& a = units[i];
        auto& b = units[1-i];
        for (size_t index=0;index<s.effects.size();++index)
        {
            auto const& e=s.effects[index];
            if (!e.type || !b.hp) continue;
            int value = int(Combat::RollEffect(float(e.base), e.dice, e.sides, e.perLevel, e.dicePerLevel,
                s.rank, s.maxLevel, s.baseLevel, s.spellLevel, false,
                [&](int lo, int hi) { return inputs ? int(draw(i,s.id,"effect",int(index),lo,hi)) :
                    lo + int(rng() % unsigned(hi-lo+1)); }));
            switch (e.type)
            {
                case SPELL_EFFECT_CHARGE:
                    Movement::OffsetPoint(b.x,b.y,s.offset,Movement::Bearing(b.x,b.y,a.x,a.y),a.destX,a.destY);
                    a.chargeSpeed=s.chargeSpeed;
                    a.launchTime=time;
                    a.launchX=a.splineX;
                    a.launchY=a.splineY;
                    // EffectCharge starts melee for this client-controlled hostile duel.
                    a.autoAttack=true;
                    a.moving=true;
                    a.syncElapsed=0;
                    event(i,"charge",s.id,s.child);
                    break;
                case SPELL_EFFECT_TRIGGER_SPELL:
                {
                    auto const& child=a.active->abilities.at(s.child);
                    event(i,"trigger",child.id,s.id);
                    if (landed(i,child)) apply(i,child);
                    break;
                }
                case SPELL_EFFECT_HEAL:
                    value = std::min(a.p.health-a.hp, value * (100+a.modifier(SPELL_AURA_MOD_HEALING_PCT))/100);
                    a.hp += value;
                    event(i, "heal", s.id, value);
                    break;
                case SPELL_EFFECT_SCHOOL_DAMAGE:
                {
                    bool frozen=b.frozen();
                    bool amplified=frozen && !e.frozenHits.empty();
                    // Match roll_chance_combat: a strict comparison against a 1..10000 roll.
                    unsigned chance=frozen ? e.critFrozen : e.crit;
                    if (chance && b.winterEnd>time && (s.winter.school & s.school))
                        chance=std::min(10000u,chance+unsigned(b.winterStacks*s.winter.amount*100));
                    bool critical=chance && chance>(inputs ? unsigned(draw(i,s.id,"crit",0,1,10000)) :
                        std::uniform_int_distribution<unsigned>(1,10000)(rng));
                    if (!e.normalHits.empty())
                    {
                        auto const& table=critical ? (amplified ? e.frozenCriticalHits : e.criticalHits)
                                                   : (amplified ? e.frozenHits : e.normalHits);
                        value=table.at(value-e.first);
                        if (amplified) event(i,"frozen_hit",s.id,value);
                        if (critical) event(i,"critical",s.id,value);
                    }
                    damage(i,s.id,float(value),s.school,critical,&s);
                    if (critical && s.critProc && b.hp && b.p.onCrit.id)
                    {
                        auto const& proc=b.p.onCrit;
                        b.critHeal={time+proc.interval,time+proc.duration};
                        event(1-i,"trigger",proc.id,s.id);
                    }
                    break;
                }
                case SPELL_EFFECT_NORMALIZED_WEAPON_DMG:
                    require(!inputs,"weapon roll tracing unavailable");
                    damage(i, s.id, weapon(a,true) + value, s.school,false,&s);
                    break;
                case SPELL_EFFECT_INTERRUPT_CAST:
                    if (b.casting)
                    {
                        b.school = b.casting->school;
                        b.lock = time + s.duration;
                        event(1-i, "interrupt", b.casting->id, s.duration);
                        b.casting = nullptr;
                    }
                    break;
                case SPELL_EFFECT_APPLY_AURA:
                {
                    int duration = s.duration;
                    if (e.nativeSlow) value=e.nativeSlow;
                    if (s.dr && (e.aura == SPELL_AURA_MOD_ROOT || e.aura == SPELL_AURA_MOD_STUN))
                    {
                        auto level = Combat::Level(b.dr, s.dr, true, [&](unsigned t) { return time+1u-t; });
                        duration = Combat::Diminish(std::min(duration, 10000), level);
                        if (!duration) { event(1-i, "immune", s.id); break; }
                        Combat::Increment(b.dr, s.dr, true, [&] { return time+1u; });
                        if (!b.auras.count(e.aura))
                            Combat::AuraStack(b.dr, s.dr, true, [&] { return time+1u; });
                    }
                    if (e.aura==SPELL_AURA_MOD_STUN) b.casting=nullptr;
                    if (e.aura==SPELL_AURA_MOD_ROOT || e.aura==SPELL_AURA_MOD_STUN) b.publish(true);
                    int group=(e.aura==SPELL_AURA_MOD_ROOT || e.aura==SPELL_AURA_MOD_STUN) ? s.dr : 0;
                    b.auras[e.aura] = {duration, value, s.id, duration, s.freezes, group, s.procFlags};
                    if (s.controlProc && b.p.onControl.id)
                    {
                        b.controlHeal={time+b.p.onControl.interval,time+b.p.onControl.duration};
                        event(1-i,"trigger",b.p.onControl.id,s.id);
                    }
                    event(1-i, "aura", s.id, duration);
                    break;
                }
            }
        }
        if (s.melee) chilled(1-i,false);
        if (!b.hp) return;
        auto triggers=[&](TalentProc const& t) {
            return t.chance>(inputs ? draw(i,s.id,"proc",t.talent,0,100) :
                std::uniform_real_distribution<double>(0.,100.)(rng));
        };
        if (s.clearcasting.id && time>=a.freeReady && triggers(s.clearcasting))
        {
            a.freeReady=time+s.clearcasting.cooldown;
            a.freeDuration=s.clearcasting.duration;
            a.freeEnd=time+a.freeDuration;
            event(i,"aura",s.clearcasting.id,a.freeDuration);
        }
        if (s.winter.id && triggers(s.winter))
        {
            b.winterDuration=s.winter.duration;
            b.winterStacks=std::min(s.winter.maxStacks,b.winterStacks+1);
            b.winterEnd=time+b.winterDuration;
            event(1-i,"stack",s.winter.id,b.winterStacks);
        }
        frostbite(i,s.id,s.frostbite);
    }

    void release(int i, Ability const& s)
    {
        auto& a = units[i];
        bool free=s.clearcasting.id && a.freeEnd>time && s.cost>0;
        if (free)
        {
            a.freeEnd=0;
            event(i,"consume",s.clearcasting.id,s.id);
        }
        else
        {
            if (s.cost) (s.power ? a.rage : a.mana) -= s.cost;
            if (s.cost>0 && s.blocksRegen) a.manaInterruptedUntil=time+int(Combat::ManaUseWindowMs);
        }
        if ((!s.item || s.ground) && !s.noThreat && !s.ignoreInitialThreat) a.engage();
        if (s.item && !a.p.virtualItems.count(s.item)) --a.items.at(s.item);
        if (s.cooldown || s.categoryTime)
            a.cds.AddCooldownWithCategoryRule(CalendarNow(), s.id, s.cooldown, s.category,
                s.categoryTime, s.item, false, s.global);
        event(i, "release", s.id, s.cooldown);
        if (s.categoryTime) event(i, "category", s.category, s.categoryTime);
        if (!landed(i,s)) return;
        if (s.speed > 0 && (!s.item || s.ground))
            flights.push_back({time + int(Combat::FlightMs(std::hypot(distance(), a.z-units[1-i].z), s.speed)), i, &s, a.aimX, a.aimY});
        else
            apply(i, s);
    }

    bool landed(int i, Ability const& s)
    {
        auto& a=units[i];
        if (!s.missRolls.empty())
        {
            unsigned roll=inputs ? unsigned(draw(i,s.id,"hit",0,1,10000)) :
                std::uniform_int_distribution<unsigned>(1,10000)(rng);
            for (auto const& miss : s.missRolls)
            {
                if (roll>miss.last) continue;
                (s.power ? a.rage : a.mana)+=miss.refund;
                event(i,"miss",s.id,miss.reason);
                if (miss.refund) event(i,"refund",s.id,miss.refund);
                return false;
            }
        }
        return true;
    }

    bool stepTo(int i, float x, float y)
    {
        auto& a = units[i];
        if (a.movedAt==time || a.casting || a.auras.count(SPELL_AURA_MOD_ROOT) || a.auras.count(SPELL_AURA_MOD_STUN)) return false;
        float speed = a.chargeSpeed ? a.chargeSpeed : a.runSpeed();
        // Native spell splines retain their launch velocity and segment origin.
        float fromX=a.chargeSpeed ? a.launchX : a.splineX;
        float fromY=a.chargeSpeed ? a.launchY : a.splineY;
        int elapsed=a.chargeSpeed ? time-a.launchTime : Tick;
        float length = std::hypot(x-fromX,y-fromY);
        if (length<0.001f || speed<=0) return false;
        int duration = Movement::SegmentEnd(1,length,1000.f/speed);
        float u = Movement::SegmentProgress(std::min(elapsed,duration),duration);
        float nx=Movement::LinearPoint(fromX,x,u), ny=Movement::LinearPoint(fromY,y,u);
        float nz=a.p.arena ? a.p.arena->height(nx,ny) : a.splineZ;
        if (!std::isfinite(nz) || std::abs(nz-a.splineZ)>=2.f ||
            (a.p.arena && !a.p.arena->visible(a.splineX,a.splineY,nx,ny))) return false;
        a.splineX=nx; a.splineY=ny; a.splineZ=nz; a.movedAt=time;
        bool arrived=duration<=elapsed;
        bool due=a.chargeSpeed ? !a.positionTimer : Movement::PlayerSyncDue(true,a.syncElapsed,Tick);
        if (due || arrived)
        {
            a.positionTimer=Movement::NativePositionDelayMs;
            a.publish(arrived);
        }
        event(i, "move", 0);
        return true;
    }

    void approach(int i)
    {
        auto& a=units[i]; auto& b=units[1-i];
        float d=std::hypot(a.splineX-b.x,a.splineY-b.y);
        // The server's reach check is strict. Aim half a yard inside its boundary.
        float desired=std::max(0.f,a.p.reach-0.5f);
        if (d<=desired+0.001f) return;
        float u=(d-desired)/d;
        stepTo(i,Movement::LinearPoint(a.splineX,b.x,u),Movement::LinearPoint(a.splineY,b.y,u));
    }

    std::string verdict;
    void act(Action const& cmd, bool explicitCast=false)
    {
        int i = cmd.actor;
        auto& a = units[i];
        auto& b = units[1-i];
        verdict = "busy";
        if ((a.casting && !explicitCast) || a.chargeSpeed || !a.hp || !b.hp || a.auras.count(SPELL_AURA_MOD_STUN)) return;
        if (cmd.op == "move")
        {
            auto floor=a.p.arena;
            float x,y;
            if (a.auras.count(SPELL_AURA_MOD_ROOT) ||
                (floor && !floor->visible(a.x,a.y,b.x,b.y)) ||
                !pvp_lab_native::DuelDestination(a.x,a.y,b.x,b.y,cmd.key,
                    floor ? floor->cx : a.x,floor ? floor->cy : a.y,x,y)) return;
            if (floor && (!std::isfinite(floor->height(x,y)) || std::abs(floor->height(x,y)-a.z)>=2.f)) return;
            a.destX=x; a.destY=y; a.moving=true;
            verdict = "move";
            return;
        }
        float d = distance();
        auto floor=a.p.arena;
        if (cmd.op=="stance" || cmd.op=="guard" || cmd.op=="counter_stance" || cmd.op=="charge_stance")
        {
            if (cmd.op=="charge_stance")
            {
                auto const& skill=a.p.variants.at(cmd.key).abilities.at(cmd.threshold);
                float range=std::hypot(d,a.z-b.z);
                if (!skill.allowed || range<skill.minRange || range>skill.range || a.rage<skill.cost ||
                    a.auras.count(SPELL_AURA_MOD_ROOT) || !floor || !floor->visible(a.x,a.y,b.x,b.y) ||
                    !Combat::Ready(a.cds,CalendarNow(),skill.id,skill.category)) return;
            }
            if (a.stanceIntent==time || (cmd.op=="guard" && a.hp*100>a.p.health*cmd.threshold)
                || (cmd.op=="counter_stance" && (!b.casting || d>cmd.threshold))) return;
            a.stanceIntent=time;
            auto const& change=a.p.changes.at(cmd.key);
            auto now=CalendarNow();
            if (a.active->initialForm==change.form ||
                !Combat::Ready(a.cds,now,cmd.key,change.category)) return;
            int before=a.rage;
            a.rage=std::min(before,a.p.retention.at(a.active->initialForm));
            a.active=&a.p.variants.at(cmd.key);
            b.active=&b.p.variants.at(cmd.key);
            a.cds.AddCooldownWithCategoryRule(now,cmd.key,0,change.category,change.duration,0,false,change.global);
            event(i,"stance",cmd.key,before);
            event(i,"category",change.category,change.duration);
            return;
        }
        if (cmd.op=="cover")
        {
            if (!floor || floor->blocked.empty() || !b.casting || !floor->visible(a.x,a.y,b.x,b.y)) return;
            int source=floor->closest(b.x,b.y), dest=-1;
            float best=INFINITY;
            for (auto const& pair : floor->blocked)
            {
                if (pair.first!=source) continue;
                auto const& n=floor->nodes.at(pair.second);
                float length=std::hypot(a.x-n[0],a.y-n[1]);
                if (length<best && floor->visible(a.x,a.y,n[0],n[1])) { best=length; dest=pair.second; }
            }
            if (dest>=0) stepTo(i,floor->nodes[dest][0],floor->nodes[dest][1]);
            return;
        }
        if (cmd.op=="kite")
        {
            if (!floor || d>=cmd.threshold) return;
            for (unsigned move : {3u,4u,5u})
            {
                float x,y;
                if (pvp_lab_native::DuelDestination(a.splineX,a.splineY,b.x,b.y,move,floor->cx,floor->cy,x,y)
                    && std::isfinite(floor->height(x,y)) && stepTo(i,x,y)) break;
            }
            return;
        }
        if (cmd.op == "chase" || cmd.op == "chase_if_empty")
        {
            if (cmd.op == "chase_if_empty")
                for (auto const& entry : a.p.abilities)
                    if (!entry.second.item && !entry.second.triggered && !entry.second.power && entry.second.cost <= a.mana) return;
            approach(i);
            return;
        }
        auto running=[&](Actor const& u) { return u.moving || (u.movedAt>=0 && time-u.movedAt<=Tick); };
        float leeway=running(a) && running(b) ? a.p.leeway : 0.f;
        if (cmd.op == "swing")
        {
            if (time >= a.swing && Combat::WithinMeleeReach(a.x-b.x,a.y-b.y,a.z-b.z,a.p.reach+leeway)
                && (!floor || floor->visible(a.x,a.y,b.x,b.y)))
            {
                ++untracedSwings;
                damage(i, 0, weapon(a), 1);
                a.swing = time + a.p.delay + a.swingChange;
            }
            return;
        }
        auto const& s = a.active->abilities.at(cmd.key);
        require(!s.triggered,"trigger is not an action");
        if (s.cast>0 && a.movedAt==time) return;
        if (cmd.op=="frozen" && !b.frozen()) return;
        if (cmd.op=="control" && b.auras.count(SPELL_AURA_MOD_ROOT)) return;
        if (cmd.op=="snare" && b.auras.count(SPELL_AURA_MOD_DECREASE_SPEED)) return;
        if (cmd.op=="ranged" && d<cmd.threshold) return;
        if (s.ground && (d>cmd.threshold || b.auras.count(SPELL_AURA_MOD_ROOT) ||
            b.auras.count(SPELL_AURA_MOD_STUN))) return;
        if (cmd.op == "interrupt" && !b.casting) return;
        if (s.item && ((!a.p.virtualItems.count(s.item) && !a.items.at(s.item)) ||
            (!s.ground && a.hp*100 > a.p.health*cmd.threshold))) return;
        auto reject = [&](char const* reason)
        {
            verdict = reason;
            if (!log) return;
            auto& last = lastFailure[{i,s.id}];
            if (last != reason) event(i, reason, s.id);
            last = reason;
        };
        if (!s.allowed) return reject("stance_denied");
        if (s.child && a.auras.count(SPELL_AURA_MOD_ROOT)) return reject("rooted");
        if (s.child && !floor) return reject("missing_floor");
        if (s.child) require(a.p.splineRemaining>=0,"charge requires native position timer");
        if (s.unitRange)
        {
            if (s.minRange && Combat::WithinMeleeReach(a.x-b.x,a.y-b.y,a.z-b.z,s.minRange)) return reject("too_close");
            if (std::hypot(d,a.z-b.z)>s.range+leeway) return reject("range");
        }
        else if ((!s.item || s.ground) && d > std::max(s.range, s.radius)+0.001f) return reject("range");
        if ((!s.item || s.ground) && floor && !floor->visible(a.x,a.y,b.x,b.y)) return reject("los");
        if (!(s.clearcasting.id && a.freeEnd>time) && s.cost > (s.power ? a.rage : a.mana)) return reject("power");
        if (a.lock > time && (a.school & s.school)) return reject("locked");
        auto now = CalendarNow();
        if (Combat::HasGCD(a.gcd, s.gcd)) return reject("on_gcd");
        if (!a.cds.IsGlobalCooldownExpired(now) ||
            !Combat::Ready(a.cds, now, s.id, s.category, s.item != 0, s.item)) return reject("cooldown");
        if (log) lastFailure.erase({i,s.id});
        verdict = "ok";
        // The oracle issues Unit::CastSpell with cast_count=0. Only a successful
        // replacement interrupts the old generic spell in SetCurrentCastedSpell.
        // The priority list still waits for completion unless explicitly scripted.
        if (a.casting)
        {
            event(i,"replace",a.casting->id,s.id);
            a.casting=nullptr;
        }
        Combat::StartGCD(a.gcd, s.gcd, s.gcdTime);
        event(i, "cast", s.id, s.cast);
        if (s.gcdTime) event(i, "gcd", s.gcd, s.gcdTime);
        if (s.cast > 0)
        {
            if (s.ground) { a.aimX=b.x; a.aimY=b.y; }
            a.casting = &s;
            a.finish = time + s.cast;
        }
        else release(i, s);
    }

    void regenerate(int i)
    {
        auto& a=units[i];
        if (!a.hp) return;
        auto const& m=a.p.regen;
        if (m.period && time && (a.regenElapsed+=Tick)>=m.period)
        {
            // Player::Update carries the remainder below 100 ms across regeneration ticks.
            int elapsed=a.regenElapsed/100*100;
            a.regenElapsed-=elapsed;
            int health=std::min(a.p.health-a.hp,a.inCombat ? m.combatHp : m.peaceHp);
            if (health)
            {
                a.hp+=health;
                a.regeneratedHp+=health;
                event(i,"health_regen",0,health);
            }
            if (!a.inCombat && a.rage && m.rageLoss)
            {
                int loss=std::min(a.rage,m.rageLoss);
                a.rage-=loss;
                a.decayedRage+=loss;
                event(i,"rage_decay",0,loss);
            }
            if (m.limit)
            {
                bool interrupted=Combat::RecentManaUse(std::max(0,a.manaInterruptedUntil-time));
                int amount=int(Combat::ManaRegeneration(interrupted ? m.casting : m.normal,m.rate,elapsed));
                amount=std::min(m.limit-a.mana,amount);
                a.mana+=amount;
                if (amount) event(i,"mana_regen",0,amount);
            }
        }
        auto const& r=a.p.rageRegen;
        if (r.period && time>=a.rageNext)
        {
            a.rageNext+=r.period;
            if (!a.inCombat) return;
            int amount=std::min(1000-a.rage,Combat::AngerManagementTick(r.amount));
            a.rage+=amount;
            if (amount) event(i,"rage_regen",r.id,amount);
        }
    }

    Json sample(Actor const& a) const
    {
        Json result = {{"hp",a.hp},{"power",a.p.powerType ? a.rage : a.mana},
                       {"xy",{a.x,a.y}},{"spline_xy",{a.splineX,a.splineY}},{"combat",a.inCombat},
                       {"cast",a.casting ? a.casting->id : 0}};
        for (auto const& pair : a.auras)
        {
            auto const& aura = pair.second;
            result["aura"][to_string(aura.spell)] = {aura.left, aura.total};
        }
        result["run_speed"]=a.runSpeed();
        result["regenerated_hp"]=a.regeneratedHp;
        result["decayed_rage"]=a.decayedRage;
        result["swing_ms"]=a.p.delay+a.swingChange;
        if (a.freeEnd>time)
        {
            result["aura"]["12536"]={a.freeEnd-time,a.freeDuration};
            result["stacks"]["12536"]=1;
        }
        if (a.winterEnd>time)
        {
            result["aura"]["12579"]={a.winterEnd-time,a.winterDuration};
            result["stacks"]["12579"]=a.winterStacks;
        }
        if (a.chillEnd>time)
        {
            auto const& c=units[&a==&units[0] ? 1 : 0].p.chill;
            result["aura"][to_string(c.id)]={a.chillEnd-time,c.duration};
        }
        if (a.controlHeal.end>time)
            result["aura"][to_string(a.p.onControl.id)]={a.controlHeal.end-time,a.p.onControl.duration};
        if (a.critHeal.end>time)
            result["aura"][to_string(a.p.onCrit.id)]={a.critHeal.end-time,a.p.onCrit.duration};
        auto remaining = [now = CalendarNow()](CooldownTimePoint expiry) -> std::uint32_t {
            // Category-only entries use the epoch for the absent spell timer.
            // Compare before narrowing, as in WorldObject::GetCooldownRemainingMs.
            if (expiry <= now) return 0;
            return std::uint32_t(std::min<std::int64_t>((expiry - now).count(), UINT32_MAX));
        };
        for (auto const& entry : a.p.abilities)
        {
            auto const& s = entry.second;
            if (s.item || s.triggered) continue;
            auto cd = a.cds.FindBySpellId(s.id);
            auto cat = a.cds.FindByCategory(s.category);
            auto g = a.gcd.find(s.gcd);
            CooldownTimePoint end;
            auto spell = cd != a.cds.end() && cd->second->GetSpellCDExpireTime(end) ? remaining(end) : 0u;
            auto category = cat != a.cds.end() && cat->second->GetCatCDExpireTime(end) ? remaining(end) : 0u;
            int gcd = g == a.gcd.end() ? 0 : int(std::chrono::duration_cast<Milliseconds>(g->second-SteadyNow()).count());
            bool permanent = (cd != a.cds.end() && cd->second->IsPermanent()) ||
                             (cat != a.cds.end() && cat->second->IsPermanent());
            if (spell || category || gcd || permanent)
                result["cd"][to_string(s.id)] = {spell,category,gcd,permanent};
        }
        return result;
    }

public:
    Duel(Profile const* profiles, unsigned seed, std::ostream* trace)
        : rng(seed), units{Actor(profiles[0]), Actor(profiles[1])}, log(trace) {}

    Json run(std::vector<Action> const& script, Json const* timeline = nullptr, Json* diagnosticInputs = nullptr)
    {
        require(!diagnosticInputs || (timeline && script.empty() && diagnosticInputs->is_array() &&
                !diagnosticInputs->empty() && diagnosticInputs->size()<=512),"invalid diagnostic input");
        inputs=diagnosticInputs;
        event(0, "start", 0);
        event(1, "start", 0);
        Json report;
        if (timeline) spellDamage = Json::array();
        size_t next = 0;
        int limit = timeline ? timeline->back().at(0).get<int>() + 3500 : 180000;
        for (; time <= limit; time += Tick)
        {
            for (int i : {0, 1})
            {
                auto& a = units[i];
                Combat::UpdateGCD(a.gcd);
                a.cds.Update(CalendarNow());
                bool inCombat=a.inCombat;
                a.updateCombat();
                // HandleExitCombat -> CombatStop stops both the victim's attack
                // and all attacks against it in this two-player scene.
                if (inCombat && !a.inCombat)
                    units[0].autoAttack=units[1].autoAttack=false;
                // GroundBotMaySettle advances the idle timer except while casting.
                // Ordinary routes publish separately via PlayerMovementSyncDue.
                if (time && !a.casting)
                {
                    Combat::AdvanceCombatTimer(a.positionTimer,Tick);
                    if (!a.positionTimer && !a.moving && a.movedAt!=time-Tick)
                        a.positionTimer=Movement::NativePositionDelayMs;
                }
                if (a.winterEnd && a.winterEnd<=time)
                {
                    a.winterEnd=0;
                    a.winterStacks=0;
                    event(i,"expire",12579);
                }
                if (a.freeEnd && a.freeEnd<=time)
                {
                    a.freeEnd=0;
                    event(i,"expire",12536);
                }
                if (a.chillEnd && a.chillEnd<=time)
                {
                    a.chillEnd=0;
                    a.chillSlow=0;
                    adjustSwing(a,0);
                    event(i,"expire",units[1-i].p.chill.id);
                }
                regenerate(i);
                auto tickPeriodic=[&](Actor::PeriodicTimer& timer, Profile::Periodic const& proc) {
                    if (!a.hp || !timer.next || time<timer.next || timer.next>timer.end) return;
                    a.rage=std::min(1000,a.rage+proc.rage);
                    int amount=Combat::PeriodicHealthPercent(a.p.health,proc.healthPct);
                    amount=std::min(a.p.health-a.hp,amount*(100+a.modifier(SPELL_AURA_MOD_HEALING_PCT))/100);
                    a.hp+=amount;
                    event(i,"periodic_heal",proc.id,amount);
                    timer.next+=proc.interval;
                };
                tickPeriodic(a.controlHeal,a.p.onControl);
                tickPeriodic(a.critHeal,a.p.onCrit);
                for (auto it = a.auras.begin(); it != a.auras.end(); )
                {
                    Combat::TickAura(it->second.left, Tick);
                    if (it->second.left) { ++it; continue; }
                    if (it->second.dr) Combat::AuraStack(a.dr, it->second.dr, false, [&] { return time+1u; });
                    event(i, "expire", it->second.spell);
                    it = a.auras.erase(it);
                }
                if (a.casting && time >= a.finish && units[0].hp && units[1].hp)
                {
                    auto const& b=units[1-i];
                    auto floor=a.p.arena;
                    if (floor && !floor->visible(a.x,a.y,a.casting->ground?a.aimX:b.x,a.casting->ground?a.aimY:b.y))
                        event(i,"los",a.casting->id);
                    else release(i, *a.casting);
                    a.casting = nullptr;
                }
            }
            for (auto it = flights.begin(); it != flights.end(); )
            {
                if (it->at > time) { ++it; continue; }
                if (units[0].hp && units[1].hp)
                {
                    auto& b=units[1-it->actor];
                    auto const& s=*it->spell;
                    if (s.ground && std::hypot(b.x-it->x,b.y-it->y)>s.radius)
                        event(it->actor,"miss_ground",s.id);
                    else apply(it->actor,units[it->actor].active->abilities.at(s.item ? -s.item : s.id));
                }
                it = flights.erase(it);
            }
            for (int i : {0,1})
            {
                auto& a=units[i];
                if (a.moving && (timeline || a.chargeSpeed) && !stepTo(i,a.destX,a.destY)) a.publish(true);
                if (a.autoAttack) act({"swing",i,0,0});
            }
            if (timeline)
            {
                if (next < timeline->size() && timeline->at(next).at(0) == time)
                {
                    auto const& row = timeline->at(next++);
                    int actor = row.at(1), id = row.at(2);
                    require(actor == 0 || actor == 1, "bad timeline actor");
                    require(row.size()==3 || (row.size()==4 && !id && row[3]>=2 && row[3]<=5),"invalid movement command");
                    int key=id ? id : row.size()==4 ? row[3].get<int>() : 2;
                    act({id ? "cast" : "move",actor,key,0},id!=0);
                    report["casts"].push_back(Json{{"ms",time},{"command",row},{"verdict",verdict}});
                }
                report["samples"].push_back(Json{{"ms",time},{"units",{sample(units[0]),sample(units[1])}}});
            }
            else
            {
                for (auto const& cmd : script) act(cmd);
                for (auto& a : units)
                    if (a.movedAt!=time && a.syncElapsed) a.publish(true);
            }
            if (!units[0].hp || !units[1].hp || time == limit) break;
            clock.Advance(Milliseconds{Tick});
        }
        if (timeline)
        {
            require(next == timeline->size(), "incomplete timeline");
            report["spell_damage"] = std::move(spellDamage);
            report["untraced_swings"]=untracedSwings;
            report["damage_complete"] = true;
            if (inputs)
            {
                if (!inputs->empty()) throw std::runtime_error("unconsumed draw "+inputs->front().dump());
                report["draws_consumed"]=consumed;
                report["mode"]="diagnostic-only";
            }
            return report;
        }
        return {{"ms",time},{"hits",hits},{"hp",{units[0].hp,units[1].hp}},
                {"winner_guid",units[0].hp && units[1].hp ? 0 : units[units[0].hp ? 0 : 1].p.guid}};
    }
};

int main(int argc, char** argv) try
{
    require(argc == 5 || argc == 6, "pvp_duel snapshot.json scenario.json rounds seed [first.csv]");
    auto data = read(argv[1]);
    auto scenario = read(argv[2]);
    bool audit = std::string(argv[3]) == "--audit-draws";
    bool replay = audit || std::string(argv[3]) == "--replay";
    int rounds = replay ? 1 : std::stoi(argv[3]);
    unsigned seed = audit ? 0 : unsigned(std::stoul(argv[4]));
    require(rounds > 0 && data.at("version") == 1 && data.at("actors").size() == 2, "invalid fixture");
    auto const& actors = data.at("actors");
    Profile profiles[] = {profile(data, actors.at(0)), profile(data, actors.at(1))};
    if (data.contains("forms"))
        for (int i : {0,1})
        {
            if (!actors[i].contains("stanceOptions")) continue;
            auto& p=profiles[i];
            for (int id : actors[i].at("stanceOptions"))
            {
                auto const& v=lookup(data,"forms",id);
                auto const& s=lookup(data,"spells",id);
                int cat=s.at("Category");
                require(v.at("self").at("form")==s.at("EffectMiscValue1") && cat && v.at("cooldown")>0,
                        "unverified stance");
                p.changes[id]={cat,v.at("cooldown"),s.at("EffectMiscValue1"),
                    (lookup(data,"SpellCategory",cat).at(0).get<int>() & 2)!=0};
                p.retention[v.at("from").get<int>()]=v.at("retained");
                auto self=actors[i],other=actors[1-i];
                self["native"]=v.at("self"); self["stanceSpell"]=id;
                other["native"]=v.at("opponent");
                p.variants.emplace(id,profile(data,self));
                profiles[1-i].variants.emplace(id,profile(data,other));
            }
        }
    std::unique_ptr<Arena> arena;
    if (data.contains("floor"))
    {
        arena=std::make_unique<Arena>(data.at("floor"));
        for (auto& p : profiles)
        {
            require(std::isfinite(arena->height(p.x,p.y)), "invalid arena spawn");
            p.arena=arena.get();
        }
    }
    if (replay)
    {
        require(argc == 6 && !scenario.at("timeline").empty(), "need timeline and output");
        Duel duel(profiles,seed,nullptr);
        auto draws = audit ? read(argv[4]) : Json();
        auto report = duel.run({},&scenario.at("timeline"),audit ? &draws : nullptr);
        std::ofstream file(argv[5]);
        file << report.dump() << '\n';
        file.close();
        require(bool(file), "cannot save replay");
        return 0;
    }
    for (int i : {0,1})
        for (auto const& field : scenario.at("actors").at(i).items())
            require(actors.at(i).at(field.key()) == field.value(), "scenario snapshot mismatch");
    std::vector<Action> script;
    for (auto const& row : scenario.at("script"))
    {
        Action cmd{row.at(0), row.at(1), 0, 0};
        require(cmd.actor == 0 || cmd.actor == 1, "invalid actor");
        if (cmd.op == "cast" || cmd.op == "interrupt" || cmd.op == "control" || cmd.op == "frozen" ||
            cmd.op=="snare" || cmd.op=="ranged" || cmd.op=="guard" || cmd.op=="stance" || cmd.op=="counter_stance" ||
            cmd.op=="charge_stance")
        {
            cmd.key=row.at(2);
            if (row.size()>3) cmd.threshold=row.at(3);
            require(profiles[cmd.actor].abilities.count(cmd.key) || profiles[cmd.actor].changes.count(cmd.key),
                    "unavailable spell or stance");
            if (cmd.op=="charge_stance")
                require(profiles[cmd.actor].changes.count(cmd.key) &&
                        profiles[cmd.actor].abilities.at(cmd.threshold).child, "invalid charge stance");
        }
        else if (cmd.op=="kite")
        {
            cmd.threshold=row.at(2);
            require(arena && cmd.threshold>0 && cmd.threshold<=40, "invalid kite range or missing floor");
        }
        else if (cmd.op == "heal" || cmd.op=="throw")
        {
            cmd.key = -row.at(2).get<int>();
            cmd.threshold = row.at(3);
            require(profiles[cmd.actor].abilities.at(cmd.key).ground==(cmd.op=="throw"),"invalid item target");
        }
        else require(cmd.op == "swing" || cmd.op == "chase" || cmd.op == "chase_if_empty" || cmd.op=="cover", "invalid command");
        script.push_back(cmd);
    }
    std::ofstream trace;
    if (argc == 6)
    {
        trace.open(argv[5]);
        require(bool(trace), "trace open failed");
        trace << "ms,guid,event,id,value,hp,mana,rage,x,y,z\n";
    }
    std::vector<Json> results;
    auto start = Steady::now();
    int completed = 0;
    for (int i = 0; i < rounds; ++i)
    {
        Duel duel(profiles, seed + i, !i && argc == 6 ? &trace : nullptr);
        auto result = duel.run(script);
        result["seed"] = seed + i;
        if (result.at("winner_guid") != 0) ++completed;
        results.push_back(result);
    }
    double elapsed = std::chrono::duration<double>(Steady::now()-start).count();
    for (auto const& row : results) std::cout << row.dump() << '\n';
    std::cout << Json{{"mode","subset-unvalidated"},{"completed",completed},{"rounds",rounds},
                      {"seconds",elapsed},{"completed_per_second",completed/elapsed}}.dump() << '\n';
    return completed == rounds ? 0 : 2;
}
catch (std::exception const& e)
{
    std::cerr << e.what() << '\n';
    return 1;
}
