# [地图] 地图素材（Map/VMap/MMap）编号命名规则与全量重烘焙 — 2026-08-19 ~ 2026-09-30（本章合并自 2 章：[机制] 地图瓦片 (Map/VMap/MMap) 编号与命名规则、[寻路] 2026-09-30 全量素材重生成 + GO 碰撞烘焙（**已完成，工具已入库**））

> **合章说明（2026-10-16）**：本章由 2 个旧章合并；旧结论一律保留，被后续推翻/取代的已就地标注。

### ⚠️ 已被取代的旧结论（先看这里）
- `.mmtile` 文件名「gy 在前（同 vmap）」⇒ 已被**同章 2026-09-01 的更正记录**取代为「**gx 在前（同 .map）**」（依据：服务端读 `mmaps/%03i%02i%02i.mmtile` 由 `GridMap.cpp` 以 (gx,gy) 调用）。
- per-map/tile 覆盖里写成小数的生成参数（`walkableClimb: 7.9` / `4.5`、`walkableRadius: 0.99`）按"所写值"生效 ⇒ 已被 **[寻路/工具] 2026-10-14/15 导航网格参数审计**（本文件 T03）取代：`config.json` 的 `walkableHeight/Climb/Radius` 三个字段都是 `int`，小数会被**静默截断**（`7.9→7`、`4.5→4`、`0.99→0`），以该审计为准。
- 全量重生成时"卡拉赞那一格是配置参数害的"的归因 ⇒ 已被 T03 的 2026-10-14/15 审计部分推翻（那条 A/B 同时改了两样东西，真正的变量是当时所用二进制/数据），以审计为准。

**生成参数权威（合并后点名）**：2026-09-30 全量重生成用的是 `dev/tools/config_prod.json` ＝ 出厂 `config.json` 的全部 per-map/tile 值 **+ 两处修正**（删掉 `532/3552` 的 `maxSimplificationError: 1.0`；补上 `530/2234` 的 `walkableRadius: 1`），其余保持出厂值。**当前权威口径是 [寻路/工具] 2026-10-14/15 导航网格参数审计（T03）**——它判定 13 条 per-map/tile 覆盖里有 4 条写成小数、实际生效的是截断后的整数（其中 2 条归因错误），并将体素高度 `ch` 改为 `0.1778`（提交 `962939d7c`）；此后凡"按哪套参数生成"一律以该审计为准。

---

### [机制] 地图瓦片 (Map/VMap/MMap) 编号与命名规则

> 本节的目的是把服务端"世界坐标 → 瓦片文件"的换算、以及三个文件类型的命名差异讲清楚，
> 供排查地形/穿地问题复用。此前多起"瓦片缺失"的结论都源于把文件名的 x/y 顺序看反了。

#### 1. 世界坐标 → 服务端网格 (grid)

定义 (src/game/Maps/GridDefines.h)：

```
SIZE_OF_GRIDS = 533.33333   (每个 grid 的码数)
MAX_NUMBER_OF_GRIDS = 64
CENTER_GRID_ID = 32

grid_x = int( (x - 266.67) / 533.3333 + 32.5 )
grid_y = int( (y - 266.67) / 533.3333 + 32.5 )
```

服务端加载该 grid 时会把坐标**翻转**（`src/game/Maps/Map.cpp` → 翻转坐标那段（原 :356-357，行号可能已漂移））：

```
gx = (MAX_NUMBER_OF_GRIDS - 1) - grid_x = 63 - grid_x
gy = (MAX_NUMBER_OF_GRIDS - 1) - grid_y = 63 - grid_y
LoadMapAndVMap(gx, gy)
```

**关键：后面所有文件名里的数字，用的都是翻转后的 gx/gy，不是原始的 grid_x/grid_y。**

#### 2. 三个文件类型的命名（数字顺序不同！）

