-- World database: tbcmangos. 2026-11-24.
-- Restore 35 evidenced BroadcastText voices and seven missing Attumen legacy rows.
-- Evidence: exact historical text/sound pairs and current speaker/call sites.
-- Keep SoundEntriesID2, existing translations and existing legacy rows unchanged.
-- Cached at startup: load at normal authorized maintenance; do not reload/restart.
-- Idempotent, literal writes only; do not advance the dev SQL marker past unrelated files.
USE tbcmangos;
SET NAMES utf8mb4;

-- 哀嚎洞穴—纳拉雷克苏醒 / A_Naralex Awake01
UPDATE broadcast_text SET SoundEntriesID1 = 5789 WHERE Id = 1271 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'I AM AWAKE, AT LAST!';
-- 祖尔格拉布—妖术师金度 / A_JinDoTheHexxerAggro
UPDATE broadcast_text SET SoundEntriesID1 = 8425 WHERE Id = 10449 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'Welcome to the great show, friends.  Step right up to die!';
-- 安其拉废墟—拉贾克斯将军 / A_RajaxxImpudentFools
UPDATE broadcast_text SET SoundEntriesID1 = 8609 WHERE Id = 11435 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'Impudent fool! I will kill you myself!';
-- 绿野仙踪—巫婆 / A_CroneIntro01
UPDATE broadcast_text SET SoundEntriesID1 = 9179 WHERE Id = 15050 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'Woe to each and every one of you, my pretties!';
-- 绿野仙踪—巫婆 / A_CroneDies
UPDATE broadcast_text SET SoundEntriesID1 = 9178 WHERE Id = 15052 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'How could you? What a cruel, cruel world...';
-- 绿野仙踪—多萝茜 / A_DorotheeSummon
UPDATE broadcast_text SET SoundEntriesID1 = 9191 WHERE Id = 15066 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'Don''t let them hurt us Tito! Oh, you won''t, will you?';
-- 绿野仙踪—多萝茜 / A_DorotheePartyIntro
UPDATE broadcast_text SET SoundEntriesID1 = 9195 WHERE Id = 15067 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'Oh Tito, we simply must find a way home! The old wizard could be our only hope! Strawman, Roar, Tinhead, will you - wait... oh golly, look we have visitors!';
-- 绿野仙踪—多萝茜 / A_DorotheeDies
UPDATE broadcast_text SET SoundEntriesID1 = 9190 WHERE Id = 15068 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'Oh at last, at last I can go home!';
-- 绿野仙踪—多萝茜 / A_DorotheeTitoDeath
UPDATE broadcast_text SET SoundEntriesID1 = 9192 WHERE Id = 15069 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'Tito! Oh Tito, no!';
-- 罗密欧与朱丽叶 / A_JulianneAggro
UPDATE broadcast_text SET SoundEntriesID1 = 9196 WHERE Id = 15070 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'What devil art thou, that dost torment me thus?';
-- 罗密欧与朱丽叶 / A_JulianneSlay
UPDATE broadcast_text SET SoundEntriesID1 = 9201 WHERE Id = 15071 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'Parting is such sweet sorrow.';
-- 罗密欧与朱丽叶 / A_JulianneDeath01
UPDATE broadcast_text SET SoundEntriesID1 = 9198 WHERE Id = 15072 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'Romulo, I come! Oh... this do I drink to thee!';
-- 罗密欧与朱丽叶 / A_JulianneRes
UPDATE broadcast_text SET SoundEntriesID1 = 9200 WHERE Id = 15073 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'Come, gentle night; and give me back my Romulo!';
-- 罗密欧与朱丽叶 / A_JulianneDeath02
UPDATE broadcast_text SET SoundEntriesID1 = 9310 WHERE Id = 15074 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'O happy dagger! This is thy sheath; there rust, and let me die!';
-- 罗密欧与朱丽叶 / A_RomuloAggro
UPDATE broadcast_text SET SoundEntriesID1 = 9233 WHERE Id = 15075 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'Wilt thou provoke me? Then have at thee, boy!';
-- 罗密欧与朱丽叶 / A_RomuloSlay
UPDATE broadcast_text SET SoundEntriesID1 = 9238 WHERE Id = 15076 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'How well my comfort is revived by this!';
-- 罗密欧与朱丽叶 / A_RomuloRes
UPDATE broadcast_text SET SoundEntriesID1 = 9237 WHERE Id = 15077 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'Thou detestable maw, thou womb of death; I enforce thy rotten jaws to open!';
-- 罗密欧与朱丽叶 / A_RomuloDeath
UPDATE broadcast_text SET SoundEntriesID1 = 9235 WHERE Id = 15078 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'Thou smilest... upon the stroke that... murders me.';
-- 绿野仙踪—狮子 / A_RoarSlay
UPDATE broadcast_text SET SoundEntriesID1 = 9230 WHERE Id = 15131 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'Go ahead and take forty winks.';
-- 绿野仙踪—狮子 / A_RoarDeath
UPDATE broadcast_text SET SoundEntriesID1 = 9229 WHERE Id = 15133 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'You didn''t have to go and do that!';
-- 绿野仙踪—稻草人 / A_StrawmanDeath
UPDATE broadcast_text SET SoundEntriesID1 = 9256 WHERE Id = 15135 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'Don''t let them make... a mattress outta'' me.';
-- 绿野仙踪—稻草人 / A_StrawmanSlay
UPDATE broadcast_text SET SoundEntriesID1 = 9257 WHERE Id = 15136 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'I guess I''m not a failure after all!';
-- 特雷斯坦·邪蹄 / A_TerestianDeath
UPDATE broadcast_text SET SoundEntriesID1 = 9262 WHERE Id = 15137 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'My life is yours, oh great one...';
-- 特雷斯坦·邪蹄 / A_TerestianAggro
UPDATE broadcast_text SET SoundEntriesID1 = 9260 WHERE Id = 15141 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'Ah, you''re just in time. The rituals are about to begin!';
-- 特雷斯坦·邪蹄 / A_TerestianSacrifice01
UPDATE broadcast_text SET SoundEntriesID1 = 9263 WHERE Id = 15147 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'Please accept this humble offering, oh great one...';
-- 特雷斯坦·邪蹄 / A_TerestianSacrifice02
UPDATE broadcast_text SET SoundEntriesID1 = 9330 WHERE Id = 15148 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'Let this sacrifice serve as testament to my fealty.';
-- 特雷斯坦·邪蹄 / A_TerestianSummon01
UPDATE broadcast_text SET SoundEntriesID1 = 9265 WHERE Id = 15150 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'Come, you dwellers in the dark! Rally to my call!';
-- 特雷斯坦·邪蹄 / A_TerestianSummon02
UPDATE broadcast_text SET SoundEntriesID1 = 9331 WHERE Id = 15151 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'Gather, my pets... there is plenty for all!';
-- 绿野仙踪—铁皮人 / A_TinheadDeath
UPDATE broadcast_text SET SoundEntriesID1 = 9270 WHERE Id = 15155 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'Back to being an old rust bucket.';
-- 绿野仙踪—铁皮人 / A_TinheadSlay
UPDATE broadcast_text SET SoundEntriesID1 = 9271 WHERE Id = 15156 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'Guess I''m not so rusty after all.';
-- 绿野仙踪—巫婆 / A_CroneIntro02
UPDATE broadcast_text SET SoundEntriesID1 = 9307 WHERE Id = 15332 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'It will all be over soon!';
-- 黑色沼泽—埃欧努斯 / A_CAV_Aeonis_Aggro01
UPDATE broadcast_text SET SoundEntriesID1 = 10402 WHERE Id = 16828 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'Let us see what fate has in store....';
-- 绿野仙踪—狮子 / A_RoarAggro
UPDATE broadcast_text SET SoundEntriesID1 = 9227 WHERE Id = 19276 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'I''m not afraid a'' you! Do you wanna'' fight? Huh, do ya''? C''mon! I''ll fight ya'' with both paws behind my back!';
-- 绿野仙踪—稻草人 / A_StrawmanAggro
UPDATE broadcast_text SET SoundEntriesID1 = 9254 WHERE Id = 19277 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'Now what should I do with you? I simply can''t make up my mind.';
-- 绿野仙踪—铁皮人 / A_TinheadAggro
UPDATE broadcast_text SET SoundEntriesID1 = 9268 WHERE Id = 19278 AND SoundEntriesID1 = 0 AND SoundEntriesID2 = 0 AND BINARY Text = BINARY 'I could really use a heart. Say, can I have yours?';

