/* This file is part of the ScriptDev2 Project. See AUTHORS file for Copyright information
 * This program is free software; you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation; either version 2 of the License, or
 * (at your option) any later version.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program; if not, write to the Free Software
 * Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  USA
 */

/* ScriptData
SDName: Instance_Zulaman
SD%Complete: 50
SDComment: Support for Quests and Mini-Events still TODO
SDCategory: Zul'Aman
EndScriptData */

#include "AI/ScriptDevAI/include/sc_common.h"
#include "zulaman.h"
#include "Entities/Pet.h"
#include "Movement/MoveSpline.h"
#include "MotionGenerators/WaypointManager.h"
#include "Globals/ObjectMgr.h"
#include "Maps/MapPersistentStateMgr.h"
#include "Maps/SpawnManager.h"

namespace
{
    constexpr uint32 BearWaveResetDelay = 5000;

    uint8 BearWaveForSpawn(uint32 entry, float z)
    {
        switch (entry)
        {
            case NPC_MEDICINE_MAN:
            case NPC_TRIBES_MAN:
            case NPC_WARBRINGER:
            case NPC_AXETHROWER:
                if (z > 10.0f && z < 15.0f) return 0;
                if (z > 25.0f && z < 30.0f) return 1;
                if (z > 40.0f && z < 41.0f) return 2;
                if (z > 41.0f) return 3;
                break;
        }
        return MAX_BEAR_WAVES;
    }
}

instance_zulaman::instance_zulaman(Map* map) : ScriptedInstance(map),
    m_startCheck(false),
    m_uiEventTimer(MINUTE * IN_MILLISECONDS),
    m_uiBearEventPhase(0),
    m_isBearPhaseInProgress(false),
    m_bearEventResetCooldown(0),
    m_spiritFadeTimer(0)
{
    Initialize();
}

void instance_zulaman::Initialize()
{
    memset(&m_auiEncounter, 0, sizeof(m_auiEncounter));
    memset(&m_auiRandVendor, 0, sizeof(m_auiRandVendor));
    instance->GetVariableManager().SetVariableData(WORLD_STATE_ZUL_AMAN_EVENT_RUN_IS_ACTIVE, true, 0, 0);
    instance->GetVariableManager().SetVariableData(WORLD_STATE_ZUL_AMAN_TIME_COUNTER, true, 0, 0);
    instance->GetVariableManager().SetVariable(WORLD_STATE_CUSTOM_SPAWN_MALACRASS, 0);
}

bool instance_zulaman::IsEncounterInProgress() const
{
    // Skip Time-Event and Time-Event timer
    for (uint8 i = 1; i < TYPE_RUN_EVENT_TIME - 1; ++i)
    {
        if (m_auiEncounter[i] == IN_PROGRESS)
            return true;
    }

    return false;
}

void instance_zulaman::OnPlayerEnter(Player* /*player*/)
{
    if (m_startCheck)
        return;

    m_startCheck = true;

    if (GetKilledPreBosses() == 4 && GetData(TYPE_MALACRASS) != DONE)
        SpawnMalacrass();
}

void instance_zulaman::OnCreatureCreate(Creature* creature)
{
    switch (creature->GetEntry())
    {
        case NPC_AKILZON:
        case NPC_HALAZZI:
        case NPC_NALORAKK:
        case NPC_JANALAI:
        case NPC_MALACRASS:
        case NPC_ZULJIN:
        case NPC_HARRISON:
        case NPC_BEAR_SPIRIT:
        case NPC_EAGLE_SPIRIT:
        case NPC_LYNX_SPIRIT:
        case NPC_DRAGONHAWK_SPIRIT:
        // Insert Malacrass companions here for better handling
        case NPC_ALYSON:
        case NPC_THURG:
        case NPC_SLITHER:
        case NPC_RADAAN:
        case NPC_GAZAKROTH:
        case NPC_FENSTALKER:
        case NPC_DARKHEART:
        case NPC_KORAGG:
            m_npcEntryGuidStore[creature->GetEntry()] = creature->GetObjectGuid();
            break;        
        // Akil'zon gauntlet 
        case NPC_TEMPEST:
            if (creature->GetPositionZ() > 50.0f) // excludes Tempest in Malacrass trash
                sAkilzonTrashGuidSet.insert(creature->GetObjectGuid());
            break;
        case NPC_LOOKOUT:
            m_npcEntryGuidStore[creature->GetEntry()] = creature->GetObjectGuid();
        case NPC_PROTECTOR:
        case NPC_WIND_WALKER:
            if (creature->GetPositionZ() > 26.0f) // excludes Wind Walker in first patrol
                sAkilzonTrashGuidSet.insert(creature->GetObjectGuid());
            break;

        case NPC_TANZAR:      m_aEventNpcInfo[INDEX_NALORAKK].npGuid = creature->GetObjectGuid(); break;
        case NPC_KRAZ:        m_aEventNpcInfo[INDEX_JANALAI].npGuid =  creature->GetObjectGuid(); break;
        case NPC_ASHLI:       m_aEventNpcInfo[INDEX_HALAZZI].npGuid =  creature->GetObjectGuid(); break;
        case NPC_HARKOR:      m_aEventNpcInfo[INDEX_AKILZON].npGuid =  creature->GetObjectGuid(); break;

        case NPC_MEDICINE_MAN:
        case NPC_TRIBES_MAN:
        case NPC_WARBRINGER:
        case NPC_AXETHROWER:
            if (creature->GetDbGuid() && BearWaveForSpawn(creature->GetEntry(), creature->GetPositionZ()) < MAX_BEAR_WAVES)
                creature->SetFlag(UNIT_FIELD_FLAGS, UNIT_FLAG_IMMUNE_TO_NPC | UNIT_FLAG_IMMUNE_TO_PLAYER);
            break;
        case NPC_WORLD_TRIGGER:
            if (creature->GetOrientation() > 2.7f)
                sHutTriggerGuidSet.insert(creature->GetObjectGuid());
            else
                sDrumTriggerGuidSet.insert(creature->GetObjectGuid());
            break;
        case NPC_DRAGONHAWK_EGG:
            creature->SetCorpseDelay(5);
            break;
        case NPC_AMANISHI_GUARDIAN:
            if (creature->GetPositionZ() > 43.f) // only 2 involved with opening RP event in total
            {
                // choose which one will speak and attack Harrison
                if (creature->GetPositionX() > 130.0f)
                    m_GongGuardianAttackerGuid = creature->GetObjectGuid();
                sGongGuardianGuidSet.insert(creature->GetObjectGuid());
                creature->SetImmuneToPlayer(true);
            }
            break;
    }
}

