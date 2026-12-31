// Standalone subset. See PVP_LAB.md for the boundary of the model.
#include "Spells/CombatCooldowns.h"
#include "Spells/CombatMath.h"
#include "Spells/CombatProjectile.h"
#include "Spells/CombatRage.h"
#include "Spells/SpellEffectDefines.h"
#include "Spells/SpellAuraDefines.h"
#include "json/json.hpp"
#include <array>
#include <cmath>
#include <fstream>
#include <iostream>
#include <iomanip>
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
    std::vector<int> normalHits;
};

struct Ability
{
    int id, item, category, cooldown, categoryTime, gcd, gcdTime, cast, duration, school;
    int power, cost, rank, maxLevel, baseLevel, spellLevel;
    float range, radius, speed;
    bool global;
    std::array<Effect, 3> effects;
};

struct Profile
{
    int guid, health, powerType, mana, rage, armor = 0, delay = 0;
    unsigned level, stance = 0;
    float x, y, z, low = 0, high = 0;
    float normLow = 0, normHigh = 0, speed = 7.f;
    int rageBonus = 0;
    std::map<int, Ability> abilities;
    std::map<int, int> inventory;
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
    auto add = [&](int id, int item)
    {
        auto const& s = lookup(data, "spells", id);
        Ability a{};
        a.id = id;
        a.item = item;
        a.cooldown = s.at("RecoveryTime");
        a.category = s.at("Category");
        a.categoryTime = s.at("CategoryRecoveryTime");
        a.gcd = s.at("StartRecoveryCategory");
        a.gcdTime = s.at("StartRecoveryTime");
        a.power = s.at("PowerType");
        a.cost = s.at("ManaCost");
        a.school = s.at("SchoolMask");
        a.speed = s.at("Speed");
        a.spellLevel = s.at("SpellLevel");
        a.maxLevel = s.at("MaxLevel");
        a.baseLevel = s.at("BaseLevel");
        unsigned forms = s.at("Stances");
        require(!forms || (forms & p.stance), "stance mismatch");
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
            require(!e.type || e.type == SPELL_EFFECT_SCHOOL_DAMAGE || e.type == SPELL_EFFECT_HEAL ||
                    e.type == SPELL_EFFECT_INTERRUPT_CAST || e.type == SPELL_EFFECT_NORMALIZED_WEAPON_DMG ||
                    (e.type == SPELL_EFFECT_APPLY_AURA && (e.aura == SPELL_AURA_MOD_ROOT ||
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
    for (int item : actor.at("items")) add(lookup(data, "items", item).at("spellid_1"), item);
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
        p.armor = n.at("armor");
        p.speed = n.at("speed");
        p.delay = n.at("delay");
        p.low = n.at("min");
        p.high = n.at("max");
        p.normLow = n.at("normMin");
        p.normHigh = n.at("normMax");
        p.rageBonus = n.at("rageBonus");
        p.x = n.at("position").at(0);
        p.y = n.at("position").at(1);
        p.z = n.at("position").at(2);
        unsigned form = n.at("form");
        require(!p.stance || (form && form <= 32 && p.stance == (1u << (form-1))), "native stance mismatch");
        for (auto& entry : p.abilities)
        {
            auto& a = entry.second;
            if (a.item) continue;
            auto const& skill = lookup(n, "abilities", a.id);
            a.cast = skill.at("cast");
            a.cost = skill.at("cost");
            a.duration = skill.at("duration");
            a.gcdTime = skill.at("gcd");
            a.cooldown = skill.at("cooldown");
            a.categoryTime = skill.at("category");
            if (skill.contains("direct"))
            {
                for (auto const& line : skill.at("direct").items())
                {
                    auto& e = a.effects.at(std::stoul(line.key()));
                    e.first = line.value().at("first");
                    e.normalHits = line.value().at("values").get<std::vector<int>>();
                    require(!e.normalHits.empty(), "empty native hit table");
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

struct Aura { int left, value, spell, total; };
struct Actor
{
    Profile const& p;
    int hp, mana, rage, swing = 0, finish = 0, lock = 0, school = 0;
    float x, y, forward = 0;
    Ability const* casting = nullptr;
    GCDMap gcd;
    CooldownContainer cds;
    std::map<int, Aura> auras;
    std::vector<DR> dr;
    std::map<int, int> items;
    explicit Actor(Profile const& src) : p(src), hp(p.health), mana(p.mana), rage(p.rage),
        x(p.x), y(p.y), items(p.inventory) {}
    int modifier(int type) const { return auras.count(type) ? auras.at(type).value : 0; }
};

struct Action { std::string op; int actor, key, threshold; };
struct Flight { int at, actor; Ability const* spell; };

class Duel
{
    Simulation clock{Steady::time_point{Milliseconds{1}}, CalendarTime{Milliseconds{1700000000000LL}}};
    std::mt19937 rng;
    Actor units[2];
    std::vector<Flight> flights;
    std::ostream* log;
    std::map<std::pair<int,int>,std::string> lastFailure;
    int time = 0;
    unsigned hits = 0;

    void event(int who, char const* what, int id, int amount = 0)
    {
        if (!log) return;
        auto& a = units[who];
        *log << time << ',' << a.p.guid << ',' << what << ',' << id << ',' << amount << ','
             << a.hp << ',' << a.mana << ',' << a.rage << ',' << std::fixed << std::setprecision(4)
             << a.x << ',' << a.y << ',' << a.p.z << '\n';
    }

    float distance() const
    {
        return std::hypot(units[0].x-units[1].x, units[0].y-units[1].y);
    }

    float weapon(Actor const& a, bool normalized = false)
    {
        return Combat::RollWeapon(normalized ? a.p.normLow : a.p.low, normalized ? a.p.normHigh : a.p.high, [&](float lo, float hi) {
            return lo + (hi-lo) * float(rng() >> 8) / 16777216.f;
        });
    }

    void damage(int i, int id, float raw, bool physical)
    {
        auto& a = units[i];
        auto& b = units[1-i];
        int amount = int(physical ? Combat::ArmorDamage(float(b.p.armor), float(a.p.level), raw) : raw);
        b.hp = std::max(0, b.hp - amount);
        ++hits;
        if (!id && a.p.powerType == 1)
            a.rage = std::min(1000, a.rage + int(10 * Combat::Rage(a.p.level, amount,
                unsigned(a.p.delay / 1000.f * 3.5f), true, a.p.rageBonus, false, 1.f)));
        if (b.p.powerType == 1)
            b.rage = std::min(1000, b.rage + int(10 * Combat::Rage(b.p.level, amount, 0, false, 0, false, 1.f)));
        event(1-i, "damage", id, amount);
    }

    void apply(int i, Ability const& s)
    {
        auto& a = units[i];
        auto& b = units[1-i];
        for (auto const& e : s.effects)
        {
            if (!e.type || !b.hp) continue;
            int value = int(Combat::RollEffect(float(e.base), e.dice, e.sides, e.perLevel, e.dicePerLevel,
                s.rank, s.maxLevel, s.baseLevel, s.spellLevel, false,
                [&](int lo, int hi) { return lo + int(rng() % unsigned(hi-lo+1)); }));
            switch (e.type)
            {
                case SPELL_EFFECT_HEAL:
                    value = std::min(a.p.health-a.hp, value * (100+a.modifier(SPELL_AURA_MOD_HEALING_PCT))/100);
                    a.hp += value;
                    event(i, "heal", s.id, value);
                    break;
                case SPELL_EFFECT_SCHOOL_DAMAGE:
                    if (!e.normalHits.empty())
                        value = e.normalHits.at(value - e.first);
                    damage(i, s.id, float(value), s.school == 1);
                    break;
                case SPELL_EFFECT_NORMALIZED_WEAPON_DMG:
                    damage(i, s.id, weapon(a,true) + value, true);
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
                    if (e.aura == SPELL_AURA_MOD_ROOT)
                    {
                        auto level = Combat::Level(b.dr, e.aura, true, [&](unsigned t) { return time+1u-t; });
                        duration = Combat::Diminish(std::min(duration, 10000), level);
                        if (!duration) { event(1-i, "immune", s.id); break; }
                        Combat::Increment(b.dr, e.aura, true, [&] { return time+1u; });
                        if (!b.auras.count(e.aura))
                            Combat::AuraStack(b.dr, e.aura, true, [&] { return time+1u; });
                    }
                    b.auras[e.aura] = {duration, value, s.id, duration};
                    event(1-i, "aura", s.id, duration);
                    break;
                }
            }
        }
    }

    void release(int i, Ability const& s)
    {
        auto& a = units[i];
        if (s.cost) (s.power ? a.rage : a.mana) -= s.cost;
        if (s.item) --a.items.at(s.item);
        if (s.cooldown || s.categoryTime)
            a.cds.AddCooldownWithCategoryRule(CalendarNow(), s.id, s.cooldown, s.category,
                s.categoryTime, s.item, false, s.global);
        event(i, "release", s.id, s.cooldown);
        if (s.categoryTime) event(i, "category", s.category, s.categoryTime);
        if (s.speed > 0 && !s.item)
            flights.push_back({time + int(Combat::FlightMs(std::hypot(distance(), a.p.z-units[1-i].p.z), s.speed)), i, &s});
        else
            apply(i, s);
    }

    // Both movement commands follow the same unobstructed segment in the subset.
    void approach(int i, float& remaining)
    {
        auto& a = units[i];
        auto& b = units[1-i];
        float d = distance();
        if (d <= 0.001f || remaining <= 0.001f || a.auras.count(SPELL_AURA_MOD_ROOT)) return;
        float step = std::min({d, remaining, a.p.speed * Tick / 1000 *
                             (1+a.modifier(SPELL_AURA_MOD_DECREASE_SPEED)/100.f)});
        a.x += (b.x-a.x) * step/d;
        a.y += (b.y-a.y) * step/d;
        remaining -= step;
        event(i, "move", 0);
    }

    std::string verdict;
    void act(Action const& cmd)
    {
        int i = cmd.actor;
        auto& a = units[i];
        auto& b = units[1-i];
        verdict = "busy";
        if (a.casting || !a.hp || !b.hp) return;
        if (cmd.op == "forward")
        {
            a.forward = 4.f;
            verdict = "move";
            return;
        }
        float d = distance();
        if (cmd.op == "chase" || cmd.op == "chase_if_empty")
        {
            if (cmd.op == "chase_if_empty")
                for (auto const& entry : a.p.abilities)
                    if (!entry.second.item && !entry.second.power && entry.second.cost <= a.mana) return;
            float remaining = d - 5.f;
            approach(i,remaining);
            return;
        }
        if (cmd.op == "swing")
        {
            if (time >= a.swing && d <= 5.001f)
            {
                damage(i, 0, weapon(a), true);
                a.swing = time + a.p.delay;
            }
            return;
        }
        auto const& s = a.p.abilities.at(cmd.key);
        if (cmd.op == "interrupt" && !b.casting) return;
        if (s.item && (!a.items.at(s.item) || a.hp*100 > a.p.health*cmd.threshold)) return;
        auto reject = [&](char const* reason)
        {
            verdict = reason;
            if (!log) return;
            auto& last = lastFailure[{i,s.id}];
            if (last != reason) event(i, reason, s.id);
            last = reason;
        };
        if (!s.item && d > std::max(s.range, s.radius)+0.001f) return reject("range");
        if (s.cost > (s.power ? a.rage : a.mana)) return reject("power");
        if (a.lock > time && (a.school & s.school)) return reject("locked");
        auto now = CalendarNow();
        if (Combat::HasGCD(a.gcd, s.gcd)) return reject("on_gcd");
        if (!a.cds.IsGlobalCooldownExpired(now) ||
            !Combat::Ready(a.cds, now, s.id, s.category, s.item != 0, s.item)) return reject("cooldown");
        if (log) lastFailure.erase({i,s.id});
        verdict = "ok";
        Combat::StartGCD(a.gcd, s.gcd, s.gcdTime);
        event(i, "cast", s.id, s.cast);
        if (s.gcdTime) event(i, "gcd", s.gcd, s.gcdTime);
        if (s.cast > 0)
        {
            a.casting = &s;
            a.finish = time + s.cast;
        }
        else release(i, s);
    }

    Json sample(Actor const& a) const
    {
        Json result = {{"hp",a.hp},{"power",a.p.powerType ? a.rage : a.mana},
                       {"xy",{a.x,a.y}},{"cast",a.casting ? a.casting->id : 0}};
        for (auto const& pair : a.auras)
        {
            auto const& aura = pair.second;
            result["aura"][to_string(aura.spell)] = {aura.left, aura.total};
        }
        auto remaining = [](CooldownTimePoint expiry) {
            return std::max(0,int((expiry-CalendarNow()).count()));
        };
        for (auto const& entry : a.p.abilities)
        {
            auto const& s = entry.second;
            if (s.item) continue;
            auto cd = a.cds.FindBySpellId(s.id);
            auto cat = a.cds.FindByCategory(s.category);
            auto g = a.gcd.find(s.gcd);
            CooldownTimePoint end;
            int spell = cd != a.cds.end() && cd->second->GetSpellCDExpireTime(end) ? remaining(end) : 0;
            int category = cat != a.cds.end() && cat->second->GetCatCDExpireTime(end) ? remaining(end) : 0;
            int gcd = g == a.gcd.end() ? 0 : int(std::chrono::duration_cast<Milliseconds>(g->second-SteadyNow()).count());
            if (spell || category || gcd)
                result["cd"][to_string(s.id)] = {spell,category,gcd,false};
        }
        return result;
    }

public:
    Duel(Profile const* profiles, unsigned seed, std::ostream* trace)
        : rng(seed), units{Actor(profiles[0]), Actor(profiles[1])}, log(trace) {}

    Json run(std::vector<Action> const& script, Json const* timeline = nullptr)
    {
        event(0, "start", 0);
        event(1, "start", 0);
        Json report;
        size_t next = 0;
        int limit = timeline ? timeline->back().at(0).get<int>() + 3500 : 180000;
        for (; time <= limit; time += Tick)
        {
            for (int i : {0, 1})
            {
                auto& a = units[i];
                Combat::UpdateGCD(a.gcd);
                a.cds.Update(CalendarNow());
                for (auto it = a.auras.begin(); it != a.auras.end(); )
                {
                    Combat::TickAura(it->second.left, Tick);
                    if (it->second.left) { ++it; continue; }
                    Combat::AuraStack(a.dr, it->first, false, [&] { return time+1u; });
                    event(i, "expire", it->second.spell);
                    it = a.auras.erase(it);
                }
                if (a.casting && time >= a.finish && units[0].hp && units[1].hp)
                {
                    release(i, *a.casting);
                    a.casting = nullptr;
                }
            }
            for (auto it = flights.begin(); it != flights.end(); )
            {
                if (it->at > time) { ++it; continue; }
                if (units[0].hp && units[1].hp) apply(it->actor, *it->spell);
                it = flights.erase(it);
            }
            if (timeline)
            {
                for (int i : {0,1}) approach(i,units[i].forward);
                if (next < timeline->size() && timeline->at(next).at(0) == time)
                {
                    auto const& row = timeline->at(next++);
                    int actor = row.at(1), id = row.at(2);
                    require(actor == 0 || actor == 1, "bad timeline actor");
                    act({id ? "cast" : "forward",actor,id,0});
                    report["casts"].push_back(Json{{"ms",time},{"command",row},{"verdict",verdict}});
                }
                report["samples"].push_back(Json{{"ms",time},{"units",{sample(units[0]),sample(units[1])}}});
            }
            else
                for (auto const& cmd : script) act(cmd);
            if (!units[0].hp || !units[1].hp || time == limit) break;
            clock.Advance(Milliseconds{Tick});
        }
        if (timeline)
        {
            require(next == timeline->size(), "incomplete timeline");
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
    bool replay = std::string(argv[3]) == "--replay";
    int rounds = replay ? 1 : std::stoi(argv[3]);
    unsigned seed = unsigned(std::stoul(argv[4]));
    require(rounds > 0 && data.at("version") == 1 && data.at("actors").size() == 2, "invalid fixture");
    auto const& actors = data.at("actors");
    Profile profiles[] = {profile(data, actors.at(0)), profile(data, actors.at(1))};
    if (replay)
    {
        require(argc == 6 && !scenario.at("timeline").empty(), "need timeline and output");
        Duel duel(profiles,seed,nullptr);
        auto report = duel.run({},&scenario.at("timeline"));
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
        if (cmd.op == "cast" || cmd.op == "interrupt") cmd.key = row.at(2);
        else if (cmd.op == "heal")
        {
            cmd.key = -row.at(2).get<int>();
            cmd.threshold = row.at(3);
        }
        else require(cmd.op == "swing" || cmd.op == "chase" || cmd.op == "chase_if_empty", "invalid command");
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
