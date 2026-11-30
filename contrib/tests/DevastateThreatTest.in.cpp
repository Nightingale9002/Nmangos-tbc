#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <functional>
#include <iostream>
#include <map>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

using uint32 = std::uint32_t;
using uint64 = std::uint64_t;
using int32 = std::int32_t;
enum SpellEffectIndex { EFFECT_INDEX_0, EFFECT_INDEX_1, EFFECT_INDEX_2 };
constexpr uint32 SPELL_AURA_MOD_RESISTANCE = 22, SPELLFAMILY_WARRIOR = 4;
constexpr uint32 AURA_REMOVE_BY_GAINED_STACK = 1;
// Distinct symbolic flags for the CastSpell API stub, not assertions about the
// production enum's numeric representation.
constexpr uint32 TRIGGERED_IGNORE_HIT_CALCULATION = 1u << 0;
constexpr uint32 TRIGGERED_IGNORE_CURRENT_CASTED_SPELL = 1u << 1;
constexpr uint32 TRIGGERED_IGNORE_GCD = 1u << 2;
constexpr uint32 TRIGGERED_IGNORE_COSTS = 1u << 3;

void Require(bool value, const std::string& reason)
{
    if (!value)
        throw std::runtime_error(reason);
}

struct SpellEntry
{
    uint32 Id, StackAmount, SchoolMask;
};
const SpellEntry sunderProto{25225, 5, 1};
const SpellEntry devastateProto{30022, 0, 1};
uint32 GetSpellSchoolMask(const SpellEntry* proto) { return proto->SchoolMask; }
struct Modifier { int32 m_baseAmount = -520, m_amount = -520, m_recentAmount = 0; };
struct Unit;
struct Aura;
std::map<uint64, Unit*> units;

struct SpellAuraHolder
{
    explicit SpellAuraHolder(Unit* target, uint64 owner, uint32 stack)
        : m_target(target), m_casterGuid(owner), m_stackAmount(stack) {}
    const SpellEntry* m_spellProto = &sunderProto;
    Unit* m_target;
    uint64 m_casterGuid;
    uint32 m_stackAmount;
    std::array<Aura*, 3> m_auras{};
    uint32 refreshes = 0, applicationUpdates = 0, extraInfoClears = 0;
    Unit* GetTarget() const { return m_target; }
    const SpellEntry* GetSpellProto() const { return m_spellProto; }
    Unit* GetCaster() const { return units.at(m_casterGuid); }
    void ClearExtraAuraInfo(Unit*) { ++extraInfoClears; }
    void UpdateAuraApplication() { ++applicationUpdates; }
    void OnHolderInit(Unit*) {}
    void RefreshHolder() { ++refreshes; }
    bool ModStackAmount(int32 num, Unit* newCaster);
    void SetStackAmount(uint32 stackAmount, Unit* newCaster);
};

struct Aura
{
    explicit Aura(SpellAuraHolder* holder) : holder(holder) {}
    SpellAuraHolder* holder;
    Modifier modifier;
    uint32 applies = 0, removes = 0;
    uint32 GetStackAmount() const { return holder->m_stackAmount; }
    const SpellEntry* GetSpellProto() const { return holder->m_spellProto; }
    SpellAuraHolder* GetHolder() const { return holder; }
    Modifier* GetModifier() { return &modifier; }
    SpellEffectIndex GetEffIndex() const { return EFFECT_INDEX_0; }
    int32 OnAuraValueCalculate(Unit*, int32 amount, void*) { return amount; }
    void SetRemoveMode(uint32) {}
    void ApplyModifier(bool apply, bool) { apply ? ++applies : ++removes; }
};
// This hook is outside the script/stack regression's scope. No armor totals are
// derived from it; the fixture records only modifier-hook invocations.
bool IsAuraRemoveOnStacking(const SpellEntry*, SpellEffectIndex) { return true; }

struct ThreatCall
{
    Unit* caster;
    float amount;
    bool crit;
    uint32 school;
    const SpellEntry* spell;
};

struct Unit
{
    Unit(uint64 identity, std::vector<std::string>& events) : guid(identity), events(events)
    {
        Require(!units.count(guid), "fixture guid collision");
        units[guid] = this;
    }
    virtual ~Unit() { units.erase(guid); }
    uint64 guid;
    std::vector<std::string>& events;
    std::unique_ptr<SpellAuraHolder> holder;
    std::unique_ptr<Aura> aura;
    std::vector<ThreatCall> threat;
    uint32 lookups = 0, casts = 0;
    bool childSucceeds = true;
    uint64 GetObjectGuid() const { return guid; }

    void SeedSunder(uint64 owner, uint32 stack)
    {
        holder = std::make_unique<SpellAuraHolder>(this, owner, stack);
        aura = std::make_unique<Aura>(holder.get());
        holder->m_auras[0] = aura.get();
        aura->modifier.m_amount = int32(stack) * aura->modifier.m_baseAmount;
    }