void instance_zulaman::OnCreatureDeath(Creature* creature)
{
    m_akilzonGauntletSummons.erase(creature->GetObjectGuid());
    switch (creature->GetEntry())
    {
        case NPC_TEMPEST:
            if (sAkilzonTrashGuidSet.count(creature->GetObjectGuid()))
                SetData(TYPE_AKILZON_GAUNTLET, DONE);
            break;
        case NPC_MEDICINE_MAN:
        case NPC_TRIBES_MAN:
        case NPC_WARBRINGER:
        case NPC_AXETHROWER:
        {
            if (m_uiBearEventPhase >= MAX_BEAR_WAVES || !m_isBearPhaseInProgress || !m_bearWavePrepared)
                return;
            auto const& spawns = m_bearWaveSpawns[m_uiBearEventPhase];
            uint32 const spawn = creature->GetDbGuid();
            if (!spawns.count(spawn) || !m_bearWaveKills.insert(spawn).second || m_bearWaveKills.size() != spawns.size())
                return;
            ++m_uiBearEventPhase;
            m_bearWavePrepared = false;
            m_bearWaveKills.clear();
            m_bearWaveRequester.Clear();
            SaveInstanceState();
            if (Creature* boss = GetSingleCreatureFromStorage(NPC_NALORAKK))
            {
                if (m_uiBearEventPhase == MAX_BEAR_WAVES)
                    boss->RemoveFlag(UNIT_FIELD_FLAGS, UNIT_FLAG_IMMUNE_TO_NPC | UNIT_FLAG_IMMUNE_TO_PLAYER);
                else
                {
                    auto const& next = aBearEventInfo[m_uiBearEventPhase];
                    DoScriptText(SAY_RUN_BACK, boss);
                    boss->SetWalk(false);
                    boss->GetMotionMaster()->MovePoint(BearWavePoint, next.x, next.y, next.z);
                }
            }
            break;
        }
    }
}

void instance_zulaman::ResetAkilzonGauntlet()
{
    // Stop spawning before cleanup: evade/despawn callbacks may reenter this instance.
    m_auiEncounter[TYPE_AKILZON_GAUNTLET] = NOT_STARTED;
    m_akilzonGauntletResetPending = false;
    GuidSet summons;
    summons.swap(m_akilzonGauntletSummons);

    for (ObjectGuid guid : summons)
        if (Creature* creature = instance->GetAnyTypeCreature(guid))
        {
            if (creature->IsPet())
                static_cast<Pet*>(creature)->Unsummon(PET_SAVE_AS_DELETED);
            else
                creature->ForcedDespawn();
        }

    for (ObjectGuid guid : sAkilzonTrashGuidSet)
    {
        Creature* creature = instance->GetCreature(guid);
        if (!creature)
            continue;

        if (!creature->IsAlive())
            creature->Respawn();
        else
            creature->AI()->EnterEvadeMode(); // Also resets Tempest timers/guardians and returns the lookout home.
    }
}

void instance_zulaman::CheckAkilzonGauntletEvade()
{
    if (!m_akilzonGauntletResetPending)
        return;

    m_akilzonGauntletResetPending = false;
    if (GetData(TYPE_AKILZON_GAUNTLET) != IN_PROGRESS && GetData(TYPE_AKILZON_GAUNTLET) != SPECIAL)
        return;

    // A single mob leashing must not reset the encounter while the party is still fighting it.
    for (ObjectGuid guid : sAkilzonTrashGuidSet)
        if (Creature* creature = instance->GetCreature(guid))
            if (creature->IsAlive() && creature->IsInCombat())
                return;

    for (ObjectGuid guid : m_akilzonGauntletSummons)
        if (Creature* creature = instance->GetAnyTypeCreature(guid))
            if (creature->IsAlive() && creature->IsInCombat())
                return;

    SetData(TYPE_AKILZON_GAUNTLET, NOT_STARTED);
}

void instance_zulaman::OnCreatureDespawn(Creature* creature)
{
    m_akilzonGauntletSummons.erase(creature->GetObjectGuid());
}

void instance_zulaman::OnCreatureEvade(Creature* creature)
{
    // Defer until the other mobs have also processed their combat exits this update.
    if ((GetData(TYPE_AKILZON_GAUNTLET) == IN_PROGRESS || GetData(TYPE_AKILZON_GAUNTLET) == SPECIAL) &&
        (sAkilzonTrashGuidSet.count(creature->GetObjectGuid()) || m_akilzonGauntletSummons.count(creature->GetObjectGuid())))
        m_akilzonGauntletResetPending = true;

    switch (creature->GetEntry())
    {
        case NPC_MEDICINE_MAN:
        case NPC_TRIBES_MAN:
        case NPC_WARBRINGER:
        case NPC_AXETHROWER:
            if (m_uiBearEventPhase >= MAX_BEAR_WAVES || !m_isBearPhaseInProgress || !m_bearWavePrepared
                || !m_bearWaveSpawns[m_uiBearEventPhase].count(creature->GetDbGuid())
                || m_bearWaveKills.count(creature->GetDbGuid()))
                return;

            m_isBearPhaseInProgress = false;
            m_bearWavePrepared = false;
            m_bearWavePreparePending = true;
            m_bearWaveResetPending = true;
            m_bearEventResetCooldown = BearWaveResetDelay;
            sLog.outString("[ZA] Bear wave %u reset queued after evade of entry %u", m_uiBearEventPhase, creature->GetEntry());
            break;
        case NPC_REINFORCEMENT:
            creature->ForcedDespawn(10000);
            break;
    }
}