| 类型 | 文件名格式 | 数字含义 | 出处 |
|---|---|---|---|
| 地形 .map | `maps/%03u%02u%02u.map` = `<mapId><gx><gy>` | **gx 在前**（x 是第 1 个两位数） | `src/game/Maps/GridMap.cpp` → `.map` 文件名格式化处（原 :1264，行号可能已漂移） |
| vmap .vmtile | `vmaps/%03u_%02u_%02u.vmtile` = `<mapId>_<gy>_<gx>` | **gy 在前**（与 .map 相反） | `src/game/vmap/MapTree.cpp` → `.vmtile` 文件名格式化处（原 :89，行号可能已漂移） |
| mmap .mmtile | `mmaps/%03u%02u%02u.mmtile` = `<mapId><gx><gy>` | **gx 在前**（同 .map，与 .vmtile 相反） | `contrib/mmap/src/MapBuilder.cpp` → mmtile 文件名格式化处（原 :979，行号可能已漂移） |

> ⚠️ 2026-10-16 合章标注：原表写的 `.mmtile`「gy 在前（同 vmap）」已被**同章 2026-09-01 的更正记录**取代，以「**gx 在前（同 .map）**」为准。

> ⚠️ **最容易踩的坑：.map 和 .mmtile 是 gx 在前，而 .vmtile 是 gy 在前（唯一相反者）。**
> 同一个位置，.map/.mmtile 与 .vmtile 文件名的两位数顺序正好相反（.map 与 .mmtile 数字相同）。
> 例子：Duskwood 某点 → .map=`0005131.map`、.vmtile=`000_31_51.vmtile`、.mmtile=`0005131.mmtile`，.map/.mmtile 互反于 .vmtile。
>
> **更正记录（2026-09-01）**：原表曾写 .mmtile「gy 在前（同 vmap）」——**错**，已改为 gx 在前（同 .map）。
> 实锤依据：服务端读 `mmaps/%03i%02i%02i.mmtile`（`MoveMap.cpp` → mmtile 读取格式处（原 :48，行号可能已漂移））由 `GridMap.cpp` → 以 (gx,gy) 调用读取处（原 :1334，行号可能已漂移）调用；
> 生成器 `MapBuilder.cpp` → mmtile 文件名格式化处（原 :979，行号可能已漂移）虽写 `(mapID, tileY, tileX)`，但其 tileY 恰等于服务端 gx（getTileList 用 .map/.vmtile 两源解析出同一 packed ID 可证）——故文件名两位数仍是 X 坐标值在前。

#### 3. 换算生效的关键（为何不能只看范围/猜测）

- 判断某个位置有没有数据，**必须用翻转后的 (gx,gy) 查文件**，不要拿原始 grid 或直接猜。
- 例：Duskwood 乌鸦丘洞穴 (-10335, 164)：grid=(12,32) → gx=51, gy=31 →
  `.map`=`0005131.map`(存在)、`.vmtile`=`000_31_51.vmtile`(存在)、`.mmtile`=`0005131.mmtile`(存在)。
- 检查"有没有 vmap"时，用 `GridMap::ExistMap/VMap(map, gx, gy)` 或直接查上面三个文件。

#### 4. 规模参考（东部王国 map=0，本地+云端一致）

- 地形 .map：**687 个**，gx 24~44，gy 20~61。
- vmap .vmtile：**354 个**，vmtile 覆盖 gx 23~60 / gy 27~42。
- mmap .mmtile：2774 个（全地图合计；map0 的瓦片覆盖与 .map 一致）。
- **vmtile 数量 < .map 数量是正常的**：只有含可碰撞模型（建筑/桥/洞穴）的 tile 才有 vmap，纯地形/开阔海面没有 vmap。已验证：**所有 354 个 vmtile 都能找到一一对应的 .map**（`vmtiles_without_map = 0`），符合"vmap 从 ADT(.map) 提取，不可能有 vmap 却没 map"。

#### 5. 本次 Duskwood 乌鸦丘洞穴穿地案的关键结论（2026-08-18）

