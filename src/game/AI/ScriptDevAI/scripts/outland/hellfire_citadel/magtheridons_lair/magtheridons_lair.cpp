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
SDName: Instance_Magtheridons_Lair
SD%Complete: 100
SDComment:
SDCategory: Hellfire Citadel, Magtheridon's lair
EndScriptData */

#include "AI/ScriptDevAI/include/sc_common.h"
#include "magtheridons_lair.h"
#include "Spells/Scripts/SpellScript.h"

instance_magtheridons_lair::instance_magtheridons_lair(Map* pMap) : ScriptedInstance(pMap),
    m_uiRandYellTimer(90000),
    m_uiCageBreakTimer(0),
    m_uiCageBreakStage(0)
{
    Initialize();
}

void instance_magtheridons_lair::Initialize()
{
    memset(&m_auiEncounter, 0, sizeof(m_auiEncounter));
}

bool instance_magtheridons_lair::IsEncounterInProgress() const
{
    for (uint32 i : m_auiEncounter)
    {
        if (i == IN_PROGRESS)
            return true;
    }

    return false;
}

void instance_magtheridons_lair::OnCreatureCreate(Creature* pCreature)
{
    switch (pCreature->GetEntry())
    {
        case NPC_MAGTHERIDON:
            m_npcEntryGuidStore[NPC_MAGTHERIDON] = pCreature->GetObjectGuid();
            break;
        case NPC_CHANNELER:
            if (std::find(m_lChannelerGuidList.begin(), m_lChannelerGuidList.end(), pCreature->GetDbGuid()) == m_lChannelerGuidList.end())
                m_lChannelerGuidList.push_back(pCreature->GetDbGuid());
            [[fallthrough]];
        case NPC_BURNING_ABYSSAL:
        case NPC_QUAKE_TRIGGER:
        case NPC_DEBRIS_TRIGGER:
        {
            auto& guids = m_npcEntryGuidCollection[pCreature->GetEntry()];
            if (std::find(guids.begin(), guids.end(), pCreature->GetObjectGuid()) == guids.end())
                guids.push_back(pCreature->GetObjectGuid());
            break;
        }
    }
}

void instance_magtheridons_lair::OnCreatureDespawn(Creature* creature)
{
    if (creature->GetEntry() != NPC_BURNING_ABYSSAL && creature->GetEntry() != NPC_DEBRIS_TRIGGER)
        return;
    auto& guids = m_npcEntryGuidCollection[creature->GetEntry()];
    guids.erase(std::remove(guids.begin(), guids.end(), creature->GetObjectGuid()), guids.end());
}

void instance_magtheridons_lair::OnCreatureGroupDespawn(CreatureGroup* pGroup, Creature* /*pCreature*/)
{
    // Confirmed on TBC Classic: instantly free magtheridon when all channelers are dead
    if (pGroup->GetGroupId() == SPAWN_GROUP_CHANNELER)
    {
        if (GetData(TYPE_CHANNELER_EVENT) == IN_PROGRESS)
        {
            SetData(TYPE_MAGTHERIDON_EVENT, IN_PROGRESS);
            m_uiCageBreakTimer = 0;
        }
    }        
}

void instance_magtheridons_lair::OnObjectCreate(GameObject* pGo)
{
    switch (pGo->GetEntry())
    {
        case GO_DOODAD_HF_MAG_DOOR01:                       // event door
            m_goEntryGuidStore[GO_DOODAD_HF_MAG_DOOR01] = pGo->GetObjectGuid();
            break;
        case GO_DOODAD_HF_RAID_FX01:                        // hall
        case GO_MAGTHERIDON_COLUMN_003:                     // six columns
        case GO_MAGTHERIDON_COLUMN_002:
        case GO_MAGTHERIDON_COLUMN_004:
        case GO_MAGTHERIDON_COLUMN_005:
        case GO_MAGTHERIDON_COLUMN_000:
        case GO_MAGTHERIDON_COLUMN_001:
            m_lColumnGuidList.push_back(pGo->GetObjectGuid());
            break;
        case GO_MANTICRON_CUBE:
            pGo->ApplyModFlag(GAMEOBJECT_FLAGS, GO_FLAG_NO_INTERACT, GetData(TYPE_MAGTHERIDON_EVENT) != IN_PROGRESS);
            [[fallthrough]];
        case GO_MAGHERIDON_BLAZE:
        {
            auto& guids = m_goEntryGuidCollection[pGo->GetEntry()];
            if (std::find(guids.begin(), guids.end(), pGo->GetObjectGuid()) == guids.end())
                guids.push_back(pGo->GetObjectGuid());
            break;
        }
    }
}

