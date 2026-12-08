/* This file is part of the ScriptDev2 Project. See AUTHORS file for Copyright information
 * This program is free software licensed under GPL version 2
 * Please see the included DOCS/LICENSE.TXT for more information */

#ifndef DEF_ZULAMAN_H
#define DEF_ZULAMAN_H

#include "World/WorldStateDefines.h"

enum InstanceZA
{
    MAX_ZULAMAN_ENCOUNTERS  = 13,
    MAX_VENDOR              = 2,
    MAX_CHESTS              = 4,
    MAX_BEAR_WAVES          = 4,

    SAY_INST_RELEASE        = -1568067,                     // TODO Event NYI
    SAY_INST_BEGIN          = -1568068,
    SAY_INST_PROGRESS_1     = -1568069,
    SAY_INST_PROGRESS_2     = -1568070,
    SAY_INST_PROGRESS_3     = -1568071,
    SAY_INST_WARN_1         = -1568072,
    SAY_INST_WARN_2         = -1568073,
    SAY_INST_WARN_3         = -1568074,
    SAY_INST_WARN_4         = -1568075,
    SAY_INST_SACRIF1        = -1568076,
    SAY_INST_SACRIF2        = -1568077,
    SAY_INST_COMPLETE       = -1568078,

    // Bear event yells
    SAY_WAVE1_AGGRO         = -1568010,
    SAY_WAVE2_STAIR1        = -1568011,
    SAY_WAVE3_STAIR2        = -1568012,
    SAY_WAVE4_PLATFORM      = -1568013,
    SAY_RUN_BACK            = -1568171,

    // Zul'jin intro yell
    SAY_INTRO               = -1568056,

    TYPE_EVENT_RUN          = 0,
    TYPE_AKILZON            = 1,
    TYPE_NALORAKK           = 2,
    TYPE_JANALAI            = 3,
    TYPE_HALAZZI            = 4,
    TYPE_MALACRASS          = 5,
    TYPE_ZULJIN             = 6,
    TYPE_RUN_EVENT_TIME     = 7,

    TYPE_TANZAR             = 8,
    TYPE_KRAZ               = 9,
    TYPE_ASHLI              = 10,
    TYPE_HARKOR             = 11,

    TYPE_AKILZON_GAUNTLET   = 12,

    TYPE_RAND_VENDOR_1      = 13,
    TYPE_RAND_VENDOR_2      = 14,

    NPC_AKILZON             = 23574,
    NPC_NALORAKK            = 23576,
    NPC_JANALAI             = 23578,
    NPC_HALAZZI             = 23577,
    NPC_MALACRASS           = 24239,
    NPC_ZULJIN              = 23863,

    // Narolakk event npcs
    NPC_MEDICINE_MAN        = 23581,
    NPC_TRIBES_MAN          = 23582,
    NPC_AXETHROWER          = 23542,
    NPC_WARBRINGER          = 23580,

    // Akil'zon gauntlet npcs
    NPC_TEMPEST             = 24549,
    NPC_LOOKOUT             = 24175,
    NPC_PROTECTOR           = 24180,
    NPC_WIND_WALKER         = 24179,

	// Janalai npcs
	NPC_HATCHLING           = 23598,
    NPC_DRAGONHAWK_EGG      = 23817,
    NPC_WORLD_TRIGGER_NOT_IMMUNE_PC = 21252,

    // Malacrass companions
    NPC_ALYSON              = 24240,
    NPC_THURG               = 24241,
    NPC_SLITHER             = 24242,
    NPC_RADAAN              = 24243,
    NPC_GAZAKROTH           = 24244,
    NPC_FENSTALKER          = 24245,
    NPC_DARKHEART           = 24246,
    NPC_KORAGG              = 24247,

    NPC_HARRISON            = 24358,
    NPC_AMANISHI_GUARDIAN   = 23597,
    // Time Run Event NPCs
    NPC_TANZAR              = 23790,                        // at bear
    NPC_KRAZ                = 24024,                        // at phoenix
    NPC_ASHLI               = 24001,                        // at lynx
    NPC_HARKOR              = 23999,                        // at eagle
    // unused (TODO or TODO with DB-tools)
    NPC_TANZAR_CORPSE       = 24442,
    NPC_KRAZ_CORPSE         = 24444,
    NPC_ASHIL_CORPSE        = 24441,
    NPC_HARKOR_CORPSE       = 24443,

    NPC_EXTERIOR_INVISMAN   = 23746,

    // Zul'jin event spirits
    NPC_BEAR_SPIRIT         = 23878,                        // They should all have aura 42466
    NPC_EAGLE_SPIRIT        = 23880,
    NPC_LYNX_SPIRIT         = 23877,
    NPC_DRAGONHAWK_SPIRIT   = 23879,

    GO_STRANGE_GONG         = 187359,
    GO_MASSIVE_GATE         = 186728,
    GO_WIND_DOOR            = 186858,
    GO_LYNX_TEMPLE_ENTRANCE = 186304,
    GO_LYNX_TEMPLE_EXIT     = 186303,
    GO_HEXLORD_ENTRANCE     = 186305,
    GO_WOODEN_DOOR          = 186306,
    GO_FIRE_DOOR            = 186859,