- 生物 4964 (Flesh Eater)/6094 (Rotted One)，map 0，spawndist 10，MovementType 1。
- 出生点：(-10336.7, 139.7, **Z=34.17**) / (-10335.2, 164.2, **Z=36.06**)。
- 解析 .map 得该点地面高度：34.17 / 36.02 —— **出生点精确站在地表**（△<0.05）。
- 该 tile 三种数据（.map/.vmtile/.mmtile）**全部存在**。
- **结论：不是数据缺失**。出生点旁就是一个地下墓穴/洞穴（其内生物 Z≈0~16，地表 ~34，差值 20~30 码），即**多层地形**。
- 可能的根因方向：`GetHeightInRange`（`src/game/Maps/Map.cpp` → `GetHeightInRange()`，原 :2796，行号可能已漂移）在洞穴/洞口多层处取层/取值错误（见该函数内注释，原 :2822，行号可能已漂移），或随机游走路径点 Z 在该处不被正确修正。
- 已在 `RandomMovementGenerator.cpp::_setLocation` 的反掉落修正里加诊断日志（`[WANDERDBG]`，entry 3/948 触发），待重编译部署后观察 `GetHeightInRange` 返回值。（2026-10-16 更正：该调试日志已不在源码中——grep 全仓无 `[WANDERDBG]` 匹配，属历史记录）

---

### [寻路] 2026-09-30 全量素材重生成 + GO 碰撞烘焙（**已完成，工具已入库**）（2026-09-30）

**站长口径**：用我们 fork 的提取器把 dbc / maps / vmaps / mmaps 全量重做一遍；导航网格这一层额外把
**gameobject 的碰撞模型烘进地形网格**（"GO 全做"）；生成配置"按昨天上云的来"。塞泰克笼子那个"脱战点"
**不再追**（见文末"已知限制"）。

#### 一、做了什么