void instance_zulaman::OnCreatureRespawn(Creature* creature)
{
	switch (creature->GetEntry())
	{
        case NPC_NALORAKK:
            if (GetData(TYPE_NALORAKK) != DONE)
            {
                if (m_uiBearEventPhase != 0)
                    m_bearRestorePosition = true;
                if (m_uiBearEventPhase < MAX_BEAR_WAVES || m_bearRestorePosition)
                    creature->SetFlag(UNIT_FIELD_FLAGS, UNIT_FLAG_IMMUNE_TO_NPC | UNIT_FLAG_IMMUNE_TO_PLAYER);
            }
            break;
        case NPC_MEDICINE_MAN:
        case NPC_TRIBES_MAN:
        case NPC_WARBRINGER:
        case NPC_AXETHROWER:
            if (CreatureData const* data = sObjectMgr.GetCreatureData(creature->GetDbGuid()))
                if (BearWaveForSpawn(creature->GetEntry(), data->posZ) < MAX_BEAR_WAVES)
                    creature->SetFlag(UNIT_FIELD_FLAGS, UNIT_FLAG_IMMUNE_TO_NPC | UNIT_FLAG_IMMUNE_TO_PLAYER);
            break;
		case NPC_HATCHLING:
			if (Creature * janalai = GetSingleCreatureFromStorage(NPC_JANALAI))
				janalai->AI()->JustSummoned(creature);
			break;
        case NPC_WORLD_TRIGGER_NOT_IMMUNE_PC:
            creature->SetCanEnterCombat(false);
            creature->AI()->SetReactState(REACT_PASSIVE);
            creature->AI()->SetCombatMovement(false);
            break;
        case NPC_REINFORCEMENT:
            creature->SetInCombatWithZone();
            break;
	}
}

void instance_zulaman::OnObjectCreate(GameObject* pGo)
{
    switch (pGo->GetEntry())
    {
        case GO_STRANGE_GONG:
            break;
        case GO_MASSIVE_GATE:
            // The gate needs to be opened even if the event is still in progress
            if (m_auiEncounter[TYPE_EVENT_RUN] == DONE || m_auiEncounter[TYPE_EVENT_RUN] == FAIL || m_auiEncounter[TYPE_EVENT_RUN] == IN_PROGRESS)
                pGo->SetGoState(GO_STATE_ACTIVE);
            break;
        case GO_WIND_DOOR:
            break;
        case GO_LYNX_TEMPLE_ENTRANCE:
            break;
        case GO_LYNX_TEMPLE_EXIT:
            if (m_auiEncounter[TYPE_HALAZZI] == DONE)
                pGo->SetGoState(GO_STATE_ACTIVE);
            break;
        case GO_HEXLORD_ENTRANCE:
            if (GetKilledPreBosses() == 4)
                pGo->SetGoState(GO_STATE_ACTIVE);
            break;
        case GO_WOODEN_DOOR:
            if (m_auiEncounter[TYPE_MALACRASS] == DONE)
                pGo->RemoveFlag(GAMEOBJECT_FLAGS, GO_FLAG_LOCKED);
            break;
        case GO_FIRE_DOOR:
            break;
        case GO_HARKORS_CAGE:
            break;
        case GO_DWARF_LOOT_BOX:
            break;
        case GO_DWARF_HAMMER:
            break;
        case GO_HARKORS_SATCHEL:
            break;
        case GO_TANZARS_CAGE:
            break;
        case GO_TANZARS_TRUNK:
            break;
        case GO_KRAZS_CAGE:
            break;
        case GO_KRAZS_CHEST:
            break;
        case GO_KRAZS_PACKAGE:
            break;
        case GO_ASHLIS_CAGE:
            break;
        case GO_ASHLIS_BAG:
            break;
        case GO_HARKORS_BREW_KEG:
            break;
        case GO_AMANI_DRUM:
            break;
        case GO_ALTAR_TORCH_EAGLE_GOD:
            if (m_auiEncounter[TYPE_AKILZON] == DONE)
                pGo->SetGoState(GO_STATE_ACTIVE);
            break;
        case GO_ALTAR_TORCH_DRAGONHAWK_GOD:
            if (m_auiEncounter[TYPE_JANALAI] == DONE)
                pGo->SetGoState(GO_STATE_ACTIVE);
            break;
        case GO_ALTAR_TORCH_LYNX_GOD:
            if (m_auiEncounter[TYPE_HALAZZI] == DONE)
                pGo->SetGoState(GO_STATE_ACTIVE);
            break;
        case GO_ALTAR_TORCH_BEAR_GOD:
            if (m_auiEncounter[TYPE_NALORAKK] == DONE)
                pGo->SetGoState(GO_STATE_ACTIVE);
            break;
        default:
            return;
    }
    m_goEntryGuidStore[pGo->GetEntry()] = pGo->GetObjectGuid();
}