void instance_magtheridons_lair::OnObjectDespawn(GameObject* go)
{
    if (go->GetEntry() != GO_MAGHERIDON_BLAZE)
        return;
    auto& guids = m_goEntryGuidCollection[GO_MAGHERIDON_BLAZE];
    guids.erase(std::remove(guids.begin(), guids.end(), go->GetObjectGuid()), guids.end());
}

void instance_magtheridons_lair::SetData64(uint32 cubeGuidLow, uint64 playerGuid)
{
    m_cubeUsers[cubeGuidLow] = playerGuid;
}

uint64 instance_magtheridons_lair::GetData64(uint32 cubeGuidLow) const
{
    auto const it = m_cubeUsers.find(cubeGuidLow);
    return it == m_cubeUsers.end() ? 0 : it->second;
}

void instance_magtheridons_lair::SetData(uint32 uiType, uint32 uiData)
{
    switch (uiType)
    {
        case TYPE_MAGTHERIDON_EVENT:
            switch (uiData)
            {
                case FAIL:                   
                    FailBoss();
                    break;
                case DONE:
                    // Reset door on Fail or Done
                    SetDoorStateExplicit(instance, GO_DOODAD_HF_MAG_DOOR01, true);
                    SetData(TYPE_CHANNELER_EVENT, DONE);
                    break;
                case IN_PROGRESS:
                    if (m_auiEncounter[uiType] == IN_PROGRESS)
                        return;
                    m_auiEncounter[uiType] = IN_PROGRESS;
                    // Set boss in combat
                    if (Creature* pMagtheridon = GetSingleCreatureFromStorage(NPC_MAGTHERIDON))
                        if (pMagtheridon->IsAlive())
                            pMagtheridon->AI()->SendAIEvent(AI_EVENT_CUSTOM_A, pMagtheridon, pMagtheridon);
                    // Enable cubes
                    for (ObjectGuid guid : m_goEntryGuidCollection[GO_MANTICRON_CUBE])
                        DoToggleGameObjectFlags(guid, GO_FLAG_NO_INTERACT, false);
                    break;
                case SPECIAL:
                    // Collapse the hall - don't store this value
                    for (GuidList::const_iterator itr = m_lColumnGuidList.begin(); itr != m_lColumnGuidList.end(); ++itr)
                        DoUseDoorOrButton(*itr);
                    // return, don't set encounter as special
                    return;
            }
            m_auiEncounter[uiType] = uiData;
            break;
        case TYPE_CHANNELER_EVENT:
        {
            bool const changed = (m_auiEncounter[uiType] != uiData);

            // stop the event timer on fail
            if (uiData == FAIL)
                FailBoss();

            GameObject* pDoor = GetSingleGameObjectFromStorage(GO_DOODAD_HF_MAG_DOOR01);
            if (uiData == IN_PROGRESS)
            {
                // Combat door: explicit state, never the toggle API.
                // UseOpenableObject(false) flips an already-open door, and going through
                // ResetDoorOrButton() sends the GO down GO_JUST_DEACTIVATED, where a static door
                // without auto-close is removed from the world for its spawn timer (900 s here).
                // Keep it closed and locked, and re-apply on every call so a player click or a grid
                // reload cannot reopen it during the encounter.
                if (pDoor)
                {
                    pDoor->SetGoState(GO_STATE_READY);
                    pDoor->SetLootState(GO_READY);
                    pDoor->RemoveFlag(GAMEOBJECT_FLAGS, GO_FLAG_IN_USE);
                    pDoor->SetFlag(GAMEOBJECT_FLAGS, GO_FLAG_LOCKED);
                }

                if (changed)
                {
                    if (Creature* pMagtheridon = GetSingleCreatureFromStorage(NPC_MAGTHERIDON))
                    {
                        if (pMagtheridon->IsAlive())
                        {
                            pMagtheridon->AI()->SendAIEvent(AI_EVENT_CUSTOM_B, pMagtheridon, pMagtheridon);
                            m_uiCageBreakTimer = MINUTE * IN_MILLISECONDS;
                        }
                    }
                }
            }
            else if (uiData == FAIL || uiData == DONE || uiData == NOT_STARTED)
            {
                if (pDoor)
                {
                    pDoor->SetGoState(GO_STATE_ACTIVE);
                    pDoor->SetLootState(GO_READY);
                    pDoor->RemoveFlag(GAMEOBJECT_FLAGS, GO_FLAG_IN_USE);
                    pDoor->RemoveFlag(GAMEOBJECT_FLAGS, GO_FLAG_LOCKED);
                }
            }

            m_auiEncounter[uiType] = uiData;
            break;
        }
    }

    // Instance save isn't needed for this one
}