1. **编译提取器**：`cmake --build build1 --config Release` → `build1\bin\x64_Release\Extractors\` 下的
   `ad.exe / vmap_extractor.exe / vmap_assembler.exe / MoveMapGen.exe` 全部来自我们 fork 的当前源码。
2. **阶段 1：dbc + maps**（`ad.exe -i <client> -o <out>`）：**0.9 分钟** → dbc 370 个 / 95.4 MB、maps 3586 个 / 196.1 MB。
3. **阶段 2：vmaps**：`vmap_extractor.exe -d <client>\Data -o <out>` **1.6 分钟** → `Buildings` 5431 个 / 209.6 MB；
   再 `vmap_assembler.exe Buildings vmaps` → **vmaps 8607 个 / 398.5 MB**。
4. **阶段 3：mmaps**（生产配置 + 530 offmesh + 全库 GO 烘焙）：**8.4 分钟**（16 线程）→ 地图格 2819 个。
   再补 `--buildGameObjects`（18 个 transport/elevator 的 `go*.mmtile`）+ 从归档取回 `0004242.mmtile`
   ⇒ 合计 **2838 个，与旧集合文件名零差异**。
5. **GO 碰撞烘焙**（本 fork `MoveMapGen` 新能力，见 `dev/tools/README.md`）：
   `--gameObjectInput <file>` 把 GO 的碰撞模型按 位置/朝向/尺寸 变换后并进所在 tile 的地形网格，
   Recast 像对待 WMO 墙一样把它从可行走面里挖掉。
   - 输入由 `dev/tools/gen_go_bake.py` 从世界库生成：`gameobject` 刷点 63,804 个 → **可烘焙 32,413 个**
     （其余 31,390 个模型在 vmaps 里只有视觉、没有碰撞几何，用 `vmo_probe.py` 可抽查）。
6. **本地已换上新 mmaps 供验收**（`maps` / `vmaps` / `dbc` **未动**）：旧的一套保留为
   `x64_Debug\mmaps_bak_before_gobake`，回滚 = 删 `mmaps` + 把备份目录改回 `mmaps` + 重启。

#### 二、新旧数据对比（关键结论）

| 数据 | 结果 |
|---|---|
| `maps` | 3586 个，抽样哈希**完全相同** ⇒ 重提取无变化 |
| `vmaps` | 8607 个，抽样哈希 + `556.vmtree` **字节相同** ⇒ 重提取无变化（**塞泰克那边的 vmap 本来就没缺**） |
| `dbc` | ⚠️ **不要覆盖**：新提取少一个 `Spell.csv`（无关），但 `Spell.dbc`、`SkillLineAbility.dbc` 内容不同 —— 现用的是**我们改过的** |
| `mmaps` | **1098 个文件变了**（GO 烘焙 + 生产配置），1721 个不变 |

#### 三、生产配置（`dev/tools/config_prod.json`）

= 出厂 `config.json` 的全部 per-map/tile 值（0/429/530-2029/530-4320/540/542/545/553/554/562/572…）
+ **两处修正**：
1. **删掉 `532/3552` 的 `maxSimplificationError: 1.0`** —— 该值让 `rcBuildContours` 失败（`MapBuilder.cpp` → `rcBuildContours` 调用处（原 :1084，行号可能已漂移））
   ⇒ **卡拉赞那一格 `mmaps/5325235.mmtile` 静默不写出**（上次全量重生成后 6.2 MB 的瓦片就是这么丢的）。
   出厂配置至今带着它，**每次生成前必须处理**；本次生成后该文件正常（4,135,624 B）。
2. **补上 `530/2234` 蛋加沼泽棚屋 `walkableRadius: 1`** —— 三层螺旋楼梯连通的那处。

（站长确认："我也不知道哪个 A/B 是对的，按昨天上云的来" ⇒ 按上述两条复刻，其余保持出厂值。）

> ⚠️ 2026-10-16 合章标注：上面两条修正（尤其第 1 条的归因）已被 **[寻路/工具] 2026-10-14/15 导航网格参数审计**（T03）复核 —— 该审计判定"556 门洞被 `walkableRadius` 蚀断"这类 A/B 归因是错的（当时同时换了二进制与配置），且 `config.json` 的 `walkableRadius` 等字段是 `int`、写小数会被静默截断；以该审计为准。

#### 四、踩过的坑（下次直接用 `dev/tools/`）

1. `vmap_assembler` 要求输出目录 `vmaps/` **先存在**，否则 `Cannot open .../vmaps/000.vmtree` 直接退出。
2. GO 烘焙的坐标约定：输入用世界坐标；生成器 mesh 空间 = `(worldY, 高度, worldX)`；
   mmtile 文件名 = `<map><tileY><tileX>`（`tileY = int(32 - world_x/533.33)`、`tileX = int(32 - world_y/533.33)`）。
   弄错的表现是"几何合并进去了、导航网格毫无变化"。
3. `GroupModel::GetBound()` 对部分模型是空的 ⇒ 包围盒要遍历真实 mesh 数据。
4. 本地 PowerShell 5.1 把脚本按 ANSI 读 ⇒ **脚本里不要写中文**（否则引号被吃掉直接语法错）。
   同理：**不要用 `Get-Content`/`Set-Content` 去改仓库里带中文的 UTF-8 文件**（会按 ANSI 解码再按 UTF-8 写回 ⇒ 整个文件双编码乱码；2026-09-30 在 `dev/README_文档导航.md` 上踩过一次，`git checkout` 回滚后用编辑器工具重做）。

#### 五、已知限制 / 站长决定不做

- **"塞泰克笼子当脱战点"不再追**。烘焙本身是生效的（实测笼子正中与路径终点都从"命中 1 个面"
  变成"**命中 0 个面**"，最近的面被推到 1.1~5.6 码外），但：
  - 洞沿到玩家只有 1~3 码，而**近战判定半径 5 码** ⇒ 怪贴洞沿就能打到人；
  - 近战一旦开打不再检查视线，所以光靠导航网格挖洞挡不住；
  - 那处 `walkableRadius = 1`（原 2）**只写在 530/2234 棚屋那一格**，不影响 556，不是本次原因。
  - 真要挡人得走"(a) 把烘焙盒子放大"或"(b) 让笼子挡视线(LOS)并让怪脱战"两条路，站长 2026-09-30 决定**不做了**。
- **全量 GO 烘焙的影响面很大**（1098 个格的文件变了，32,413 个障碍）：本地验收重点看
  "有没有本来能走、现在走不过去的地方"；不满意可以**不带 `--gameObjectInput` 重跑**（只要 8.4 分钟）。

#### 六、仍未动的待办

- 任务「失落的祭品」召唤物不消失（见本章第 7 条）。
- 塞泰克大厅同一根柱子"视野时挡时不挡"（见本章第 8 条：要按沿连线的 LOS 射线重测）。
- NPC 22275 埃匹希斯纪念碑的召唤条件（见本章第 5 条）。
- 欧比迪斯等黑龙的施法/站立动画与"吐火球无动作"（见本章第 6 条，站长决定**先不做**）。