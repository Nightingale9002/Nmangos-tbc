-- 虚空漩涡（30183）从拾取绑定改为无绑定。
-- 目标库 tbcmangos，物品模板随正常维护重启加载。
USE tbcmangos;

UPDATE item_template SET bonding = 0 WHERE entry = 30183 AND bonding = 1;