    GO_TANZARS_TRUNK        = 186648,
    GO_KRAZS_PACKAGE        = 186667,
    GO_ASHLIS_BAG           = 186672,
    GO_HARKORS_SATCHEL      = 187021,

    GO_GOLD_COINS_1         = 186633,
    GO_GOLD_COINS_2         = 186634,

    GO_HARKORS_CAGE         = 187378,
    GO_DWARF_HAMMER         = 186623,
    GO_DWARF_LOOT_BOX       = 186622,
    GO_HARKORS_BREW_KEG     = 186748,

    GO_TANZARS_CAGE         = 187377,
    GO_AMANI_DRUM           = 186865,

    GO_KRAZS_CHEST          = 186658,
    GO_KRAZS_CAGE           = 187379,

    GO_ASHLIS_CAGE          = 187380,
    GO_ASHLIS_VASE          = 186671,

    GO_ALTAR_TORCH_EAGLE_GOD = 187035,
    GO_ALTAR_TORCH_DRAGONHAWK_GOD = 187036,
    GO_ALTAR_TORCH_LYNX_GOD = 187037,
    GO_ALTAR_TORCH_BEAR_GOD = 186860,

    NPC_WORLD_TRIGGER       = 22515,                        // used to mark location of drums for Amani'shi Scouts and Amani'shi Reinforcement spawns
    NPC_REINFORCEMENT       = 23587,
    NPC_SAVAGE              = 23889,

    SPELL_ZULAMAN_OBJECT_VISUAL     = 45222,
    SPELL_RETURN_TO_SPIRIT_REALM    = 44035,
};

// Shared with encounter support that reads the native action countdown.
enum NalorakkActions
{
    NALORAKK_ACTION_BERSERK,
    NALORAKK_ACTION_BEAR_SHAPE,
    NALORAKK_ACTION_SWIPE,
    NALORAKK_ACTION_MANGLE,
    NALORAKK_ACTION_SURGE,
    NALORAKK_ACTION_SLASH,
    NALORAKK_ACTION_REND,
    NALORAKK_ACTION_ROAR,
    NALORAKK_ACTION_MAX,
};

enum BossToChestIndex
{
    INDEX_NALORAKK          = 0,
    INDEX_JANALAI           = 1,
    INDEX_HALAZZI           = 2,
    INDEX_AKILZON           = 3
};

enum RunEventSteps
{
    RUN_START               = 1,
    RUN_FAIL                = 2,
    RUN_DONE                = 3,
    RUN_PROGRESS            = 4,
    RUN_FAIL_SOON           = 5
};

struct TimeEventNpcInfo
{
    TimeEventNpcInfo() : uiSavePosition(0) {}

    uint8 uiSavePosition;                                   // stores in what order this npc was saved (0 means unsaved)
    ObjectGuid npGuid;
};

struct NalorakkBearEventInfo
{
    int yellId;
    float x, y, z, ori, aggroDist;
};

static const NalorakkBearEventInfo aBearEventInfo[MAX_BEAR_WAVES] =
{
    {SAY_WAVE1_AGGRO,    0, 0, 0, 0, 45.0f},
    {SAY_WAVE2_STAIR1,   -52.46344f, 1419.698f, 27.29911f, 0.f, 37.0f},
    {SAY_WAVE3_STAIR2,   -80.22266f, 1375.835f, 40.75975f, 1.570796f, 35.0f},
    {SAY_WAVE4_PLATFORM, -79.59927f, 1300.431f, 48.5325f, 1.570796f, 60.0f}
};

class instance_zulaman : public ScriptedInstance
{
    public:
        instance_zulaman(Map* map);

        void Initialize() override;
        bool IsEncounterInProgress() const override;

        void OnPlayerEnter(Player* player) override;
        void OnCreatureCreate(Creature* creature) override;
        void OnObjectCreate(GameObject* pGo) override;
        void OnCreatureDeath(Creature* creature) override;
        void OnCreatureDespawn(Creature* creature) override;
        void OnCreatureEvade(Creature* creature) override;
		void OnCreatureRespawn(Creature* creature) override;

        void SetData(uint32 uiType, uint32 uiData) override;
        uint32 GetData(uint32 uiType) const override;

        const char* Save() const override { return m_strInstData.c_str(); }
        void Load(const char* chrIn) override;

        static constexpr uint32 BearWavePoint = 1;
        void TryStartBearWave(Creature* boss, Player* player);
        void BearWavePositionReached(Creature* boss);

        bool IsAkilzonGauntletSpawning() const { return m_auiEncounter[TYPE_AKILZON_GAUNTLET] == IN_PROGRESS; }
        bool IsAkilzonGauntletInProgress() const { return m_auiEncounter[TYPE_AKILZON_GAUNTLET] != NOT_STARTED; }
        void RegisterAkilzonGauntletSummon(ObjectGuid guid) { m_akilzonGauntletSummons.insert(guid); }

