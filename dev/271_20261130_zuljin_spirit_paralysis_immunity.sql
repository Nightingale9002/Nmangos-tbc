-- 祖尔金四灵魂：免疫麻痹使用的昏迷机制，防止熊转山鹰时吸收施法被打断。
-- 目标库：tbcmangos。依赖现有 creature_immunities 表及核心免疫集加载逻辑。
-- SetId=0：默认免疫集。Type=5：IMMUNITY_MECHANIC。Value=12：MECHANIC_STUN。
-- 43095 六秒后令目标自施 43437（Mechanic=12）。模板 MechanicImmuneMask
-- 对自施法不生效，独立免疫集会进入 Unit 的免疫检查并拦住整个 43437。
-- 42520（灵魂耗尽）及 42542（灵魂吸收）的法术/效果 Mechanic 均为 0，保留。
-- 四个目标原无此免疫记录。INSERT IGNORE 可复跑，不修改其他免疫或模板字段。
-- 生效：正常维护启动时加载。不要 reload 或临时重启，不推进 SQL marker。
-- 回滚：dev/rollback/271_20261130_zuljin_spirit_paralysis_immunity.sql。

USE tbcmangos;

INSERT IGNORE INTO creature_immunities (Entry, SetId, Type, Value) VALUES
    (23877, 0, 5, 12), -- 山猫之魂
    (23878, 0, 5, 12), -- 巨熊之魂
    (23879, 0, 5, 12), -- 龙鹰之魂
    (23880, 0, 5, 12); -- 山鹰之魂

-- 预期四条，且各自保留原有的其他免疫记录。
SELECT Entry, SetId, Type, Value
FROM creature_immunities
WHERE Entry IN (23877, 23878, 23879, 23880)
  AND SetId = 0 AND Type = 5 AND Value = 12
ORDER BY Entry;
