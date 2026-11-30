-- 回滚 271：仅删除本补丁新增的四条昏迷机制免疫。
-- 执行前核查后续变更，确认这些记录仍归属本补丁。原始基线无这四条记录。
-- 正常维护启动后生效，不 reload、不临时重启，不推进 SQL marker。

USE tbcmangos;

DELETE FROM creature_immunities
WHERE Entry IN (23877, 23878, 23879, 23880)
  AND SetId = 0 AND Type = 5 AND Value = 12;