void instance_zulaman::SetData(uint32 type, uint32 data)
{
    debug_log("SD2: Instance Zulaman: SetData received for type %u with data %u", type, data);

    switch (type)
    {
        case TYPE_EVENT_RUN:
            if (data == SPECIAL)
            {
                m_auiEncounter[TYPE_EVENT_RUN] = data;
                if (GameObject * gong = GetSingleGameObjectFromStorage(GO_STRANGE_GONG))
                    gong->SetFlag(GAMEOBJECT_FLAGS, GO_FLAG_NO_INTERACT);
                if (Creature * harrisonJones = GetSingleCreatureFromStorage(NPC_HARRISON))
                    harrisonJones->AI()->SendAIEvent(AI_EVENT_CUSTOM_A, harrisonJones, harrisonJones);
                return;
            }
            if (data == IN_PROGRESS)
            {
                DoTimeRunSay(RUN_START);
                SetDoorStateExplicit(instance, GO_MASSIVE_GATE, true);
                if (m_auiEncounter[TYPE_RUN_EVENT_TIME])
                    SetData(TYPE_RUN_EVENT_TIME, m_auiEncounter[TYPE_RUN_EVENT_TIME]);
                else
                    SetData(TYPE_RUN_EVENT_TIME, 20);   // 20 Minutes as default time

                static_cast<DungeonMap*>(instance)->PermBindAllPlayers();
            }
            if (data == FAIL)
            {
                DoTimeRunSay(RUN_FAIL);
                // Kill remaining Event NPCs
                for (auto& i : m_aEventNpcInfo)
                {
                    // Not yet rescued, so too late
                    if (!i.uiSavePosition)
                    {
                        if (Creature* creature = instance->GetCreature(i.npGuid))
                            creature->ForcedDespawn();
                    }
                }
            }
            if (data == DONE)
                DoTimeRunSay(RUN_DONE);
            m_auiEncounter[type] = data;
            instance->GetVariableManager().SetVariable(WORLD_STATE_ZUL_AMAN_EVENT_RUN_IS_ACTIVE, data == IN_PROGRESS);
            break;
        case TYPE_AKILZON:
            if (m_akilzonRain)
                ChangeWeather(false);
            if (data != IN_PROGRESS) // start is done with delay in boss script
                SetDoorStateExplicit(instance, GO_WIND_DOOR, true);
            if (data == DONE)
            {
                SetDoorStateExplicit(instance, GO_ALTAR_TORCH_EAGLE_GOD, true);
                if (m_auiEncounter[TYPE_EVENT_RUN] == IN_PROGRESS)
                {
                    m_auiEncounter[TYPE_RUN_EVENT_TIME] += 10; // Add 10 minutes
                    SetData(TYPE_RUN_EVENT_TIME, m_auiEncounter[TYPE_RUN_EVENT_TIME]);
                    DoChestEvent(INDEX_AKILZON);
                }
            }
            m_auiEncounter[type] = data;
            break;
        case TYPE_NALORAKK:
            m_bearCharge = {};
            if (data == DONE)
            {
                SetDoorStateExplicit(instance, GO_ALTAR_TORCH_BEAR_GOD, true);
                if (m_auiEncounter[TYPE_EVENT_RUN] == IN_PROGRESS)
                {
                    m_auiEncounter[TYPE_RUN_EVENT_TIME] += 15; // Add 15 minutes
                    SetData(TYPE_RUN_EVENT_TIME, m_auiEncounter[TYPE_RUN_EVENT_TIME]);
                    DoChestEvent(INDEX_NALORAKK);
                }
            }
            m_auiEncounter[type] = data;
            break;
        case TYPE_JANALAI:
            m_janalaiHatchers[0] = ObjectGuid();
            m_janalaiHatchers[1] = ObjectGuid();
            m_janalaiHatchingFinished = false;
            m_janalaiHatcherReleased = false;
            SetJanalaiHatchedEggs(0, 0);
            ResetJanalaiHatcherWaves();
            if (data == DONE)
            {
                SetDoorStateExplicit(instance, GO_ALTAR_TORCH_DRAGONHAWK_GOD, true);
                if (m_auiEncounter[TYPE_EVENT_RUN] == IN_PROGRESS)
                    DoChestEvent(INDEX_JANALAI);
            }
            m_auiEncounter[type] = data;
            break;
        case TYPE_HALAZZI:
            SetDoorStateExplicit(instance, GO_LYNX_TEMPLE_ENTRANCE, data != IN_PROGRESS);
            if (data == DONE)
            {
                SetDoorStateExplicit(instance, GO_ALTAR_TORCH_LYNX_GOD, true);
                SetDoorStateExplicit(instance, GO_LYNX_TEMPLE_EXIT, true);
                if (m_auiEncounter[TYPE_EVENT_RUN] == IN_PROGRESS)
                    DoChestEvent(INDEX_HALAZZI);
            }
            m_auiEncounter[type] = data;
            break;
        case TYPE_MALACRASS:
            SetDoorStateExplicit(instance, GO_HEXLORD_ENTRANCE, data != IN_PROGRESS);
            if (data == DONE)
                if (GameObject* pDoor = GetSingleGameObjectFromStorage(GO_WOODEN_DOOR))
                    pDoor->RemoveFlag(GAMEOBJECT_FLAGS, GO_FLAG_LOCKED);
            m_auiEncounter[type] = data;
            if (data == FAIL || data == DONE)
                if (Creature* malacrass = GetSingleCreatureFromStorage(NPC_MALACRASS))
                    malacrass->AI()->SendAIEvent(AI_EVENT_CUSTOM_A, malacrass, malacrass);
            break;
        case TYPE_ZULJIN:
            m_auiEncounter[type] = data;
            if (data != IN_PROGRESS) // start is done with delay in boss script
                SetDoorStateExplicit(instance, GO_FIRE_DOOR, true);
            if (data == DONE)
            {
                if (Creature* pTanzar = instance->GetCreature(m_aEventNpcInfo[INDEX_NALORAKK].npGuid))
                {
                    if (pTanzar->IsAlive())
                    {
                        pTanzar->HandleEmoteState(EMOTE_ONESHOT_NONE);
                        pTanzar->NearTeleportTo(129.8052f, 807.7782f, 33.37591f, 4.7f);
                        pTanzar->GetMotionMaster()->MoveWaypoint(1, 3, 1000);
                    }
                }
                if (Creature* pHarkor = instance->GetCreature(m_aEventNpcInfo[INDEX_AKILZON].npGuid))
                {
                    if (pHarkor->IsAlive())
                    {
                        pHarkor->NearTeleportTo(130.8155f, 809.079f, 33.37591f, 4.7f);
                        pHarkor->GetMotionMaster()->MoveWaypoint(1, 3, 1000);
                    }
                }
                if (Creature* pAshli = instance->GetCreature(m_aEventNpcInfo[INDEX_HALAZZI].npGuid))
                {
                    if (pAshli->IsAlive())
                    {
                        pAshli->NearTeleportTo(137.0035f, 814.2776f, 33.37591f, 4.7f);
                        pAshli->GetMotionMaster()->MoveWaypoint(1, 3, 1000);
                    }
                }
            }
            
            break;
        case TYPE_TANZAR:
        case TYPE_KRAZ:
        case TYPE_ASHLI:
        case TYPE_HARKOR:
            m_auiEncounter[type] = data;
            break;
        case TYPE_RUN_EVENT_TIME:
            m_auiEncounter[type] = data;
            instance->GetVariableManager().SetVariable(WORLD_STATE_ZUL_AMAN_TIME_COUNTER, data);
            break;
        case TYPE_AKILZON_GAUNTLET:
            if (data == NOT_STARTED && (m_auiEncounter[type] == IN_PROGRESS || m_auiEncounter[type] == SPECIAL))
            {
                ResetAkilzonGauntlet();
                return;
            }
            m_auiEncounter[type] = data;
            return;
        case TYPE_RAND_VENDOR_1:
            m_auiRandVendor[0] = data;
            break;
        case TYPE_RAND_VENDOR_2:
            m_auiRandVendor[1] = data;
            break;
        default:
            script_error_log("Instance Zulaman: ERROR SetData = %u for type %u does not exist/not implemented.", type, data);
            return;
    }

    if (data == DONE && GetKilledPreBosses() == 4 && (type == TYPE_AKILZON || type == TYPE_NALORAKK || type == TYPE_JANALAI || type == TYPE_HALAZZI))
    {
        SetDoorStateExplicit(instance, GO_HEXLORD_ENTRANCE, true);
        if (m_auiEncounter[TYPE_EVENT_RUN] == IN_PROGRESS)
            SetData(TYPE_EVENT_RUN, DONE);
        SpawnMalacrass();
    }

    if (data == DONE || type == TYPE_RUN_EVENT_TIME || type == TYPE_EVENT_RUN)
        SaveInstanceState();
}

