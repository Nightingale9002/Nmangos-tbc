-- 262_副本_破碎大厅_刽子手英雄静态刷点.sql
--
-- 【用途】给英雄破碎大厅（map 540）补一个"碎手刽子手"(17301) 的英雄专属静态刷点，
--   作为处决事件的锚点。
--
--   原实现只在 AT 4524（奈瑟库斯门后）触发时，把 3 个囚犯 + 刽子手召唤到尾王身后的房间。
--   该房间离触发点数个网格，触发瞬间那里没有玩家 ⇒ 网格 120 秒（GridCleanUpDelay）后被回收，
--   ObjectGridUnloader 会把网格里的对象直接 delete，而临时召唤物不落库
--   （TemporarySpawn::SaveToDB 为空）⇒ 玩家十几分钟后到达时，房间里什么都没有。
--   （2026-11-23 线上 inst=21 存档 data="3 3 3 1"：事件确实启动过，但 1729x/17301 在日志里
--     没有任何召唤/死亡记录，最终呈现就是"尾王后的囚犯没刷新"。）
--
--   现在：刽子手 = 英雄专属静态刷点；囚犯由脚本在刽子手所在网格加载时召唤
--   （见 shattered_halls.cpp → instance_shattered_halls::SummonExecutionEventNpcs()）。
--   灭团、出本再进、服务器重启都不会丢：网格重新加载时刽子手重建，囚犯随之重建。
--
-- 【前置】creature_template 17301（Shattered Hand Executioner）存在（已存在，无需改模板）。
-- 【目标库】世界库 tbcmangos。
-- 【幂等】先按 guid 删除再插入，重复执行结果相同。
-- 【回滚】DELETE FROM `creature` WHERE `guid` = 5400345;
--
-- 坐标/朝向取自脚本常量 afExecutionerLoc（151.443, -84.439, 1.938, 6.283）；
-- spawnMask = 2 表示仅英雄难度（与同副本 Porung 20923、碎手弓箭手 17427 的写法一致）。

START TRANSACTION;

DELETE FROM `creature` WHERE `guid` = 5400345;
INSERT INTO `creature`
    (`guid`, `id`, `map`, `spawnMask`, `position_x`, `position_y`, `position_z`, `orientation`,
     `spawntimesecsmin`, `spawntimesecsmax`, `spawndist`, `MovementType`)
VALUES
    (5400345, 17301, 540, 2,
     151.44300000000000000000, -84.43900000000000000000, 1.93800000000000000000, 6.28300000000000000000,
     86400, 86400, 0, 0);

COMMIT;