        bool CheckConditionCriteriaMeet(Player const* player, uint32 instanceConditionId, WorldObject const* conditionSource, uint32 conditionSourceType) const override;

        void Update(const uint32 diff) override;

        GuidSet sDrumTriggerGuidSet;
        GuidSet sHutTriggerGuidSet;

        GuidSet sGongGuardianGuidSet;
        ObjectGuid m_GongGuardianAttackerGuid;

        void ChangeWeather(bool rain);
        bool HasAkilzonRain() const { return m_akilzonRain; }
        uint32 GetAkilzonRainStarted() const { return m_akilzonRainStarted; }
        bool IsMovingToAkilzonStorm(ObjectGuid bot) const { return m_akilzonStormMoving.count(bot) != 0; }
        void BeginMovingToAkilzonStorm(ObjectGuid bot) { m_akilzonStormMoving.insert(bot); }

        struct BearCharge
        {
            std::vector<G3D::Vector3> path;
            ObjectGuid target;
            uint32 started = 0;
            uint32 duration = 0;
        };

        BearCharge const& GetBearCharge() const { return m_bearCharge; }
        void SetBearCharge(Creature const& bear, ObjectGuid target);
        uint32 GetNalorakkBearCycle() const { return m_nalorakkBearCycle; }
        void ResetNalorakkBearCycle() { m_nalorakkBearCycle = 1; }
        void AdvanceNalorakkBearCycle() { ++m_nalorakkBearCycle; }

        void SetJanalaiHatcher(bool first, ObjectGuid guid)
        {
            m_janalaiHatchers[first ? 0 : 1] = guid;
            m_janalaiHatcherReleased = false;
        }
        void ReleaseJanalaiHatcher() { m_janalaiHatcherReleased = true; }
        void SetJanalaiHatchedEggs(uint8 left, uint8 right)
        {
            m_janalaiHatchedEggs[0] = left;
            m_janalaiHatchedEggs[1] = right;
        }
        uint8 GetJanalaiHatchedEggs(bool left) const { return m_janalaiHatchedEggs[left ? 0 : 1]; }
        uint32 GetJanalaiHatcherWaves() const { return m_janalaiHatcherWaves; }
        void AdvanceJanalaiHatcherWave() { ++m_janalaiHatcherWaves; }
        void ResetJanalaiHatcherWaves() { m_janalaiHatcherWaves = 0; }
        void FinishJanalaiHatching() { m_janalaiHatchingFinished = true; }
        ObjectGuid GetJanalaiHatcherToKeep() const;

        void ShowChatCommands(ChatHandler* handler) override;
        void ExecuteChatCommand(ChatHandler* handler, char* args) override;

        void StartSpiritTimer();

        std::vector<uint32>& GetMalacrassAddsEntryList() { return m_malacrassAddsEntryList; }
    private:
        uint8 GetKilledPreBosses();
        void DoTimeRunSay(RunEventSteps uiData);
        void DoChestEvent(BossToChestIndex uiIndex);
        void SpawnMalacrass();
        void SaveInstanceState();
        void LoadBearSpawns();
        void PrepareBearWave();
        bool CanStartBearWave() const;
        bool SendNextBearWave();
        void ResetAkilzonGauntlet();
        void CheckAkilzonGauntletEvade();

        std::string m_strInstData;
        uint32 m_auiEncounter[MAX_ZULAMAN_ENCOUNTERS];
        uint32 m_auiRandVendor[MAX_VENDOR];
        TimeEventNpcInfo m_aEventNpcInfo[MAX_CHESTS];

        bool m_startCheck;
        uint32 m_uiEventTimer;

        std::set<uint32> m_bearWaveSpawns[MAX_BEAR_WAVES];
        std::set<uint32> m_bearWaveKills;
        uint32 m_bearBossSpawn = 0;
        ObjectGuid m_bearWaveRequester;
        uint8 m_uiBearEventPhase;
        bool m_isBearPhaseInProgress;
        bool m_bearSpawnsLoaded = false;
        bool m_bearWavePrepared = false;
        bool m_bearWavePreparePending = false;
        bool m_bearWaveResetPending = false;
        bool m_bearRestorePosition = false;
        uint32 m_bearEventResetCooldown;
        bool m_akilzonRain = false;
        uint32 m_akilzonRainStarted = 0;
        GuidSet m_akilzonStormMoving;
        BearCharge m_bearCharge;
        uint32 m_nalorakkBearCycle = 1;
        ObjectGuid m_janalaiHatchers[2];
        bool m_janalaiHatchingFinished = false;
        bool m_janalaiHatcherReleased = false;
        uint8 m_janalaiHatchedEggs[2] = {0, 0};
        uint32 m_janalaiHatcherWaves = 0;

        GuidSet sAkilzonTrashGuidSet;
        GuidSet m_akilzonGauntletSummons;
        bool m_akilzonGauntletResetPending = false;

        uint32 m_spiritFadeTimer;

        std::vector<uint32> m_malacrassAddsEntryList;
};

#endif