void instance_zulaman::SaveInstanceState()
{
    OUT_SAVE_INST_DATA;
    std::ostringstream saveStream;
    for (unsigned i = 0; i < TYPE_AKILZON_GAUNTLET; ++i)
        saveStream << m_auiEncounter[i] << ' ';
    saveStream << uint32(m_uiBearEventPhase);
    m_strInstData = saveStream.str();
    SaveToDB();
    OUT_SAVE_INST_DATA_COMPLETE;
}

void instance_zulaman::Load(const char* chrIn)
{
    if (!chrIn)
    {
        OUT_LOAD_INST_DATA_FAIL;
        return;
    }

    OUT_LOAD_INST_DATA(chrIn);

    std::istringstream loadStream(chrIn);
    loadStream >> m_auiEncounter[0] >> m_auiEncounter[1] >> m_auiEncounter[2] >> m_auiEncounter[3]
               >> m_auiEncounter[4] >> m_auiEncounter[5] >> m_auiEncounter[6] >> m_auiEncounter[7]
               >> m_auiEncounter[8] >> m_auiEncounter[9] >> m_auiEncounter[10] >> m_auiEncounter[11];

    uint32 savedBearPhase = 0;
    if (GetData(TYPE_NALORAKK) == DONE)
        m_uiBearEventPhase = MAX_BEAR_WAVES;
    else if (loadStream >> savedBearPhase && savedBearPhase <= MAX_BEAR_WAVES)
        m_uiBearEventPhase = uint8(savedBearPhase);
    m_bearRestorePosition = m_uiBearEventPhase != 0 && GetData(TYPE_NALORAKK) != DONE;

    // Skip m_encounter[7], to start the time event properly if needed
    for (uint8 i = 0; i < MAX_ZULAMAN_ENCOUNTERS - 1; ++i)
    {
        if (m_auiEncounter[i] == IN_PROGRESS)
            m_auiEncounter[i] = NOT_STARTED;
    }

    // Restart TYPE_EVENT_RUN if was already started
    if (m_auiEncounter[TYPE_RUN_EVENT_TIME] != 0 && m_auiEncounter[TYPE_EVENT_RUN] != DONE && m_auiEncounter[TYPE_EVENT_RUN] != FAIL)
        SetData(TYPE_EVENT_RUN, IN_PROGRESS);
    if (GetData(TYPE_AKILZON) == DONE)
        SetData(TYPE_AKILZON_GAUNTLET, DONE);

    OUT_LOAD_INST_DATA_COMPLETE;
}

uint32 instance_zulaman::GetData(uint32 type) const
{
    switch (type)
    {
        case TYPE_EVENT_RUN:
        case TYPE_AKILZON:
        case TYPE_NALORAKK:
        case TYPE_JANALAI:
        case TYPE_HALAZZI:
        case TYPE_ZULJIN:
        case TYPE_MALACRASS:
        case TYPE_RUN_EVENT_TIME:
        case TYPE_TANZAR:
        case TYPE_KRAZ:
        case TYPE_ASHLI:
        case TYPE_HARKOR:
        case TYPE_AKILZON_GAUNTLET:
            return m_auiEncounter[type];
        case TYPE_RAND_VENDOR_1: return m_auiRandVendor[0];
        case TYPE_RAND_VENDOR_2: return m_auiRandVendor[1];
        default:
            return 0;
    }
}

bool instance_zulaman::CanStartBearWave() const
{
    return m_uiBearEventPhase < MAX_BEAR_WAVES && !m_isBearPhaseInProgress
        && !m_bearRestorePosition && !m_bearEventResetCooldown && GetData(TYPE_NALORAKK) != DONE;
}