    Aura* GetAura(uint32 type, uint32 family, uint64 mask, uint64 caster)
    {
        Require(type == SPELL_AURA_MOD_RESISTANCE && family == SPELLFAMILY_WARRIOR
                && mask == 0x4000, "incorrect Sunder lookup selector");
        ++lookups;
        const bool found = holder && holder->m_casterGuid == caster;
        events.push_back(found ? "lookup:found" : "lookup:absent");
        return found ? aura.get() : nullptr;
    }

    void CastSpell(Unit* target, uint32 id, uint32 flags)
    {
        ++casts;
        events.push_back("cast:sunder");
        Require(id == 25225, "did not use highest learned Sunder rank");
        Require(flags == (TRIGGERED_IGNORE_HIT_CALCULATION | TRIGGERED_IGNORE_CURRENT_CASTED_SPELL
                          | TRIGGERED_IGNORE_GCD | TRIGGERED_IGNORE_COSTS), "incorrect child cast flags");
        if (!childSucceeds)
            return;
        // The spell engine is a synchronous API stub. A successful same-rank
        // shared Sunder calls the real extracted stack/ownership methods below.
        // SpellStacker admission, cost checks and child DB-flat threat are not
        // reimplemented or claimed to be tested here.
        if (target->holder)
            target->holder->ModStackAmount(1, this);
        else
            target->SeedSunder(guid, 1);
        events.push_back("cast:applied");
    }

    void AddThreat(Unit* caster, float amount, bool crit, uint32 school, const SpellEntry* spell)
    {
        events.push_back("threat");
        threat.push_back({caster, amount, crit, school, spell});
    }
};

struct Player : Unit
{
    using Unit::Unit;
    uint32 learnedSunder = 25225, rankQueries = 0;
    uint32 LookupHighestLearnedRank(uint32 id)
    {
        Require(id == 7386, "incorrect Sunder chain root");
        ++rankQueries;
        events.push_back("rank");
        return learnedSunder;
    }
};

// ACTUAL_STACK_METHODS

struct Spell
{
    Player* caster;
    Unit* target;
    const SpellEntry* m_spellInfo = &devastateProto;
    uint32 damage = 35, damageWrites = 0;
    Unit* GetCaster() const { return caster; }
    Unit* GetUnitTarget() const { return target; }
    uint32 GetDamage() const { return damage; }
    void SetDamage(uint32 value)
    {
        damage = value;
        ++damageWrites;
        target->events.push_back("damage");
    }
};
struct SpellScript
{
    virtual ~SpellScript() = default;
    virtual void OnEffectExecute(Spell*, SpellEffectIndex) const {}
};

// ACTUAL_DEVASTATE

struct Fixture
{
    std::vector<std::string> events;
    Player bot{1, events}, other{2, events};
    Unit target{3, events};
    Spell spell{&bot, &target};
    Devastate script;
    void Cast() { script.OnEffectExecute(&spell, EFFECT_INDEX_2); }

    void HasThreat(float amount, Player* caster = nullptr)
    {
        Require(target.threat.size() == 1, "expected one script threat call");
        const auto& call = target.threat[0];
        Require(std::fabs(call.amount - amount) < 0.001f, "incorrect raw stack threat");
        Require(call.caster == (caster ? caster : &bot), "incorrect threat owner");
        Require(!call.crit && call.school == 1 && call.spell == &devastateProto,
                "incorrect threat metadata");
    }
    void HasAura(uint32 stack, uint64 owner)
    {
        Require(target.holder && target.holder->m_stackAmount == stack, "incorrect resulting stack");
        Require(target.holder->m_casterGuid == owner, "incorrect resulting owner");
    }
};

std::size_t Position(const std::vector<std::string>& events, const std::string& event)
{
    const auto at = std::find(events.begin(), events.end(), event);
    Require(at != events.end(), "missing event " + event);
    return std::size_t(at - events.begin());
}