uint32 instance_magtheridons_lair::GetData(uint32 uiType) const
{
    if (uiType == DATA_CAGE_BREAK_REMAINING)
        return m_uiCageBreakTimer && m_auiEncounter[TYPE_MAGTHERIDON_EVENT] != IN_PROGRESS
            ? m_uiCageBreakTimer + (m_uiCageBreakStage == 0 ? MINUTE * IN_MILLISECONDS : 0) : 0;
    if (uiType < MAX_ENCOUNTER)
        return m_auiEncounter[uiType];

    return 0;
}

void instance_magtheridons_lair::FailBoss()
{
    // Reset Timers and stages
    m_uiCageBreakTimer = 0;
    m_uiCageBreakStage = 0;
    m_auiEncounter[TYPE_MAGTHERIDON_EVENT] = NOT_STARTED;
    SetData(TYPE_CHANNELER_EVENT, NOT_STARTED);

    // Reset door on Fail
    SetDoorStateExplicit(instance, GO_DOODAD_HF_MAG_DOOR01, true);

    for (GuidList::const_iterator itr = m_lColumnGuidList.begin(); itr != m_lColumnGuidList.end(); ++itr)
    {
        if (GameObject* pColumn = instance->GetGameObject(*itr))
            pColumn->ResetDoorOrButton();
    }

    // Reset cubes
    for (ObjectGuid guid : m_goEntryGuidCollection[GO_MANTICRON_CUBE])
        DoToggleGameObjectFlags(guid, GO_FLAG_NO_INTERACT, true);
    m_cubeUsers.clear();

    // Despawn all Blaze objects
    auto const blazes = m_goEntryGuidCollection[GO_MAGHERIDON_BLAZE];
    for (ObjectGuid guid : blazes)
    {
        if (GameObject* pBlaze = instance->GetGameObject(guid))
            pBlaze->AddObjectToRemoveList();
    }

    // Despawn all abyssals
    auto const abyssals = m_npcEntryGuidCollection[NPC_BURNING_ABYSSAL];
    for (ObjectGuid guid : abyssals)
        if (Creature* creature = instance->GetCreature(guid))
            creature->ForcedDespawn();

    // Despawn and Respawn all Channelers for 30 seconds
    RespawnDbGuids(m_lChannelerGuidList, 30);

    if (Creature* pMagtheridon = GetSingleCreatureFromStorage(NPC_MAGTHERIDON))
    {
        pMagtheridon->SetRespawnDelay(30, true);
        pMagtheridon->ForcedDespawn();
    }
}

void instance_magtheridons_lair::Update(uint32 uiDiff)
{
    // Prepare to release Magtheridon
    if (m_uiCageBreakTimer)
    {
        if (m_uiCageBreakTimer <= uiDiff)
        {
            switch (m_uiCageBreakStage)
            {
                case 0:
                    if (Creature* pMagtheridon = GetSingleCreatureFromStorage(NPC_MAGTHERIDON))
                    {
                        if (pMagtheridon->IsAlive())
                        {
                            pMagtheridon->AI()->SendAIEvent(AI_EVENT_CUSTOM_C, pMagtheridon, pMagtheridon);                            
                            m_uiCageBreakTimer = MINUTE * IN_MILLISECONDS;
                        }
                    }
                    break;
                case 1:
                    SetData(TYPE_MAGTHERIDON_EVENT, IN_PROGRESS);
                    m_uiCageBreakTimer = 0;
                    break;
            }

            ++m_uiCageBreakStage;
        }
        else
            m_uiCageBreakTimer -= uiDiff;
    }

    // no yell if event is in progress or finished
    if (m_auiEncounter[TYPE_CHANNELER_EVENT] == IN_PROGRESS || m_auiEncounter[TYPE_MAGTHERIDON_EVENT] == DONE)
        return;

    if (m_uiRandYellTimer < uiDiff)
    {
        if (Creature* pMagtheridon = GetSingleCreatureFromStorage(NPC_MAGTHERIDON))
        {
            if (pMagtheridon->IsAlive())
            {
                DoBroadcastText(aRandomTaunt[urand(0, 5)], pMagtheridon);
            }
        }
        m_uiRandYellTimer = 90000;
    }
    else
        m_uiRandYellTimer -= uiDiff;
}

InstanceData* GetInstanceData_instance_magtheridons_lair(Map* pMap)
{
    return new instance_magtheridons_lair(pMap);
}

void AddSC_instance_magtheridons_lair()
{
    Script* pNewScript = new Script;
    pNewScript->Name = "instance_magtheridons_lair";
    pNewScript->GetInstanceData = &GetInstanceData_instance_magtheridons_lair;
    pNewScript->RegisterSelf();    
}