void instance_zulaman::TryStartBearWave(Creature* boss, Player* player)
{
    if (!CanStartBearWave() || !boss || !boss->IsAlive() || !player || !player->IsAlive() || player->IsGameMaster())
        return;
    auto const& wave = aBearEventInfo[m_uiBearEventPhase];
    if (!boss->IsWithinDistInMap(player, wave.aggroDist))
        return;
    m_bearWaveRequester = player->GetObjectGuid();
    if (SendNextBearWave())
        DoScriptText(wave.yellId, boss);
}

void instance_zulaman::LoadBearSpawns()
{
    if (m_bearSpawnsLoaded)
        return;
    auto const& spawnEntries = sObjectMgr.GetCreatureSpawnEntry();
    auto collect = [this, &spawnEntries](CreatureDataPair const& spawn)
    {
        CreatureData const& data = spawn.second;
        if (data.mapid == instance->GetId() && (data.spawnMask & (1u << instance->GetDifficulty()))
            && data.IsNotPartOfPoolOrEvent())
        {
            if (data.id == NPC_NALORAKK)
                m_bearBossSpawn = spawn.first;
            uint8 phase = BearWaveForSpawn(data.id, data.posZ);
            if (!data.id)
            {
                // Some waves roll either of two bear-trash entries at the same DB spawn.
                auto const entries = spawnEntries.find(spawn.first);
                if (entries != spawnEntries.end() && !entries->second.second.empty())
                {
                    auto const& choices = entries->second.second;
                    uint8 const choicePhase = BearWaveForSpawn(choices.front(), data.posZ);
                    if (std::all_of(choices.begin(), choices.end(), [&](uint32 entry)
                        { return BearWaveForSpawn(entry, data.posZ) == choicePhase; }))
                        phase = choicePhase;
                }
            }
            if (phase < MAX_BEAR_WAVES)
                m_bearWaveSpawns[phase].insert(spawn.first);
        }
        return false;
    };
    sObjectMgr.DoCreatureData(collect);
    m_bearSpawnsLoaded = true;
}

void instance_zulaman::PrepareBearWave()
{
    LoadBearSpawns();
    bool const resetLiving = m_bearWaveResetPending;
    m_bearWaveKills.clear();
    for (uint32 spawn : m_bearWaveSpawns[m_uiBearEventPhase])
    {
        CreatureData const* data = sObjectMgr.GetCreatureData(spawn);
        if (!data)
            continue;
        instance->ForceLoadGrid(data->posX, data->posY);
        Creature* member = instance->GetCreature(spawn);
        if (member && member->IsAlive())
        {
            if (!resetLiving)
                continue;
            member->SetFlag(UNIT_FIELD_FLAGS, UNIT_FLAG_IMMUNE_TO_NPC | UNIT_FLAG_IMMUNE_TO_PLAYER);
            member->ForcedDespawn();
        }
        if (member)
            member->Respawn();
        else
            instance->GetSpawnManager().RespawnCreature(spawn, 0);
    }
    m_bearWavePrepared = true;
    m_bearWavePreparePending = false;
    m_bearWaveResetPending = false;
}

bool instance_zulaman::SendNextBearWave()
{
    if (!CanStartBearWave())
        return false;
    if (!m_bearWavePrepared)
    {
        m_bearWavePreparePending = true;
        return false;
    }

    auto const& spawns = m_bearWaveSpawns[m_uiBearEventPhase];
    if (spawns.empty())
        return false;
    Creature* mainGuy = nullptr;
    std::vector<Creature*> members;
    for (uint32 spawn : spawns)
    {
        Creature* member = instance->GetCreature(spawn);
        if (!member || !member->IsAlive() || !member->IsInWorld())
            return false;
        members.push_back(member);
        WaypointPathOrigin origin = PATH_NO_PATH;
        if (!mainGuy && sWaypointMgr.GetDefaultPath(0, spawn, &origin) && origin == PATH_FROM_GUID)
            mainGuy = member;
    }

    m_isBearPhaseInProgress = true;
    for (Creature* member : members)
        member->RemoveFlag(UNIT_FIELD_FLAGS, UNIT_FLAG_IMMUNE_TO_NPC | UNIT_FLAG_IMMUNE_TO_PLAYER);
    if (mainGuy)
    {
        mainGuy->SetWalk(false);
        mainGuy->GetMotionMaster()->MoveWaypoint();
        for (Creature* member : members)
            if (member != mainGuy)
                member->GetMotionMaster()->MoveFollow(mainGuy, member->GetDistance(mainGuy, true, DIST_CALC_COMBAT_REACH), member->GetAngle(mainGuy), true);
    }
    return true;
}

void instance_zulaman::BearWavePositionReached(Creature* boss)
{
    if (!m_uiBearEventPhase || m_uiBearEventPhase >= MAX_BEAR_WAVES)
        return;
    auto const& checkpoint = aBearEventInfo[m_uiBearEventPhase];
    boss->SetFacingTo(checkpoint.ori);
    boss->SetRespawnCoord(checkpoint.x, checkpoint.y, checkpoint.z, checkpoint.ori);
    m_isBearPhaseInProgress = false;
}