int main()
{
    uint32 passed = 0, failed = 0;
    const auto test = [&](const char* name, const std::function<void()>& body)
    {
        try { body(); ++passed; std::cout << "PASS " << name << '\n'; }
        catch (const std::exception& error)
        { ++failed; std::cout << "FAIL " << name << ": " << error.what() << '\n'; }
    };

    test("first_stack", []
    {
        Fixture f;
        f.Cast();
        f.HasAura(1, f.bot.guid);
        f.HasThreat(14);
        Require(f.spell.damage == 35 && f.bot.casts == 1, "incorrect first hit damage/cast count");
        Require(Position(f.events, "cast:applied") < Position(f.events, "lookup:found")
                && Position(f.events, "lookup:found") < Position(f.events, "damage")
                && Position(f.events, "damage") < Position(f.events, "threat"),
                "script did not read completed child side effect before bonus");
    });
    test("own_one_to_two", []
    {
        Fixture f;
        f.target.SeedSunder(f.bot.guid, 1);
        const Aura* previous = f.target.aura.get();
        f.Cast();
        f.HasAura(2, f.bot.guid);
        f.HasThreat(28);
        Require(f.spell.damage == 70 && f.bot.casts == 1, "incorrect second stack bonus");
        Require(previous == f.target.aura.get(), "existing Aura identity changed");
    });
    test("own_four_to_five", []
    {
        Fixture f;
        f.target.SeedSunder(f.bot.guid, 4);
        f.Cast();
        f.HasAura(5, f.bot.guid);
        f.HasThreat(70);
        Require(f.spell.damage == 175 && f.bot.casts == 1, "incorrect fifth stack bonus");
        Require(f.target.holder->refreshes > 0, "full aura was not refreshed");
    });
    test("own_five_refresh", []
    {
        Fixture f;
        f.target.SeedSunder(f.bot.guid, 5);
        f.Cast();
        f.HasAura(5, f.bot.guid);
        f.HasThreat(70);
        Require(f.spell.damage == 175 && f.bot.casts == 0, "unnecessary full-stack child cast");
        Require(f.target.holder->refreshes == 1, "full-stack script did not refresh once");
    });
    test("takeover_five", []
    {
        Fixture f;
        f.target.SeedSunder(f.other.guid, 5);
        const Aura* previous = f.target.aura.get();
        f.Cast();
        f.HasAura(5, f.bot.guid);
        f.HasThreat(70);
        Require(f.spell.damage == 175 && f.bot.casts == 1, "lost transferred stack damage");
        Require(previous == f.target.aura.get(), "transfer replaced shared Aura");
        Require(f.target.holder->extraInfoClears == 1, "native stack method did not transfer ownership");
    });
    test("child_failed_empty", []
    {
        Fixture f;
        f.bot.childSucceeds = false;
        f.Cast();
        Require(!f.target.holder && f.target.threat.empty(), "fabricated failed child aura/threat");
        Require(f.bot.casts == 1 && f.spell.damage == 35 && f.spell.damageWrites == 0,
                "failed child changed script damage");
    });
    test("unlearned_empty", []
    {
        Fixture f;
        f.bot.learnedSunder = 0;
        f.Cast();
        Require(!f.target.holder && f.target.threat.empty() && f.bot.casts == 0,
                "fabricated unlearned child aura/threat");
        Require(f.spell.damage == 35 && f.spell.damageWrites == 0, "unlearned child changed damage");
    });
    test("child_failed_transfer", []
    {
        Fixture f;
        f.target.SeedSunder(f.other.guid, 5);
        f.bot.childSucceeds = false;
        f.Cast();
        f.HasAura(5, f.other.guid);
        Require(f.target.threat.empty() && f.spell.damage == 35, "fabricated failed transfer bonus");
        Require(f.target.holder->refreshes == 0, "failed transfer refreshed someone else's aura");
    });
    test("unlearned_transfer", []
    {
        Fixture f;
        f.target.SeedSunder(f.other.guid, 5);
        f.bot.learnedSunder = 0;
        f.Cast();
        f.HasAura(5, f.other.guid);
        Require(f.target.threat.empty() && f.spell.damage == 35 && f.bot.casts == 0,
                "fabricated unlearned transfer bonus");
    });
    test("child_failed_own_stack", []
    {
        Fixture f;
        f.target.SeedSunder(f.bot.guid, 2);
        f.bot.childSucceeds = false;
        f.Cast();
        f.HasAura(2, f.bot.guid);
        f.HasThreat(28);
        Require(f.spell.damage == 70 && f.bot.casts == 1, "failed increase lost existing stack bonus");
    });
    test("unlearned_own_stack", []
    {
        Fixture f;
        f.target.SeedSunder(f.bot.guid, 2);
        f.bot.learnedSunder = 0;
        f.Cast();
        f.HasAura(2, f.bot.guid);
        f.HasThreat(28);
        Require(f.spell.damage == 70 && f.bot.casts == 0, "unlearned child lost existing stack bonus");
    });
    for (const auto effect : {EFFECT_INDEX_0, EFFECT_INDEX_1})
    {
        test(effect == EFFECT_INDEX_0 ? "effect_zero_ignored" : "effect_one_ignored", [effect]
        {
            Fixture f;
            f.script.OnEffectExecute(&f.spell, effect);
            Require(f.events.empty() && f.target.lookups == 0 && f.bot.rankQueries == 0
                    && f.bot.casts == 0 && f.target.threat.empty() && !f.target.holder,
                    "wrong effect index caused side effects");
            Require(f.spell.damage == 35 && f.spell.damageWrites == 0, "wrong index changed damage");
        });
    }
    test("alternating_ownership", []
    {
        Fixture f;
        f.target.SeedSunder(f.other.guid, 5);
        f.Cast();
        Spell otherSpell{&f.other, &f.target};
        f.script.OnEffectExecute(&otherSpell, EFFECT_INDEX_2);
        f.spell.damage = 35;
        f.Cast();
        f.HasAura(5, f.bot.guid);
        Require(f.target.threat.size() == 3 && f.bot.casts == 2 && f.other.casts == 1,
                "repeated transfer lost a stack threat call");
        Require(f.spell.damage == 175 && otherSpell.damage == 175, "repeated transfer lost damage");
        for (const auto& call : f.target.threat)
            Require(std::fabs(call.amount - 70.0f) < 0.001f, "incorrect repeated transfer threat");
    });
    std::cout << "SUMMARY " << passed << " passed, " << failed << " failed\n";
    return failed ? 1 : 0;
}
