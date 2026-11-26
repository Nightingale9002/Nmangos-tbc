#!/usr/bin/env python3
"""Compile and execute the real Blizzard/Arcane Concentration proc path offline.

Run with Linux g++ (including WSL), without building or starting the server:
  python3 contrib/tests/BlizzardClearcastingTest.py --build-dir /tmp/blizzard-test

Only the requested output directory is written. Production C++ is read as bytes,
decoded losslessly, extracted in full, and compiled against explicit environment
stubs. This tests random-roll eligibility/counts and native caller propagation;
it does not simulate the game world or claim a live gameplay/cooldown test.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess


def cpp_mask(text):
    """Blank comments/literals while preserving offsets and line boundaries."""
    pattern = r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\''
    return re.sub(pattern, lambda m: re.sub(r'[^\n]', ' ', m.group()), text)


def closing(mask, opening, left='{', right='}'):
    depth = 0
    for index in range(opening, len(mask)):
        if mask[index] == left:
            depth += 1
        elif mask[index] == right:
            depth -= 1
            if not depth:
                return index + 1
    raise AssertionError('Unbalanced C++ source')


def extract(text, signature, declaration=False):
    """Return the complete, unmodified production function or declaration."""
    found = re.search(r'^' + re.escape(signature) + r'(?=\s|\()', text, re.M)
    if not found:
        raise AssertionError('Missing production symbol: ' + signature)
    start = found.start()
    mask = cpp_mask(text)
    end = closing(mask, mask.index('{', found.end()))
    if declaration:
        end = mask.index(';', end) + 1
    return text[start:end], text.count('\n', 0, start) + 1


def check_cast_wiring(text):
    """Static checks of the actual accepted-cast emission, not a cast mock."""
    cast, _ = extract(text, 'SpellCastResult Spell::cast')
    mask = cpp_mask(cast)
    emissions = list(re.finditer(
        r'Unit::ProcDamageAndSpell\(ProcSystemArguments\([^;]*?PROC_EX_CAST_END[^;]*?\)\);',
        mask))
    assert len(emissions) == 2, 'Expected one CAST_END in each mutually exclusive cast branch'
    check = mask.index('castResult = CheckCast(false);')
    rejected = mask.index('return castResult;', check)
    power = mask.index('TakePower();')
    phase = mask.index('_handle_immediate_phase();')
    target_check = mask.index('if (!CheckBotTargets())')
    assert check < rejected < target_check < power < phase < emissions[0].start()
    assert 'if (castResult != SPELL_CAST_OK)' in mask[check:rejected]
    assert 'if (m_spellState == SPELL_STATE_FINISHED)' in mask[rejected:target_check]
    assert 'return SPELL_FAILED_ERROR;' in mask[rejected:target_check]
    assert 'return SPELL_FAILED_NOT_READY;' in mask[target_check:power]
    delayed = mask.index('if (IsDelayedSpell())', phase)
    branch_start = mask.index('{', delayed)
    branch_end = closing(mask, branch_start)
    after = mask[branch_end:]
    assert re.match(r'\s*else\s*\{', after), 'CAST_END cast branches must be mutually exclusive'
    immediate_start = mask.index('{', branch_end)
    immediate_end = closing(mask, immediate_start)
    assert branch_start < emissions[0].start() < branch_end
    assert immediate_start < emissions[1].start() < immediate_end
    assert emissions[1].end() < mask.index('handle_immediate();', immediate_start)
    for loop in re.finditer(r'\b(?:for|while)\s*\(', mask):
        paren_end = closing(mask, mask.index('(', loop.start()), '(', ')')
        body_start = paren_end + len(mask[paren_end:]) - len(mask[paren_end:].lstrip())
        body_end = closing(mask, body_start) if mask[body_start] == '{' else mask.index(';', body_start) + 1
        assert all(not (body_start <= event.start() < body_end) for event in emissions), \
            'CAST_END must be outside all target/tick loops'
    phase_body, _ = extract(text, 'void Spell::_handle_immediate_phase')
    phase_mask = cpp_mask(phase_body)
    assert re.search(r'if\s*\(IsChanneledSpell\(m_spellInfo\)\s*&&\s*m_duration\)', phase_mask)
    assert phase_mask.index('m_spellState = SPELL_STATE_CHANNELING;') < phase_mask.index('SendChannelStart(m_duration);')
    return ['CheckCast failure returns before launch', 'FillTargetMap/CheckBotTargets rejection before launch',
            'TakePower and channel-start phase precede launch', 'one CAST_END per mutually exclusive branch',
            'CAST_END outside target/tick loops', 'immediate damage follows CAST_END']


STUBS = r'''
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <iostream>
#include <map>
#include <set>
#include <string>
#include <typeindex>
#include <vector>
using uint8 = std::uint8_t;
using uint32 = std::uint32_t;
using uint64 = std::uint64_t;
using int32 = std::int32_t;
'''


ENVIRONMENT = r'''
// All enum definitions above are extracted from production headers. The class
// below is the small value-type interface needed by the extracted functions.
struct ClassFamilyMask
{
    uint64 value = 0;
    ClassFamilyMask(uint64 v = 0) : value(v) {}
    operator uint64() const { return value; }
    bool IsFitToFamilyMask(uint64 flags) const { return (value & flags) != 0; }
};
struct SpellEntry
{
    uint32 Id = 0, SpellFamilyName = 0, SchoolMask = 0x10;
    ClassFamilyMask SpellFamilyFlags;
    uint32 procFlags = 0x15410, procChance = 10;
    int32 EquippedItemClass = -1;
    uint32 EquippedItemSubClassMask = 0;
    uint32 Effect[MAX_EFFECT_INDEX]{};
    uint32 EffectApplyAuraName[MAX_EFFECT_INDEX]{};
    int32 EffectMiscValue[MAX_EFFECT_INDEX]{};
    std::map<std::type_index, uint32> attributes;
    template<class A> bool HasAttribute(A attr) const
    {
        auto found = attributes.find(std::type_index(typeid(A)));
        return found != attributes.end() && (found->second & static_cast<uint32>(attr));
    }
    template<class A> void SetAttribute(A attr)
    { attributes[std::type_index(typeid(A))] |= static_cast<uint32>(attr); }
    bool IsFitToFamilyMask(ClassFamilyMask mask) const
    { return mask.IsFitToFamilyMask(SpellFamilyFlags); }
};
class Unit;
class Player;
class Aura;
class SpellAuraHolder;
struct ProcExecutionData;
struct Spell
{
    SpellEntry const* m_spellInfo = nullptr;
    bool m_IsTriggeredSpell = false;
    std::set<Aura*> procced;
    bool IsAuraProcced(Aura* aura) const { return procced.count(aura); }
    void RegisterAuraProc(Aura* aura) { procced.insert(aura); }
};
struct ProcSystemArguments
{
    Unit* attacker = nullptr;
    Unit* victim = nullptr;
    uint32 procFlagsAttacker = PROC_FLAG_DEAL_HARMFUL_SPELL;
    uint32 procFlagsVictim = PROC_FLAG_TAKE_HARMFUL_SPELL;
    uint32 procExtra = PROC_EX_CAST_END;
    WeaponAttackType attType = BASE_ATTACK;
    uint32 damage = 0, absorb = 0;
    SpellEntry const* spellInfo = nullptr;
    Spell* spell = nullptr;
    int32 healthGain = 0;
    bool isHeal = false;
};
struct ProcExecutionData
{
    Unit *attacker, *victim, *source, *target;
    bool isVictim;
    uint32 procExtra;
    WeaponAttackType attType;
    uint32 damage, absorb;
    SpellEntry const* spellInfo;
    Spell* spell;
    int32 healthGain;
    bool isHeal;
    Aura* triggeredByAura;
    uint32 cooldown, triggeredSpellId;
    bool procOnce;
    Unit* triggerTarget;
    uint32 procFlags;
    std::array<int32, MAX_EFFECT_INDEX> basepoints{};
    ProcExecutionData(ProcSystemArguments&, bool);
};
struct Modifier { uint32 m_auraname = SPELL_AURA_PROC_TRIGGER_SPELL; };
enum SpellAuraProcResult { SPELL_AURA_PROC_CANT_TRIGGER, SPELL_AURA_PROC_FAILED, SPELL_AURA_PROC_OK };
enum HolderState { SPELLAURAHOLDER_STATE_READY };
struct Terrain { bool outdoors = true; bool IsOutdoors(float, float, float) const { return outdoors; } };
struct ItemPrototype { uint32 Class = ITEM_CLASS_WEAPON, SubClass = 0; };
struct Item
{
    ItemPrototype prototype;
    bool broken = false;
    bool IsBroken() const { return broken; }
    ItemPrototype const* GetProto() const { return &prototype; }
};
struct Map { int clock = 0; int GetCurrentClockTime() const { return clock; } };
class SpellAuraHolder
{
public:
    SpellEntry const* proto = nullptr;
    Aura* m_auras[MAX_EFFECT_INDEX]{};
    Unit* target = nullptr;
    uint64 caster = 1;
    uint32 charges = 0;
    bool reduced = false, deleted = false;
    uint32 lastCooldown = 0, cooldownWrites = 0;
    SpellEntry const* GetSpellProto() const { return proto; }
    uint32 GetId() const { return proto->Id; }
    uint32 GetAuraCharges() const { return charges; }
    Unit* GetTarget() const { return target; }
    uint64 GetCasterGuid() const { return caster; }
    bool IsReducedProcChancePast60() const { return reduced; }
    Aura* GetAuraByEffectIndex(SpellEffectIndex i) { return m_auras[i]; }
    HolderState GetState() const { return SPELLAURAHOLDER_STATE_READY; }
    bool IsDeleted() const { return deleted; }
    bool DropAuraCharge() { return charges && --charges == 0; }
    void SetProcCooldown(std::chrono::milliseconds duration, int)
    { lastCooldown = static_cast<uint32>(duration.count()); ++cooldownWrites; }
};
class Aura
{
public:
    SpellAuraHolder* holder = nullptr;
    SpellEffectIndex index = EFFECT_INDEX_0;
    ClassFamilyMask mask;
    bool check = true;
    Modifier modifier;
    ClassFamilyMask GetAuraSpellClassMask() const { return mask; }
    SpellEntry const* GetSpellProto() const { return holder->GetSpellProto(); }
    SpellEffectIndex GetEffIndex() const { return index; }
    SpellAuraHolder* GetHolder() const { return holder; }
    bool OnCheckProc(ProcExecutionData&) const { return check; }
    SpellAuraProcResult OnProc(ProcExecutionData&) { return SPELL_AURA_PROC_OK; }
    Modifier* GetModifier() { return &modifier; }
    bool CanProcFrom(SpellEntry const*, uint32, uint32, bool, bool, bool) const;
};
class Unit
{
public:
    enum class SpellProcEventTriggerCheck { SPELL_PROC_TRIGGER_FAILED, SPELL_PROC_TRIGGER_OK, SPELL_PROC_TRIGGER_ROLL_FAILED };
    using SpellAuraHolderMap = std::map<uint32, SpellAuraHolder*>;
    using Handler = SpellAuraProcResult (Unit::*)(ProcExecutionData&);
    static std::array<Handler, SPELL_AURA_PROC_TRIGGER_SPELL + 1> AuraProcHandler;
    SpellAuraHolderMap holders;
    std::set<uint32> auras;
    uint32 type = TYPEID_PLAYER, level = 70;
    bool sitting = false, weaponUsable = true;
    uint64 guid = 1;
    Player* modOwner = nullptr;
    Terrain terrain;
    Map map;
    std::vector<uint32> dispatchedCooldowns;
    uint32 GetTypeId() const { return type; }
    bool HasAura(uint32 id) const { return auras.count(id); }
    bool CanUseEquippedWeapon(WeaponAttackType) const { return weaponUsable; }
    Terrain* GetTerrain() { return &terrain; }
    float GetPositionX() const { return 0; }
    float GetPositionY() const { return 0; }
    float GetPositionZ() const { return 0; }
    uint64 GetObjectGuid() const { return guid; }
    bool IsSitState() const { return sitting; }
    uint32 GetAttackTime(WeaponAttackType) const { return 2000; }
    float GetPPMProcChance(uint32 speed, float ppm) const { return speed * ppm / 600.0f; }
    Player* GetSpellModOwner() { return modOwner; }
    uint32 GetLevel() const { return level; }
    Map* GetMap() { return &map; }
    SpellAuraHolderMap const& GetSpellAuraHolderMap() const { return holders; }
    void RemoveSpellAuraHolder(SpellAuraHolder* h) { h->deleted = true; }
    SpellAuraProcResult ProbeProc(ProcExecutionData& data)
    { dispatchedCooldowns.push_back(data.cooldown); return SPELL_AURA_PROC_OK; }
    SpellProcEventTriggerCheck IsTriggeredAtSpellProcEvent(ProcExecutionData&, SpellAuraHolder*, SpellProcEventEntry const*&, bool (&)[MAX_EFFECT_INDEX]);
    void ProcDamageAndSpellFor(ProcSystemArguments&, bool);
};
class Player : public Unit
{
public:
    bool honor = true;
    float chanceMod = 0;
    std::map<uint32, Item*> items;
    bool isHonorOrXPTarget(Unit*) const { return honor; }
    Item* GetItemByPos(uint32, uint32 slot) const
    { auto found = items.find(slot); return found == items.end() ? nullptr : found->second; }
    void ApplySpellMod(uint32, SpellModOp, float& chance) const { chance += chanceMod; }
};
std::array<Unit::Handler, SPELL_AURA_PROC_TRIGGER_SPELL + 1> Unit::AuraProcHandler = [] {
    std::array<Unit::Handler, SPELL_AURA_PROC_TRIGGER_SPELL + 1> handlers{};
    handlers.fill(&Unit::ProbeProc);
    return handlers;
}();
class SpellMgr
{
public:
    std::map<uint32, SpellProcEventEntry> events;
    SpellProcEventEntry const* GetSpellProcEvent(uint32 id) const
    { auto found = events.find(id); return found == events.end() ? nullptr : &found->second; }
    static bool IsSpellProcEventCanTriggeredBy(SpellProcEventEntry const*, uint32, SpellEntry const*, uint32, uint32);
};
SpellMgr sSpellMgr;
std::vector<float> randomCalls;
bool randomResult = false;
bool roll_chance_f(float chance) { randomCalls.push_back(chance); return randomResult; }
'''


CASES = r'''
namespace
{
uint32 assertions = 0, scenarios = 0;
void expect(bool condition, std::string const& message)
{
    ++assertions;
    if (!condition) { std::cerr << "FAIL: " << message << '\n'; std::exit(1); }
}
void expectRolls(std::size_t count, float chance, std::string const& label)
{
    expect(randomCalls.size() == count, label + ": roll count " + std::to_string(randomCalls.size()) + " != " + std::to_string(count));
    for (float actual : randomCalls) expect(std::fabs(actual - chance) < .0001f, label + ": probability");
}
struct Fixture
{
    Player caster;
    Unit victim;
    SpellEntry talent, mainSpell, child;
    SpellAuraHolder holder;
    Aura aura;
    Spell childCast;
    Fixture(uint32 talentId = 12577, uint32 chance = 10, uint32 mainId = 27085, uint32 childId = 42198)
    {
        ++scenarios;
        sSpellMgr.events.clear(); randomCalls.clear(); randomResult = false;
        talent.Id = talentId; talent.procChance = chance; talent.SpellFamilyName = SPELLFAMILY_MAGE;
        talent.EffectApplyAuraName[0] = SPELL_AURA_PROC_TRIGGER_SPELL;
        talent.SetAttribute(SPELL_ATTR_EX3_CAN_PROC_FROM_PROCS);
        mainSpell.Id = mainId; mainSpell.SpellFamilyName = SPELLFAMILY_MAGE;
        mainSpell.SpellFamilyFlags = uint64(0x80080); mainSpell.SetAttribute(SPELL_ATTR_EX_IS_CHANNELED);
        child.Id = childId; child.SpellFamilyName = SPELLFAMILY_MAGE;
        child.SpellFamilyFlags = uint64(0x80080); child.Effect[0] = SPELL_EFFECT_SCHOOL_DAMAGE;
        child.SetAttribute(SPELL_ATTR_EX3_TREAT_AS_PERIODIC);
        childCast.m_spellInfo = &child; childCast.m_IsTriggeredSpell = true;
        holder.proto = &talent; holder.target = &caster;
        aura.holder = &holder; holder.m_auras[0] = &aura;
        caster.holders.emplace(talentId, &holder);
        SpellProcEventEntry event{};
        event.procFlags = 0x15410; event.cooldown = 1000;
        sSpellMgr.events.emplace(talentId, event);
    }
    void set(bool on) { if (on) caster.auras.insert(26127); else caster.auras.erase(26127); }
    ProcSystemArguments args(SpellEntry const* info, uint32 extra, uint32 damage = 0, Spell* spell = nullptr)
    {
        ProcSystemArguments arg;
        arg.attacker = &caster; arg.victim = &victim; arg.spellInfo = info;
        arg.procExtra = extra; arg.damage = damage; arg.spell = spell;
        return arg;
    }
    void send(SpellEntry const* info, uint32 extra, uint32 damage = 0, Spell* spell = nullptr)
    { auto arg = args(info, extra, damage, spell); caster.ProcDamageAndSpellFor(arg, false); }
    void launch() { send(&mainSpell, PROC_EX_CAST_END); }
    void ticks(uint32 targets, uint32 ticks)
    {
        for (uint32 tick = 0; tick < ticks; ++tick)
        {
            send(&child, PROC_EX_CAST_END); // real cast-end has spellInfo, no Spell*
            for (uint32 target = 0; target < targets; ++target)
                send(&child, target % 2 ? PROC_EX_CRITICAL_HIT : PROC_EX_NORMAL_HIT, 50, &childCast);
        }
    }
    Unit::SpellProcEventTriggerCheck direct(ProcSystemArguments& arg, SpellProcEventEntry const*& output, bool isVictim = false)
    {
        ProcExecutionData data(arg, isVictim);
        bool canProc[MAX_EFFECT_INDEX]{true, true, true};
        return caster.IsTriggeredAtSpellProcEvent(data, &holder, output, canProc);
    }
};
void matrix()
{
    constexpr uint32 talents[]{11213, 12574, 12575, 12576, 12577};
    constexpr uint32 mains[]{10, 6141, 8427, 10185, 10186, 10187, 27085};
    constexpr uint32 children[]{42208, 42209, 42210, 42211, 42212, 42213, 42198};
    for (uint32 rank = 0; rank < 5; ++rank)
        for (uint32 spellRank = 0; spellRank < 7; ++spellRank)
            for (bool set : {false, true})
                for (uint32 targets : {0u, 1u, 5u, 10u})
                    for (uint32 ticks : {0u, 1u, 3u, 8u})
                    {
                        Fixture f(talents[rank], 2 * (rank + 1), mains[spellRank], children[spellRank]);
                        f.set(set); f.launch(); f.ticks(targets, ticks);
                        expectRolls(set ? targets * ticks : 1, 2 * (rank + 1), "rank/target/tick matrix");
                    }
}
void boundaries()
{
    { Fixture f; f.caster.holders.clear(); f.launch(); f.ticks(10, 8); expectRolls(0, 10, "no talent holder"); }
    for (bool set : {false, true})
    {
        Fixture f; f.set(set);
        f.send(&f.mainSpell, PROC_EX_CAST_END);
        f.send(&f.child, PROC_EX_CAST_END);
        f.send(&f.child, PROC_EX_CAST_END | PROC_EX_NORMAL_HIT, 50, &f.childCast);
        expectRolls(set ? 0 : 1, 10, "main/child/mixed CAST_END");
    }
    { Fixture f; f.send(&f.mainSpell, PROC_EX_NORMAL_HIT, 50); f.send(&f.mainSpell, PROC_EX_CRITICAL_HIT, 50);
      expectRolls(0, 10, "no set excludes main-spell hits too"); }
    { Fixture f; f.set(true); sSpellMgr.events.at(f.talent.Id).procEx = PROC_EX_CAST_END;
      f.launch(); f.send(&f.child, PROC_EX_CAST_END);
      expectRolls(0, 10, "set excludes CAST_END even with explicit event permission"); }
    for (bool set : {false, true})
    {
        Fixture f; f.set(set);
        for (uint32 miss : {PROC_EX_MISS, PROC_EX_RESIST, PROC_EX_IMMUNE, PROC_EX_EVADE, PROC_EX_REFLECT, PROC_EX_ABSORB})
            f.send(&f.child, miss, 0, &f.childCast);
        expectRolls(0, 10, "miss/resist/immune/evade/reflect/full absorb");
        f.send(&f.child, PROC_EX_NORMAL_HIT, 0, &f.childCast);
        f.send(&f.child, PROC_EX_CRITICAL_HIT, 0, &f.childCast);
        expectRolls(0, 10, "zero damage native eligibility");
    }
    { Fixture f; for (int repeat = 0; repeat < 4; ++repeat) { f.launch(); f.ticks(5, 8); }
      expectRolls(4, 10, "four fresh channels"); }
    { Fixture f; f.launch(); f.set(true); f.ticks(5, 3); f.set(false); f.ticks(5, 5);
      expectRolls(16, 10, "set toggles follow active aura at event time"); }
    { Fixture f; f.set(true); f.ticks(5, 3); f.set(false); f.launch(); f.ticks(5, 8);
      expectRolls(16, 10, "set removed then fresh channel"); }
    { Fixture f; f.caster.auras.insert(26128); f.launch(); f.ticks(5, 8);
      expectRolls(1, 10, "unrelated set aura"); }
    // A cancelled/failed attempt emits no accepted launch event. The separate
    // source-wiring checks establish where production emits that event.
    { Fixture f; expectRolls(0, 10, "cancel before accepted launch"); }
    { Fixture f; f.launch(); expectRolls(1, 10, "accepted launch cancelled before first tick"); }
    { Fixture f; f.set(true); f.launch(); expectRolls(0, 10, "set: cancelled before first tick"); }
}
void nativePaths()
{
    // Inputs outside this spell/talent/caster pair must take the native path.
    for (bool set : {false, true})
    {
        { Fixture f; f.set(set); f.child.SpellFamilyFlags = uint64(1); f.send(&f.child, PROC_EX_NORMAL_HIT, 50, &f.childCast);
          expectRolls(1, 10, "other mage spell"); }
        { Fixture f(99999); f.set(set); f.send(&f.child, PROC_EX_NORMAL_HIT, 50, &f.childCast);
          expectRolls(1, 10, "other talent"); f.launch(); expectRolls(1, 10, "other talent cast-end remains native"); }
        { Fixture f; f.set(set); f.child.SpellFamilyName = SPELLFAMILY_PRIEST;
          f.send(&f.child, PROC_EX_NORMAL_HIT, 50, &f.childCast); expectRolls(1, 10, "non-mage family same bit"); }
        { Fixture f; f.set(set); f.send(nullptr, PROC_EX_NORMAL_HIT, 1);
          expectRolls(1, 10, "null spellInfo native path"); }
        { Fixture f; f.set(set); auto arg = f.args(&f.child, PROC_EX_NORMAL_HIT, 50, &f.childCast);
          arg.procFlagsVictim = PROC_FLAG_DEAL_HARMFUL_SPELL;
          SpellProcEventEntry const* event = nullptr; f.direct(arg, event, true);
          expectRolls(0, 10, "victim path Blizzard rejected"); }
        { Fixture f; f.set(set); f.child.SpellFamilyFlags = uint64(1);
          auto arg = f.args(&f.child, PROC_EX_NORMAL_HIT, 50, &f.childCast);
          arg.procFlagsVictim = PROC_FLAG_DEAL_HARMFUL_SPELL;
          SpellProcEventEntry const* event = nullptr; f.direct(arg, event, true);
          expectRolls(1, 10, "victim path other spell remains native"); }
    }
    // Zero proc flags, unrelated proc flags, masks and OnCheckProc must still gate launch/hits.
    for (bool set : {false, true})
        for (int restriction = 0; restriction < 9; ++restriction)
        {
            Fixture f; f.set(set);
            auto& event = sSpellMgr.events.at(f.talent.Id);
            if (restriction == 0) { event.procFlags = 0; f.talent.procFlags = 0; }
            if (restriction == 1) event.procFlags = PROC_FLAG_DEAL_MELEE_SWING;
            if (restriction == 2) event.schoolMask = 0x4;
            if (restriction == 3) event.spellFamilyName = SPELLFAMILY_PRIEST;
            if (restriction == 4) event.spellFamilyMask[0] = uint64(1);
            if (restriction == 5) f.aura.mask = uint64(1);
            if (restriction == 6) f.aura.check = false;
            if (restriction == 7) f.caster.sitting = true;
            if (restriction == 8) { f.talent.EquippedItemClass = ITEM_CLASS_WEAPON; f.talent.EquippedItemSubClassMask = 1; }
            if (set) f.send(&f.child, PROC_EX_NORMAL_HIT, 50, &f.childCast); else f.launch();
            expectRolls(0, 10, "native restrictions " + std::to_string(restriction));
        }
    for (bool set : {false, true})
        for (int maskPath = 0; maskPath < 4; ++maskPath)
        {
            Fixture f; f.set(set); auto& event = sSpellMgr.events.at(f.talent.Id);
            if (maskPath == 0) event.spellFamilyMask[0] = uint64(0x80);
            if (maskPath == 1) f.aura.mask = uint64(0x80);
            if (maskPath == 2) { event.schoolMask = 0x10; f.aura.mask = uint64(1); }
            if (maskPath == 3) sSpellMgr.events.clear();
            if (set) f.send(&f.child, PROC_EX_NORMAL_HIT, 50, &f.childCast); else f.launch();
            expectRolls(1, 10, "native family/school/no-event acceptance");
        }
    { Fixture f; f.set(true); f.childCast.procced.insert(&f.aura);
      f.send(&f.child, PROC_EX_NORMAL_HIT, 50, &f.childCast); expectRolls(0, 10, "already procced aura native rejection"); }
    { Fixture f; f.set(true); f.talent.attributes.clear();
      f.send(&f.child, PROC_EX_NORMAL_HIT, 50, &f.childCast); expectRolls(0, 10, "triggered-spell native restriction"); }
    { Fixture f; f.mainSpell.attributes.clear(); f.launch(); expectRolls(0, 10, "nonchannel cannot become launch");
      f.mainSpell.SetAttribute(SPELL_ATTR_EX_IS_SELF_CHANNELED); f.launch(); expectRolls(1, 10, "native self-channel flag"); }
    for (bool set : {false, true})
    {
        Fixture f(12536, 100); f.set(set); f.holder.charges = 1;
        f.talent.EffectApplyAuraName[0] = SPELL_AURA_ADD_PCT_MODIFIER;
        f.talent.EffectMiscValue[0] = SPELLMOD_COST;
        f.launch(); f.send(&f.child, PROC_EX_NORMAL_HIT, 50, &f.childCast);
        f.send(&f.child, PROC_EX_CRITICAL_HIT, 50, &f.childCast);
        expectRolls(1, 100, "12536 cost modifier keeps native CAST_END and excludes hits");
        f.send(&f.child, PROC_EX_CAST_END);
        expectRolls(2, 100, "12536 child cast-end retains native modifier eligibility");
    }
}
void eventAndProbability()
{
    for (bool set : {false, true})
    {
        Fixture f; f.set(set); randomResult = true;
        auto& event = sSpellMgr.events.at(f.talent.Id);
        event.customChance = 7.25f; event.schoolMask = 0x10;
        event.spellFamilyName = SPELLFAMILY_MAGE; event.spellFamilyMask[0] = uint64(0x80);
        auto arg = f.args(set ? &f.child : &f.mainSpell, set ? PROC_EX_NORMAL_HIT : PROC_EX_CAST_END,
                          set ? 50 : 0, set ? &f.childCast : nullptr);
        SpellProcEventEntry const* output = nullptr;
        auto result = f.direct(arg, output);
        expect(result == Unit::SpellProcEventTriggerCheck::SPELL_PROC_TRIGGER_OK, "real method returns random success");
        expect(output == &event, "caller receives original persistent event pointer");
        expect(event.procEx == PROC_EX_NONE && output->cooldown == 1000, "original event and 1s cooldown unchanged");
        expect(event.schoolMask == 0x10 && event.spellFamilyName == SPELLFAMILY_MAGE && event.spellFamilyMask[0] == uint64(0x80), "original event constraints preserved");
        expectRolls(1, 7.25f, "custom probability");
        randomCalls.clear(); f.caster.ProcDamageAndSpellFor(arg, false);
        expectRolls(1, 7.25f, "real caller success");
        expect(f.caster.dispatchedCooldowns == std::vector<uint32>{1000}, "caller passes original 1000ms to handler boundary");
        expect(f.holder.lastCooldown == 1000 && f.holder.cooldownWrites == 1, "real caller writes original cooldown");
    }
    { Fixture f; auto& event = sSpellMgr.events.at(f.talent.Id); event.procEx = PROC_EX_IMMUNE;
      SpellProcEventEntry const* original = &event;
      auto arg = f.args(&f.mainSpell, PROC_EX_CAST_END); f.direct(arg, original);
      expectRolls(1, 10, "launch locally replaces event procEx");
      expect(original == &event && event.procEx == PROC_EX_IMMUNE, "nondefault source procEx not mutated"); }
    { Fixture f; f.caster.modOwner = &f.caster; f.caster.chanceMod = 3; f.launch(); expectRolls(1, 13, "native spell chance modifier"); }
    { Fixture f; f.holder.reduced = true; f.caster.level = 75; f.launch(); expectRolls(1, 5, "native level chance reduction"); }
    { Fixture f; sSpellMgr.events.at(f.talent.Id).ppmRate = 3; f.launch(); expectRolls(1, 10, "native PPM conversion"); }
    { Fixture f; auto arg = f.args(&f.mainSpell, PROC_EX_CAST_END); SpellProcEventEntry const* output = nullptr;
      auto result = f.direct(arg, output);
      expect(result == Unit::SpellProcEventTriggerCheck::SPELL_PROC_TRIGGER_ROLL_FAILED, "real method distinguishes failed random roll"); }
    { Fixture f; sSpellMgr.events.clear(); auto arg = f.args(&f.mainSpell, PROC_EX_CAST_END);
      SpellProcEventEntry const* output = nullptr; f.direct(arg, output);
      expect(output == nullptr, "no-event launch retains null caller pointer");
      expectRolls(1, 10, "no-event launch uses talent chance"); }
    // Successful rolls are counted independently of the downstream proc handler.
    // ProbeProc records the native caller's handoff, not actual 12536 casting/ICD.
    { Fixture f; f.set(true); randomResult = true; f.launch(); f.ticks(5, 8);
      expectRolls(40, 10, "successful rolls retain all target/tick opportunities");
      expect(f.caster.dispatchedCooldowns.size() == 40 && f.holder.lastCooldown == 1000, "native cooldown handoff retained for every successful roll"); }
}
}
int main()
{
    matrix(); boundaries(); nativePaths(); eventAndProbability();
    std::cout << "PASS " << assertions << " assertions; " << scenarios << " scenarios\n";
    std::cout << "8 ticks, targets 0/1/5/10: no set = 1/1/1/1; set = 0/8/40/80\n";
    std::cout << "Real production proc eligibility and caller executed; game world and downstream 12536 cast/ICD are stub boundaries.\n";
}
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--cxx', default='g++')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    build = args.build_dir.resolve()
    build.mkdir(parents=True, exist_ok=True)
    inputs = {}

    def read(relative):
        if relative not in inputs:
            inputs[relative] = (root / relative).read_bytes()
        return inputs[relative].decode('latin1')

    manifest = {'extracted_symbols': [], 'static_wiring': check_cast_wiring(read('src/game/Spells/Spell.cpp'))}
    chunks = [STUBS]

    def append(relative, signature, declaration=False):
        body, line = extract(read(relative), signature, declaration)
        chunks.append('\n#line {} "{}"\n{}\n'.format(line, relative, body))
        manifest['extracted_symbols'].append(relative + ' -> ' + signature)

    for name in ('SpellAttributes', 'SpellAttributesEx', 'SpellAttributesEx2', 'SpellAttributesEx3',
                 'SpellAttributesEx4', 'SpellAttributesEx5', 'SpellAttributesEx6', 'SpellModOp'):
        append('src/game/Spells/SpellDefines.h', 'enum ' + name, True)
    for relative, names in (
            ('src/game/Server/DBCEnums.h', ('SpellEffectIndex', 'SpellFamily')),
            ('src/game/Spells/SpellAuraDefines.h', ('AuraType',)),
            ('src/game/Spells/SpellEffectDefines.h', ('SpellEffects',)),
            ('src/game/Entities/ObjectGuid.h', ('TypeID',)),
            ('src/game/Entities/ItemPrototype.h', ('ItemClass',)),
            ('src/game/Entities/Player.h', ('EquipmentSlots',)),
            ('src/game/Globals/SharedDefines.h', ('WeaponAttackType', 'SpellSchools', 'SpellSchoolMask')),
            ('src/game/Spells/SpellMgr.h', ('ProcFlags', 'ProcFlagsEx'))):
        for name in names:
            append(relative, 'enum ' + name, True)
    for relative, name in (('src/game/Server/DBCEnums.h', 'MAX_EFFECT_INDEX'),
                           ('src/game/Entities/Player.h', 'INVENTORY_SLOT_BAG_0')):
        found = re.search(r'^#define\s+' + name + r'\s+[^\n]+', read(relative), re.M)
        assert found, name
        chunks.append(found.group() + '\n')
    # SpellProcEventEntry is declared before the surrounding stub classes.
    prefix, rest = ENVIRONMENT.split('struct SpellEntry', 1)
    chunks.append(prefix)
    append('src/game/Spells/SpellMgr.h', 'struct SpellProcEventEntry', True)
    chunks.append('struct SpellEntry' + rest)
    append('src/game/Spells/UnitAuraProcHandler.cpp', 'struct ProcTriggeredData', True)
    chunks.append('using ProcTriggeredVector = std::vector<ProcTriggeredData>;\n')
    append('src/game/Spells/UnitAuraProcHandler.cpp', 'ProcExecutionData::ProcExecutionData')
    append('src/game/Spells/SpellMgr.h', 'inline bool IsEffectHandledImmediatelySpellLaunch')
    append('src/game/Spells/SpellMgr.h', 'inline bool IsChanneledSpell')
    # This production switch deliberately falls through from modifier to damage
    # auras. Keep its body exact while exempting only this known warning.
    chunks.append('#pragma GCC diagnostic push\n#pragma GCC diagnostic ignored "-Wimplicit-fallthrough"\n')
    append('src/game/Spells/SpellMgr.cpp', 'bool IsCastEndProcModifierAura')
    chunks.append('#pragma GCC diagnostic pop\n')
    append('src/game/Spells/SpellMgr.cpp', 'bool SpellMgr::IsSpellProcEventCanTriggeredBy')
    append('src/game/Spells/SpellAuras.cpp', 'bool Aura::CanProcFrom')
    append('src/game/Spells/UnitAuraProcHandler.cpp', 'static bool IsBlizzardArcaneConcentration')
    append('src/game/Spells/UnitAuraProcHandler.cpp', 'Unit::SpellProcEventTriggerCheck Unit::IsTriggeredAtSpellProcEvent')
    append('src/game/Spells/UnitAuraProcHandler.cpp', 'void Unit::ProcDamageAndSpellFor')
    chunks.append('\n#line 1 "BlizzardClearcastingTest.fixture.cpp"\n' + CASES)
    cpp = build / 'blizzard_clearcasting.cpp'
    binary = build / 'blizzard_clearcasting_test'
    cpp.write_text('\n'.join(chunks), encoding='utf-8')
    manifest['source_sha256'] = {name: hashlib.sha256(data).hexdigest() for name, data in inputs.items()}
    command = [args.cxx, '-std=c++17', '-Wall', '-Wextra', '-Werror', '-O1', '-g',
               '-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-fno-pie', '-no-pie',
               str(cpp), '-o', str(binary)]
    manifest['compile_command'] = command
    subprocess.run(command, check=True)
    env = os.environ.copy()
    env['ASAN_OPTIONS'] = 'detect_leaks=1:halt_on_error=1'
    env['UBSAN_OPTIONS'] = 'halt_on_error=1:print_stacktrace=1'
    result = subprocess.run([str(binary)], check=True, text=True, stdout=subprocess.PIPE, env=env)
    manifest['result'] = result.stdout
    manifest['limits'] = 'Offline source extraction: world/spell execution and downstream 12536 proc/ICD handler are stubs; cast wiring is static.'
    (build / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    (build / 'result.log').write_text(result.stdout + 'Static accepted-cast wiring: {} checks passed\n'.format(len(manifest['static_wiring'])), encoding='utf-8')
    print(result.stdout, end='')
    print('Static accepted-cast wiring: {} checks passed'.format(len(manifest['static_wiring'])))
    print('Manifest: ' + str(build / 'manifest.json'))


if __name__ == '__main__':
    main()