bool instance_zulaman::CheckConditionCriteriaMeet(Player const* player, uint32 instanceConditionId, WorldObject const* conditionSource, uint32 conditionSourceType) const
{
    switch (instanceConditionId)
    {
        case INSTANCE_CONDITION_ID_NORMAL_MODE:             // Not rescued
        case INSTANCE_CONDITION_ID_HARD_MODE:               // Rescued as first
        case INSTANCE_CONDITION_ID_HARD_MODE_2:             // Rescued as first
        case INSTANCE_CONDITION_ID_HARD_MODE_3:             // Rescued as second
        case INSTANCE_CONDITION_ID_HARD_MODE_4:             // Rescued as third
        {
            if (!conditionSource)
                break;

            int32 index = -1;
            switch (conditionSource->GetEntry())
            {
                case NPC_TANZAR:
                case GO_TANZARS_TRUNK:
                    index = INDEX_NALORAKK;
                    break;
                case NPC_KRAZ:
                case GO_KRAZS_PACKAGE:
                    index = INDEX_JANALAI;
                    break;
                case NPC_ASHLI:
                case GO_ASHLIS_BAG:
                    index = INDEX_HALAZZI;
                    break;
                case NPC_HARKOR:
                case GO_HARKORS_SATCHEL:
                    index = INDEX_AKILZON;
                    break;
            }
            if (index < 0)
                break;

            return m_aEventNpcInfo[index].uiSavePosition == instanceConditionId;
        }
    }

    script_error_log("instance_zulaman::CheckConditionCriteriaMeet called with unsupported Id %u. Called with param plr %s, src %s, condition source type %u",
                     instanceConditionId, player ? player->GetGuidStr().c_str() : "nullptr", conditionSource ? conditionSource->GetGuidStr().c_str() : "nullptr", conditionSourceType);
    return false;
}

uint8 instance_zulaman::GetKilledPreBosses()
{
    return (m_auiEncounter[TYPE_AKILZON] == DONE ? 1 : 0) + (m_auiEncounter[TYPE_NALORAKK] == DONE ? 1 : 0) + (m_auiEncounter[TYPE_JANALAI] == DONE ? 1 : 0) + (m_auiEncounter[TYPE_HALAZZI] == DONE ? 1 : 0);
}

void instance_zulaman::DoTimeRunSay(RunEventSteps data)
{
    switch (data)
    {
        case RUN_START:     DoOrSimulateScriptTextForThisInstance(SAY_INST_BEGIN, NPC_MALACRASS); break;
        case RUN_FAIL:      DoOrSimulateScriptTextForThisInstance(urand(0, 1) ? SAY_INST_SACRIF1 : SAY_INST_SACRIF2, NPC_MALACRASS); break;
        case RUN_DONE:      DoOrSimulateScriptTextForThisInstance(SAY_INST_COMPLETE, NPC_MALACRASS); break;
        case RUN_PROGRESS:
            // This function is on progress called before the data is set to the array
            switch (GetKilledPreBosses() + 1)
            {
                case 1:     DoOrSimulateScriptTextForThisInstance(SAY_INST_PROGRESS_1, NPC_MALACRASS); break;
                case 2:     DoOrSimulateScriptTextForThisInstance(SAY_INST_PROGRESS_2, NPC_MALACRASS); break;
                case 3:     DoOrSimulateScriptTextForThisInstance(SAY_INST_PROGRESS_3, NPC_MALACRASS); break;
            }
            break;
        case RUN_FAIL_SOON:
            switch (GetKilledPreBosses())
            {
                case 0:     DoOrSimulateScriptTextForThisInstance(SAY_INST_WARN_1, NPC_MALACRASS); break;
                case 1:     DoOrSimulateScriptTextForThisInstance(SAY_INST_WARN_2, NPC_MALACRASS); break;
                case 2:     DoOrSimulateScriptTextForThisInstance(SAY_INST_WARN_3, NPC_MALACRASS); break;
                case 3:     DoOrSimulateScriptTextForThisInstance(SAY_INST_WARN_4, NPC_MALACRASS); break;
            }
            break;
    }
}

void instance_zulaman::DoChestEvent(BossToChestIndex uiIndex)
{
    // Store Order of this kill
    m_aEventNpcInfo[uiIndex].uiSavePosition = GetKilledPreBosses() + 1;

    // Do Yell
    DoTimeRunSay(RUN_PROGRESS);

    if (Creature* creature = instance->GetCreature(m_aEventNpcInfo[uiIndex].npGuid))
    {
        creature->AI()->SendAIEvent(AI_EVENT_CUSTOM_A, creature, creature); // yell for help

        switch (creature->GetEntry())
        {
            case NPC_TANZAR:
                break;
            case NPC_KRAZ:
                if (GameObject* pPackage = GetSingleGameObjectFromStorage(GO_KRAZS_PACKAGE))
                {
                    if (Player* player = GetPlayerInMap(false, false))
                        pPackage->GenerateLootFor(player);
                    pPackage->RemoveFlag(GAMEOBJECT_FLAGS, GO_FLAG_NO_INTERACT);
                }
                break;
            case NPC_ASHLI:
                if (GameObject* pBag = GetSingleGameObjectFromStorage(GO_ASHLIS_BAG))
                {
                    if (Player* player = GetPlayerInMap(false, false))
                        pBag->GenerateLootFor(player);
                    pBag->RemoveFlag(GAMEOBJECT_FLAGS, GO_FLAG_NO_INTERACT);
                }
                break;
            case NPC_HARKOR:
                if (GameObject* pSatchel = GetSingleGameObjectFromStorage(GO_HARKORS_SATCHEL))
                {
                    if (Player* player = GetPlayerInMap(false, false))
                        pSatchel->GenerateLootFor(player);
                    pSatchel->RemoveFlag(GAMEOBJECT_FLAGS, GO_FLAG_NO_INTERACT);
                }
                break;
        }
    }

    // related NPC:     m_aEventNpcInfo[uiIndex].npGuid
    // related Chest:   m_aEventNpcInfo[uiIndex]        // Not yet stored, because likely unneeded
}

void instance_zulaman::SpawnMalacrass()
{
    instance->GetVariableManager().SetVariable(WORLD_STATE_CUSTOM_SPAWN_MALACRASS, 1);
}

void instance_zulaman::StartSpiritTimer()
{
    m_spiritFadeTimer = 30000;
}