-- Preserve the existing DoScriptText negative entry contract.
-- Historical original: 7e205a89279194b76f84396985973d3c37b4b22e / sql/scriptdev2/scriptdev2.sql.
INSERT INTO script_texts (entry,content_default,sound,type,language,emote,broadcast_text_id,comment) VALUES
('-1532000','Well done, Midnight!','9173','1','0','0','15334','attumen SAY_MIDNIGHT_KILL'),
('-1532001','Cowards! Wretches!','9167','1','0','0','13459','attumen SAY_APPEAR1'),
('-1532002','Who dares attack the steed of the Huntsman?','9298','1','0','0','15378','attumen SAY_APPEAR2'),
('-1532003','Perhaps you would rather test yourselves against a more formidable opponent?!','9299','1','0','0','15379','attumen SAY_APPEAR3'),
('-1532004','Come Midnight, let''s disperse this petty rabble!','9168','1','0','0','13456','attumen SAY_MOUNT'),
('-1532007','Weapons are merely a convenience for a warrior of my skill!','9166','1','0','0','13490','attumen SAY_DISARMED'),
('-1532008','Always knew... someday I would become... the hunted.','9165','1','0','0','13462','attumen SAY_DEATH')
ON DUPLICATE KEY UPDATE entry = script_texts.entry;