void instance_zulaman::Update(uint32 diff)
{
    CheckAkilzonGauntletEvade();

    // [2026-11-23] 熊事件小怪重置闸（见 OnCreatureEvade）。放在最前面，任何 return 都不会漏减。
    if (m_bearEventResetCooldown > diff)
        m_bearEventResetCooldown -= diff;
    else
        m_bearEventResetCooldown = 0;

    if (m_bearRestorePosition)
    {
        LoadBearSpawns();
        if (!GetSingleCreatureFromStorage(NPC_NALORAKK))
            if (CreatureData const* spawn = sObjectMgr.GetCreatureData(m_bearBossSpawn))
                instance->ForceLoadGrid(spawn->posX, spawn->posY);
        if (Creature* boss = GetSingleCreatureFromStorage(NPC_NALORAKK))
            if (boss->IsAlive())
            {
                auto const& checkpoint = aBearEventInfo[std::min<uint8>(m_uiBearEventPhase, MAX_BEAR_WAVES - 1)];
                instance->ForceLoadGrid(checkpoint.x, checkpoint.y);
                boss->NearTeleportTo(checkpoint.x, checkpoint.y, checkpoint.z, checkpoint.ori);
                boss->SetRespawnCoord(checkpoint.x, checkpoint.y, checkpoint.z, checkpoint.ori);
                if (m_uiBearEventPhase == MAX_BEAR_WAVES)
                    boss->RemoveFlag(UNIT_FIELD_FLAGS, UNIT_FLAG_IMMUNE_TO_NPC | UNIT_FLAG_IMMUNE_TO_PLAYER);
                else
                    m_isBearPhaseInProgress = false;
                m_bearRestorePosition = false;
            }
    }
    if (m_bearWavePreparePending && m_uiBearEventPhase < MAX_BEAR_WAVES)
        PrepareBearWave();
    if (m_bearWaveRequester && CanStartBearWave())
        TryStartBearWave(GetSingleCreatureFromStorage(NPC_NALORAKK), instance->GetPlayer(m_bearWaveRequester));

    if (m_auiEncounter[TYPE_EVENT_RUN] == IN_PROGRESS)
    {
        if (m_uiEventTimer <= diff)
        {
            if (m_auiEncounter[TYPE_RUN_EVENT_TIME] == 5)   // TODO, verify 5min for warning texts
                DoTimeRunSay(RUN_FAIL_SOON);

            if (m_auiEncounter[TYPE_RUN_EVENT_TIME] == 0)
            {
                debug_log("SD2: Instance Zulaman: event time reach end, event failed.");
                SetData(TYPE_EVENT_RUN, FAIL);
                return;
            }

            --m_auiEncounter[TYPE_RUN_EVENT_TIME];
            SetData(TYPE_RUN_EVENT_TIME, m_auiEncounter[TYPE_RUN_EVENT_TIME]);
            debug_log("SD2: Instance Zulaman: minute decrease to %u.", m_auiEncounter[TYPE_RUN_EVENT_TIME]);

            m_uiEventTimer = MINUTE * IN_MILLISECONDS;
        }
        else
            m_uiEventTimer -= diff;
    }

    if (m_spiritFadeTimer)
    {
        if (m_spiritFadeTimer <= diff)
        {
            static const uint32 spirits[] = { NPC_BEAR_SPIRIT , NPC_EAGLE_SPIRIT, NPC_LYNX_SPIRIT, NPC_DRAGONHAWK_SPIRIT };
            for (uint32 spiritId : spirits)
                if (Creature* spirit = GetSingleCreatureFromStorage(spiritId))
                    spirit->CastSpell(nullptr, SPELL_RETURN_TO_SPIRIT_REALM, TRIGGERED_NONE);
            m_spiritFadeTimer = 0;
        }
        else m_spiritFadeTimer -= diff;
    }
}

void instance_zulaman::ChangeWeather(bool rain)
{
    m_akilzonRain = rain;
    m_akilzonRainStarted = rain ? WorldTimer::getMSTime() : 0;
    m_akilzonStormMoving.clear();
    WorldPacket data(SMSG_WEATHER, 4 + 4 + 1);
    data << uint32(rain ? 4 : 1);
    data << float(rain ? 0.75f : 0);
    data << uint8(0);

    for (auto& ref : instance->GetPlayers())
    {
        Player* player = ref.getSource();
        player->GetSession()->SendPacket(data);
    }
}

void instance_zulaman::SetBearCharge(Creature const& bear, ObjectGuid target)
{
    auto const& spline = *bear.movespline;
    m_bearCharge = {};
    m_bearCharge.target = target;
    m_bearCharge.started = WorldTimer::getMSTime();
    m_bearCharge.duration = spline.Duration();
    auto const& path = spline._Spline();
    for (auto point = path.first(); point <= path.last(); ++point)
        m_bearCharge.path.push_back(path.getPoint(point));
}

ObjectGuid instance_zulaman::GetJanalaiHatcherToKeep() const
{
    if (m_janalaiHatchingFinished || m_janalaiHatcherReleased || GetData(TYPE_JANALAI) != IN_PROGRESS)
        return {};
    for (ObjectGuid const& guid : m_janalaiHatchers)
        if (Creature* hatcher = guid ? instance->GetCreature(guid) : nullptr; hatcher && hatcher->IsAlive())
            return guid;
    return {};
}

void instance_zulaman::ShowChatCommands(ChatHandler* handler)
{
    handler->SendSysMessage("This instance supports the following commands:\n spawnmalacrass, opengongdoor");
}

void instance_zulaman::ExecuteChatCommand(ChatHandler* handler, char* args)
{
    char* result = handler->ExtractLiteralArg(&args);
    if (!result)
        return;
    std::string val = result;
    if (val == "spawnmalacrass")
    {
        SetDoorStateExplicit(instance, GO_HEXLORD_ENTRANCE, true);
        SpawnMalacrass();
    }
    else if (val == "opengongdoor")
    {
        SetData(TYPE_EVENT_RUN, SPECIAL);
    }
}

InstanceData* GetInstanceData_instance_zulaman(Map* map)
{
    return new instance_zulaman(map);
}

void AddSC_instance_zulaman()
{
    Script* pNewScript = new Script;
    pNewScript->Name = "instance_zulaman";
    pNewScript->GetInstanceData = &GetInstanceData_instance_zulaman;
    pNewScript->RegisterSelf();
}
