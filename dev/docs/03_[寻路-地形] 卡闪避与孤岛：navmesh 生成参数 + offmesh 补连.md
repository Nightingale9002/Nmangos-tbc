# [寻路/地形] 卡闪避与孤岛：navmesh 生成参数 + offmesh 补连 — 2026-09-29 ~ 2026-10-15（本章合并自 6 章：[寻路/地形] 09-29/30 「卡闪避」根治调查：孤岛根因 + 两处高度查询修复 + 数据对齐、[寻路] 09-30 定案：offmesh 自动补连 + per-tile 参数微调（含工具、踩坑、上线记录）、[寻路] 2026-09-30 站长现场测出的一批待查项（**先记录，未改任何东西**）、[寻路/工具] 2026-10-14/15 导航网格参数审计：4 条覆盖是假的、2 条归因是错的、5 格静默丢失、[寻路] 2026-10-15 `[AUTOOFFMESH]` 把"补连"做进生成器（不再需要外部 offmesh 文件）、[寻路] 2026-10-15 530 手工 off-mesh 表被丢掉导致「卡闪避」——**改动生成参数时忘了 `--offMeshInput`**）

> **合章说明（2026-10-16）**：本章由 6 个旧章合并；旧结论一律保留，被后续推翻/取代的已就地标注。
> 本组按时间线排列：09-29/30 根因调查 → 09-30 定案（offmesh + per-tile）→ 09-30 站长待查清单（未改）→ 10-14/15 参数审计 → 10-15 `--autoOffMesh` → 10-15 丢表回归。

### ⚠️ 已被取代的旧结论（先看这里）
- **09-29/30 调查的「任何生成参数都修不好」** ⇒ 适用面已被 09-30 定案收窄：**缝隙孤岛**（对外 0 portal 的 3~10 poly 小分量）确实要靠 **offmesh 自动补连**；但**窄通道/窄楼梯**（多层建筑里楼梯被 `walkableRadius=2` 蚀断）＝ **per-tile `walkableRadius: 1` 可解**（赞加沼泽三层棚屋，站长实测通了）。以后两类病灶分开判，以 09-30 定案为准。
- **09-30 定案里记录的上线参数与归因** ⇒ 已被 **[寻路/工具] 2026-10-14/15 导航网格参数审计**判定「**4 条覆盖是假的、2 条归因是错的、5 格静默丢失**」：13 条 per-map/tile 覆盖里有 4 条写成小数、被**静默截断成整数**（`walkableClimb: 7.9→7`、`4.5→4`（2 条，等于默认值=空操作）、`walkableRadius: 0.99→0`）；`map 0/tile 3653` 的注释归因与 556 门洞 A/B 归因都是错的；空图说法不成立（实际静默丢了 5 格）。**凡本组写成小数的参数（含 09-30 上线记录）都要按此复核**，以该审计为准。
- **10-15 `[AUTOOFFMESH]` 宣称的「不再需要外部 offmesh 文件」** ⇒ 已被 **10-15 丢表回归那一章**部分推翻：那次把 `offmesh_530_all.txt` 当成「已被新的 `--autoOffMesh` 取代」而丢掉，**直接造成卡闪避复发**（同一位置的连接从有变无）；该章明确「**如果将来要让 `--autoOffMesh` 完全取代那张表，需要把 `maxDV` 提到 1.5、`maxComp` 提到 50**，本次没做」。当前权威做法 = **`--autoOffMesh` 与那张表一起喂**。
- **09-30 站长待查清单（5851）** 是"**先生效记录、未改任何东西**"的清单，不是已修条目（其中塞泰克笼子穿模、柱子 LOS、Kronk 站姿等各有独立后续），不得与本组已修条目混排。

---

### [寻路/地形] 09-29/30 「卡闪避」根治调查：孤岛根因 + 两处高度查询修复 + 数据对齐（2026-09-29/30）

> 关联：`ddaf5de87 回滚mmap提取规则`；新增诊断 `src/game/MotionGenerators/PfProbe.h`；离线工具在 `_agent_tmp/`。

#### 一、根因（实测钉死，不是"面的属性给错了"）

- 现场：地狱火 登陆场:歼灭 map530 `(595.2, 2789.33, 224.27)`，怪追不上人、永久 evade。日志 `findPath dtResult=0x40000040 polyLength=1 type=8(PATHFIND_NOPATH)`，而怪脚下 poly **完全正常**（`area=GROUND`、`dh=dv=0`、`walkable=YES`）。
- 离线可达性分析（`mmtile_reach_probe.py`，结论与运行日志**逐位一致**）：怪站在 **只有 3 个 poly 的孤岛** `[#879,#889,#890]` 上，**对外 0 条 portal**（把 `NAV_GROUND_STEEP` 也算进过滤器仍不通）；到目标（995,608 poly 的主大陆）缺口仅 **1.3324 码 = 5.00 格**，两侧高差 **+0.01 码**。
- **任何生成参数都修不好**（12 个变体 A/B 实测）：`walkableRadius=0/1`、`minRegionArea=1/10`、`walkableClimb=8`、`walkableHeight=2~8`、`walkableSlopeAngle=20~89` 全部无效。

  > ⚠️ 2026-10-16 合章标注：本句"任何生成参数都修不好"已被同组 **[寻路] 09-30 定案**收窄适用范围 —— 它只对"缝隙孤岛"成立（须靠 offmesh 补连）；**窄通道/窄楼梯**（per-tile `walkableRadius: 1`）是可解的，以 09-30 定案为准。
- 真因：高度场里本来就有 **1 格宽（0.2667 码）不可走缝**（几何上是一条窄沟：低 0.4~1.9 码的平面 + 79° 近垂直面，`rcClearUnwalkableTriangles(60°)` 与 `rcFilterLedgeSpans` 合法判它不可走）；`walkableRadius=2` 把它放大成 5 格（`1+2×2` ✓ 与实测吻合）。
- 普遍性（map 530 全 496 tile）：**74,285 个连通分量**、最大分量仅 37.17%、**42,877 个 1–5 poly 小孤岛**（96.6% 无任何出口；含可走面 32,488），其中 **27,240 个真实缺口 <2 码**（中位 1.338 码）。跨 tile portal 合并**一直在工作**（跨 ≥2 tile 的分量 4,640 个、覆盖 71.8% poly），碎裂主体在瓦片内部。
- 采样：棱柱 `160002`（10 poly 孤岛）、`160003`（7 poly）、地狱火（3 poly）**都在孤岛上**；`160004`（23,507 poly）与湿地桥（主大陆）不在。

#### 二、数据一致性（本次最大工程教训）

- 本地 `vmaps`（2026-08-15 提取）与 `mmaps`（2026-08-30 生成）**不是同一批**；云端 `vmaps` 是 **2024-10-15** 的外来包、`maps` 2025-06-26、而 `mmaps` 是 2026-08-30 从本地同步覆盖上去的 ⇒ **线上 vmap 与 mmap 不配套**。
- 来源已定位：`D:\Game\70\2.4.3\run.7z`（`vmaps` 8607 / `maps` 3586 / `mmaps` 2839，抽样与云端**逐字节相同**）。本地已**整套换成该套**（备份 `*_bak_20260929`），现与线上一致。
- `MMAP_VERSION` 恒为 8，只比对 magic/版本 ⇒ 规则或参数变了**不会被判过期**，热替换会**静默混用**新旧数据（对应 08-25 那次"mmap 热替换崩溃循环"）。建议照抄 AzerothCore 的做法：在 mmtile 头内嵌 recast 参数指纹。

#### 三、两处高度查询修复（都是我们自己引入的 bug）

1. **`src/game/Maps/GridMap.cpp` → [FIX-2 v2]（原 :878-912，行号可能已漂移）**：原规则 `|vmap−z|≤1 且 |vmap−map|≤3 否则丢弃` 会把**桥面/平台**这类合法上层一起丢掉（湿地桥 23.96 被判成地表 16.33）。改为**方向性判断**：命中面**高于 `.map` 地表即接受**，仍拒绝"远低于调用者的下层"（保住墓穴/洞窟保护）。
   - 实测：棱柱 160002 `GroundZ` 365.63 → **375.15**。
2. **`src/game/vmap/WorldModel.cpp` → `frontFacesOnly`（原 :395-409，行号可能已漂移）**：原判据 `n·rayDir > -0.0f`，注释却写"60° 朝上面"，**实际只丢 `n.z<0`**（竖直墙被放行）；中间版改成 `fabs(n.z) < 0.5` 仍错 —— **法线与射线都在模型空间，实例有旋转时 `n.z` 无意义**（湿地桥 M2 实例 rot≈92/52/2.5°）。最终改为**旋转无关**的 `fabs(n·rayDir) >= 0.5`（只拒绝近垂直的墙，水平面不论法线朝上朝下都算地板候选）。
   - 实测：湿地桥 `vmapH10` 由 `NONE` → **23.7740**；`GroundZ/FloorZ` 16.39 → **23.76 / 23.77**；站在桥下仍取地面 16.367（**没有被吸到桥面**）。
3. 遗留未改：`GameObjectModel::intersectRay`（**动态 GO** 高度路径）没传该标志，仍接受墙面、也不受 FIX-2 约束。`frontFacesOnly` 默认仍为 `false`，LOS / `getObjectHitPos` / `IsInsideObject` 行为不变。

#### 四、诊断工具（保留在代码里，纯诊断、非行为改动）

- `src/game/MotionGenerators/PfProbe.h`（新增）：输出 `[PFDBG] VPROBE` 行，**aura 10909 门控**（`.gps` 手动调用不门控）。字段：`terrainH / vmapTop / vmapUnder / navmesh / area / polyH / dh / dv / walkable / inc / exc` + `vmapCalc / grid / vmapMap / vmapFile / vmapTile / vmapH10 / vmapHL / vmapHU / vmapHgps / vmapNoFront`。接线点：`PathFinder.cpp`（NO-tile / INVALID_POLY / findPath FAILED）、`TargetedMovementGenerator.cpp`（水中 LOS / `PATHFIND_NOPATH`）、`MoveSplineInit.cpp`、以及 `.gps`。
- 离线：`_agent_tmp\mmtile_probe.py`（单点查询）、`mmtile_reach_probe.py`（可达性/缺口）、`mmtile_islands_probe.py` + `islands_verify.py`（全图孤岛普查）、`wmo_probe.py`（源 WMO 面级 + MOPY）、`air_analysis.py`（ADT 地形）。**注意 `.map` 格式：现用/云端那套是 int16（湿地桥地表 16.33505），8/15 那套是 float（16.58982）——离线工具读数不同就是这个原因。**

#### 五、待办

- **生成器填缝**：在 `rcErodeWalkableArea` **之前**加 `rcMedianFilterWalkableArea`（新配置项 `preErosionMedianPasses`，默认 1；另有 `seamBridgeMaxRise`）。A/B 验证中；若有效必须**整图全量重生成**（参数全局、poly 索引会变，不能单瓦片补）。风险：可能把"1 格厚薄墙"也填通，需量化。
  （后续结论见本章 09-30 定案：`preErosionMedianPasses` 实测无效，保留为默认关闭的实验开关；真正落地的是 `closeThinSeams` 填缝 + offmesh 补连。）
- **文档漂移**：本节之前的 `:1661-1678`（triSource / 分源坡度 / M2 高低判定 / 孤立 poly 清理）、`:1670`（"移除中值滤波"）、`:1647`/`:1684`（60° 阈值）**在当前源码中都不存在或与实现不符**（`ddaf5de87` 之后源码=上游），以本节为准。（行号可能已漂移，请按上下文符号名 grep 定位）
- **云端数据配套**：建议整套换成 `run.7z` 那套并**用它重生成 mmaps**（停服同步，不热替换）。

---

### [寻路] 09-30 定案：offmesh 自动补连 + per-tile 参数微调（含工具、踩坑、上线记录）（2026-09-30）

> 承接上一节。上一节的结论是"孤岛普遍、参数无解、尚未定案"，本节是**最终落地方案**，两条都已游戏内实测 + 已上线。

#### 一、最终方案（两条，按病灶类型分）

| 病灶 | 现象 | 解法 | 实测 |
|---|---|---|---|
| **A. 缝隙孤岛** | 怪站在 3~10 poly 的小孤岛上，对外 0 条 portal，永久 evade（`findPath` = `PATHFIND_NOPATH`） | **自动生成 offmesh 补连**：解析 navmesh → 连通分量 → 对"最近的非本分量 poly"逐顶点求最近点对，若 `dh ≤ 2.0 码` 且 `\|dv\| ≤ 1.5 码` 则加一条双向 offmesh | 地狱火：`type=8` → **`type=1`**，路径 10 点直达玩家 ✅ |
| **B. 窄通道/窄楼梯断连** | 多层建筑里某段楼梯不通（赞加沼泽三层棚屋：一层↔二层断、三层↔二层通） | **per-tile 覆盖 `walkableRadius: 1`**（`walkableRadius=2` 两侧各蚀 0.53 码，把窄楼梯蚀断） | 一层/二层变成同一 3619-poly 分量 ✅，站长确认通了 |

> ⚠️ 2026-10-16 合章标注：上表记录的上线参数与归因已被 **[寻路/工具] 2026-10-14/15 导航网格参数审计**判定「4 条覆盖是假的、2 条归因是错的、5 格静默丢失」——`config.json` 的 `walkableHeight/Climb/Radius` 是 `int`，写小数会被静默截断（`walkableRadius: 0.99 → 0`）；per-tile 参数与归因以该审计为准。

- 阈值扫描（离线，单瓦片 1.2 秒/次）：`dh≤1.5/dv≤1`、`≤2/1.5`、`≤3/2`、`≤6/3` 四组**都能接通**地狱火，故取**最严**的 `dh≤2.0 / \|dv\|≤1.5`（链接越少越不容易造出"本不该通"的路）。map 530 全图共 **34,609 条**。

  > ⚠️ 2026-10-16 合章标注：本句"取最严的 `dh≤2.0 / |dv|≤1.5`"是**说反了** —— 四组里最严的是 `dv≤1` 那组；该错误已被 [寻路] 2026-10-15 `[AUTOOFFMESH]` 那章就地更正，以其为准。
- 未采用：`preErosionMedianPasses`（侵蚀前中值滤波）——实测三种设置下孤岛**依然存在**（3 poly / 0 portal），无效，保留为默认关闭的实验开关。
- B 类也可用 offmesh 兜，但 per-tile 参数更"治本"（恢复真实楼梯可走），且改动面只有一格。

#### 二、工具（都在 `_agent_tmp\`，可直接复用）

| 工具 | 用途 |
|---|---|
| `gen_offmesh.py` | 读 `.mmtile` → 连通分量 → 生成 offmesh 文件；参数：`<mmaps> <map> <tiles> <out> <max_dh> <max_dv> <max_comp>` |
| `check_reach_offmesh.py` | **离线判定"两点是否连通"**，会走 link 数组（**认识 off-mesh 连接**）；`<mmaps> <tile> sx sy sz tx ty tz` |
| `mmtile_reach_probe.py` / `mmtile_islands_probe.py` | 单点/全图连通性普查（子代理产出，定位逻辑与运行期一致） |
| `patch_real_cfg.py` / `mkcfg.py` | 读写生成器配置 |

**关键：离线判定必须"认识 off-mesh"**。off-mesh 连接**不在 `neis` 里**——生成器把 off-mesh poly 追加在 `offMeshBase` 之后，用 **link 数组**连到两端。只沿 `neis` 洪水填充的工具会一直报"3 poly 孤岛"，即使实际已经通了（我们踩过这个坑）。选 poly 也要用 **Detour 的"点到三角形三维最近距离"**（extents 5），用"点包含"或"质心最近"会挑错面（同样踩过）。

**快速 A/B 流程（单瓦片约 1.2 秒）**：建一个 workdir，`maps`/`vmaps` 用 **junction 直连真实目录**（不复制 3.5 GB），`mmaps` 是自己的输出目录，然后
`MoveMapGen.exe <map> --tile X,Y --workdir <dir> --configInputPath <cfg> --offMeshInput <file> --silent`。
**真实数据目录全程不被写**。

#### 三、生成器/配置踩坑（都实际踩过）

1. **`TerrainBuilder.cpp` offmesh 行匹配的逗号运算符 bug**：原写法 `if (mapID == mid, tileX == tx, tileY == ty)` 只比较 `tileY` ⇒ 多条目文件会串瓦片。**已修为 `&&`**。
2. **配置键规则**：`MapBuilder.cpp` → 配置键拼接处（原 :1486，行号可能已漂移）是 `std::to_string(tileX) + std::to_string(tileY)`（**拼接、无补零**）⇒ tileX=22/tileY=34 → 键 `"2234"`。
3. **`--tile X,Y` 用 ADT 格号**，而 **mmtile 文件名是 (tileY,tileX)**（`5303026` → `--tile 26,30`）。搞反了会去生成另一个格子（我们浪费过时间）。
4. **`maxSimplificationError: 1.0` 会让整格消失**：`MapBuilder.cpp` → `rcBuildContours` 调用处（原 :1084，行号可能已漂移）的 `rcBuildContours` 失败 ⇒ 该格**不写出**。卡拉赞 `5325235.mmtile`（6.2 MB）就是这样丢的；删掉该覆盖后正常生成。
5. **全量重生成会跳过"无 polygon"的格**（如 `0004242`，空配置也建不出来）——需从旧套补回，否则文件数少 2。

   > ⚠️ 2026-10-16 合章标注：本条"空图，生成器永远不写"的说法已被 [寻路/工具] 2026-10-14/15 导航网格参数审计判定为**错的** —— 生成器建了这一格、跑完管线，只是 `rcBuildPolyMesh` 出 0 面才不写盘；09-30 那次全量生成有 **5 格**在旧集里是有面的，属于**静默丢失**（以该审计为准）。
6. `MMAP_VERSION` 恒为 8，只比对 magic/版本 ⇒ **不可把新旧数据混用**（历史上热替换崩过）；要换就整目录换。
7. offmesh 的 tile 键必须与生成器一致（即上面第 3 条的 ADT 格号顺序），写成文件名顺序会**静默丢链接**。

#### 四、上线记录（2026-09-30，云端实测）

1. 本地全量重生成：2836 文件 / 2.12 GB（含 18 个 `go*.mmtile` transports），补回卡拉赞 + `0004242` ⇒ **2838 文件**（与旧套一致）。
2. 打包 `mmaps_new_20260930.tar`（2.12 GB）→ scp 到云端 → **两侧 md5 `744e0784…` 一致**。
3. 云端解压到暂存 `/opt/mangos/data/mmaps_new`（2838 文件，现役不动）。
4. **换名上线**（云端 mangosd 无 systemd 单元，是裸进程 + `/etc/cron.d/mangos_watchdog` 每分钟守护）：
   ① 暂停 watchdog（改名 `.disabled`）→ ② `pkill -x mangosd` → ③ `mv mmaps mmaps_bak_20260930 && mv mmaps_new mmaps` → ④ 恢复 watchdog（它会在 1 分钟内自动拉起）。
5. 结果：mangosd pid **20768**、8086 监听 ✅、realmd 3724 ✅、`World initialized` ✅、**启动日志无 mmap/vmap 告警**。
6. **回滚**（秒级）：`cd /opt/mangos/data && mv mmaps mmaps_broken && mv mmaps_bak_20260930 mmaps`，然后 `pkill -x mangosd` 让 watchdog 拉起。
7. 磁盘：顺手删了 2 个 core dump（2 GB）与 `mmaps_bak_oldrun`（2.1 GB）。

#### 五、仍待观察 / 待办

- **副作用监控**：34,609 条补连意味着 3.4 万处"差 1~2 码的缝"被接通，绝大多数是"同高地面上的缝"（dh 中位 1.555、`\|dv\|` 中位 0.533），但**不排除少量是真实沟坎**。留意"怪跨过本该挡人的沟"。
- **B 类的面**：`walkableRadius=1` 会让该格生物贴墙更近（0.27 码 vs 0.53），目前只用在赞加沼泽棚屋那一格；其它窄楼梯/窄通道若同样症状，用同样办法逐格加。
- **军团高射炮**（40075/40109/41603）：① 命中动画与 debuff 之间存在延迟；② 开火时炮**不转向目标**。
- **捉以太鳐任务**：无需先把以太鳐打虚弱即可用绳捆。
- **炮弹 dummy（23155）有名字**，未对普通玩家隐藏。

---

### [寻路] 2026-09-30 站长现场测出的一批待查项（**先记录，未改任何东西**）（2026-09-30）

> ⚠️ **合章状态标注（2026-10-16）**：本节是站长现场测出、**先记录、未改任何东西**的待查清单，**不是已修条目**；其中塞泰克笼子穿模、"柱子不挡视野"、埃匹希斯纪念碑等条目后来各有独立结论（见本章及 T01 / T24），请勿与本组"已修/已上线"条目混排。

站长在本地/云端实测提出的清单，这里先按原文存档，逐条查完再拆成独立章节。

#### 1. 塞泰克大厅（map 556，实例 2）：笼子不挡路，怪物能穿过去

站长的 `.gps` 记录（第一点，笼内）：
```
X: -160.813004 Y: 157.042999 Z: 0.094095 Orientation: 1.082100
grid[31,32] cell[11.4] InstanceID: 2
GroundZ: 5.007812   FloorZ: 0.010762   Have height data (Map: 0 VMap: 1)
```
判读：`FloorZ = 0.011` 说明**这个位置 vmap 是命中了的**（笼子作为 WMO/M2 有面），`GroundZ = 5.008`。
站长原话：「这里有一个笼子，应该是一个卡闪避的脱战点，但是怪物能穿过笼子」。

待查方向：
- 这是"笼子属于 WMO/M2 vmap 命中但**没有对应碰撞体积**（只有视觉面）"，还是"vmap 命中了但 navmesh 在这格把笼子内部与外部连成一片"（即 mmap 生成时没有把笼壁切出来）。
- 结论要靠 `mmaps/556*.mmtile` 看该点附近的多边形连通性 + `vmaps` 看笼子模型的碰撞面分布，两边对照。

#### 2. 塞泰克大厅：同一根柱子，视野时挡时不挡 —— 【2026-09-30 数据层复查：数据是"挡"的，问题不在 vmap】

站长记录的两个点（柱子两侧）：
```
X:  35.339680 Y: 313.308319 Z: 25.336370   grid[32,32] cell[1.9]   GroundZ: -200000  FloorZ: -200000
X:  10.940949 Y: 303.282715 Z: 26.605505   grid[32,32] cell[0.9]   GroundZ: -200000  FloorZ: -200000
```
站长原话：「这两个点中间应该有一个柱子，但是不卡视野，需要检查。我再次测试同一个柱子又卡视野了，需要检查」。

**2026-09-30 复查结论（用新工具直接在 vmap 网格上打射线，`dev/tools/vmap_los_probe.py`）**：

- 坐标换算按核心同款公式 `VMapManager2::convertPositionToInternalRep`：`(mid - x, mid - y, z)`，`mid = 0.5×64×533.33333 = 17066.667`。
- 两点换算后 = `(17031.33, 16753.36, 25.34)` 与 `(17055.73, 16763.38, 26.61)`，连线长 **26.41 yd**。
- 结果：**这条线被 `Demon_Wing.wmo` 的 WMO 碰撞面挡住**（首个交点 t=0.237 落在 game(29.55, 310.93)，第二个 t=0.795 落在 game(15.94, 305.34)，进出各一次）。
- 扫参：眼高 0/1/2/3/4/5/6/7/8/9/10/12 yd、两端高差 0~8 yd 的各种组合，**全部命中（hits 3~12）**；`ignoreM2Model` 两种模式结果一致（因为挡路的是 WMO，不是 M2）。
- 因此：
  1. 这条连线"不卡视野"**不是数据缺失**，`GroundZ/FloorZ = -200000` 只说明那两点所在竖直列没有水平面（层高查询只接受近水平面），与"两点之间有没有柱子"无关；
  2. 之前文档里"`WorldModel.cpp` → `frontFacesOnly`（原 :395，行号可能已漂移）会在柱子背面丢弃碰撞面 ⇒ 从某些角度看穿"的猜测**不成立** —— 该参数**只用于高度查询**（我们自己的补丁，注释里写明"line of sight, object hit 完全不受影响"），LOS 路径始终 `frontFacesOnly=false`；
  3. 剩下两种可能，都需要一次带坐标的现场复现才能定案：
     - 复现时用的"目标"不是这两个点（`.los` 取的是**当前选中单位**的位置，且目标的 z 会再加 `player->GetCollisionHeight()`）；
     - 当时该实例的 vmap 树没加载成功 —— `VMapManager2::isInLineOfSight()` 在 `GetMapTree()` 找不到树时**直接返回 true（= 通视）**，表现为"不卡视野"，重新加载后又恢复（"再测又卡了"）。
- **复现配方（下次现场直接照做）**：站在记录点 → 选中柱子对面的目标 → `.los` → 记录 `Normal` / `M2` 两列 + 双方 `.gps`；随后本地用
  `python dev/tools/vmap_los_probe.py ray 556 x1 y1 z1 x2 y2 z2 2 2` 直接对照（工具会打印命中点、模型名与 WMO/M2 属性）。

**2026-09-30 二次复查（站长重申"有时挡有时不挡"）—— 做了敏感性扫描 + 增强 `.los` 诊断**：

- 新增离线扫描 `_agent_tmp/los_sweep.py`（复用 `vmap_los_probe.py`）：把起点在 **x/y 各 ±2 码、0.5 码步进（9×9=81 点）**、
  两端眼高 **0~4 码（0.5 步进，9×9）** 全部组合扫一遍。结果：**81/81 全部"挡"，眼高全组合也全部"挡"，不挡样本 0 个**。
  ⇒ 用这两个点时，"不挡"**不可能**由几何造成（既不是 M2 与否、也不是高度差）。
- 于是把剩下的两个成因做成**可现场判定**的诊断（`Chat/Level3.cpp` 的 `.los`，`[LOS-DIAG]`）：
  现在会打印
  `Los check: Normal: … M2: … gameplay: … | vmapTile=… losCalc=… heightCalc=… | src=(…) ch=… dst=(…) ch=… | firstHit=hit|none(…)`
  - `gameplay` = 与法术/近战同款判定（`IsWithinLOSInMap(target, true)`，用**目标自身**碰撞高度）；
  - `vmapTile` = 该图这一格的 vmap 是否**真的加载了**（`IVMapManager::IsTileLoaded`）；
    `VMapManager2::isInLineOfSight()` 在 `GetMapTree()` 找不到树时**直接返回 true（通视）**，所以
    "有时不挡"很可能就是这个（按实例状态，重进本会变）——`vmapTile=0` 即可一眼确认；
  - `firstHit` = vmap+动态 GO 树的**首个命中点**（`Map::GetHitPosition`），挡在哪一目了然；
  - 两端各自打印坐标与**碰撞高度**（旧版终点用的是玩家碰撞高度而不是目标的，容易误判）。
- 另外把"vmap 加载失败"从 `LOG_FILTER_MAP_LOADING` 调试级提升为 **error 级日志**
  （`Maps/GridMap.cpp`）：以前 vmap 加载失败会**静默**表现为"视线永远通畅"，现在 `Server.log` 里会留下
  `VMAP: could not load vmap data for map … (id …, tile …)`。
- **下次现场只需**：选中目标 → `.los` → 把整行贴给我（配合 `.gps`）。若 `vmapTile=0` ⇒ 是加载问题；若 `vmapTile=1` 且 `Normal/gameplay` 不同 ⇒ 是碰撞高度/判定口径；若 `firstHit` 落在两点之外 ⇒ 是测试点与我扫描的两点不同。

#### 3. NPC 23253（Kronk）站姿：官服是坐着的，这里是站着

- `creature_addon` 里 guid **91790** 的行存在，但 `stand_state` 为 **NULL** ⇒ 默认站立。
- 修法候选（**数据改动，待批准**）：`UPDATE creature_addon SET stand_state = 1 WHERE guid = 91790;`（1 = SIT）。

#### 4. 任务 11010 与 11102 可以同时接（同名 Bombing Run）

- 两行 `quest_template` 数据**完全一致**：`ZoneOrSort = 3522`、`QuestFlags = 128`、`ExclusiveGroup = 0`、`NextQuestInChain = 11023`、`PrevQuestId = 11062`。
- 给予者也是同一个 NPC **23120**（`creature_questrelation` 两条都在）。
- **不是我们的数据漂移**：官方参考库 `tbcdb_ref` 同样有这两条给予关系。
- 修法候选（**数据改动，待批准**）：给两条设同一个非 0 的 `ExclusiveGroup`（接了一个就锁另一个）；或者按官服只保留其中一条。需要先确认官服到底给的是哪一个（11010 是旧版、11102 是补丁后重发的可能性最大）。

#### 5. NPC 22275（埃匹希斯卫士）/ 埃匹希斯纪念碑"没完成也会召唤" —— 【2026-09-30 链条查清 + 扣碎片已修，失败也召唤待站长定】

**完整触发链（这次全查通了）**：
1. 纪念碑 = GO **185944**（type 2 QUESTGIVER，`data3 = gossipID 8704`，7 个刷点，respawn 180s）；遗物 = GO **185890**（`data3 = 8703`）。
2. 闲聊选项：
   - `gossip_menu_option(8704,0)` = 「Insert **35** Apexis Shards, and begin!」，`action_script_id = 870401`，`condition_id = 467`
     → `conditions 467` = `type 2 CONDITION_ITEM, 32569 × 35`（背包里有 35 个埃匹希斯碎片）
   - `gossip_menu_option(8703,0)` = 「Insert **1** Apexis Shard, and begin!」，`action_script_id = 870301`，`condition_id = 466`（32569 × 1）
3. `dbscripts_on_gossip`：`870401` → command 15 施放 **41139**（Simon Game, begin game, group）；`870301` → 施放 **41137**（solo）。
4. 法术链：`41139 → 41146`（"…(Get Reagents)"，**Reagent1 = 32569 × 35**）`→ 39993`（START timer）→ 触发 AI 事件启动游戏；
   `41137 → 41145`（Reagent1 = 32569 × 1）同理。
5. 游戏由兔子 **22923**（小）/ **23378**（大）的 `npc_simon_game_bunnyAI` 跑（`blades_edge_mountains.cpp`）。
6. 卫士来源：**41952**「Simon Game, Group Reward pre-spell, Apexis Summoning 1」`Effect = 140 → 41124`，
   `41124` = `Effect 28（SUMMON）EffectMiscValue1 = 22275` ⇒ 召唤埃匹希斯卫士。
   41952 只在 `npc_simon_game_bunnyAI` 里被施放两次，且**只对大型事件（纪念碑）**：
   - `blades_edge_mountains.cpp` → `DoCompleteLevel()`（原 :618，行号可能已漂移）：第 6 关（`SIMON_BIG_LEVEL_SUMMON`）**通关时** ⇒ 奖励流程（给 Apexis Vibrations + 召卫士）；
   - `blades_edge_mountains.cpp` → `DoCleanupGame()`（原 :687，行号可能已漂移）：**失败清理时**（玩家连点错/超时 5 tick）⇒ 也召卫士。
7. 卫士掉落物 = **32697 Apexis Guardian's Head**，任务 **11059「纪念碑的守护者」`ReqItemId1 = 32697`**。

**已修（明确是 bug，与泰罗克祭品同一类坑）**：**碎片从来没被扣过**。
`41145 / 41146` 的试剂挂在"被触发"的法术上，而 `Spell::IgnoreItemRequirements()`（`m_ignoreCosts = m_IsTriggeredSpell && …`）
让 `TakeReagents()` 直接返回 ⇒ 闲聊里写"插入碎片"，实际一个都不扣，**遗物与纪念碑都能无限重开**（= 站长说的"乱召唤"）。
- 修法（`blades_edge_mountains.cpp`，代码层）：在 `npc_simon_game_bunnyAI::ReceiveAIEvent` 的
  `PHASE_INACTIVE + AI_EVENT_CUSTOM_A`（游戏开始，`pInvoker` 就是点碑的玩家）处，先检查再 `DestroyItemCount(32569, 1 或 35, true)`；
  碎片不够就不开局。未改 `spell_template` / 条件表。
- 本地：编译 ✓、部署 ✓（md5 `B46135E97A0413F1EC4D2A8F4D86E102`，`World initialized`）、提交 `0269ff5f4`；
  云端源码已同步（md5 `6b3d9a1c3ec4143867f2f87e9a84e566`），随 10-01 nightly 编译部署。
- 待游戏内验证：插碎片开局后背包 `32569` 分别 -1 / -35；不够时不开局。

**已修 ②（站长 2026-09-30 定案："失败也召唤卫士是错的"）**：`DoCleanupGame()` 里那次 `41952` 已**删除**
- 保留：`SPELL_VISUAL_GAME_FAILED`（视觉失败）+ 四色按钮锁 + `SPELL_SWITCHED_OFF` + 音效 + `Reset()`；
  **没有**另加惩罚法术（未采用 41241 替代，避免自行发明机制）。
- 卫士现在**只在大型游戏第 6 关通关时**出现（`DoCompleteLevel()`，`SIMON_BIG_LEVEL_SUMMON`）。
- 上游对照：`D:\Game\cmangos\mangos-tbc` 同处是 `if (m_bIsLargeEvent) player->CastSpell(..., SPELL_SIMON_GROUP_REWARD, ...)` ⇒ 这是我们有意偏离上游的一处（已在本注释里写明理由）。
- 本地：编译 ✓、部署 ✓（md5 `4485D625D35C29EBF97B9B4853A7FF8F`，`World initialized`）、提交 `0269ff5f4`；
  云端源码已同步（md5 `b714e7f2b31bfcc8ebfa5541a1685579`），随 10-01 nightly 编译部署。
- 待游戏内验证：故意失败（点错/超时）**不再出现**埃匹希斯卫士；正常通到第 6 关仍会出现。

#### 6. 欧比迪斯等黑龙"吐火球没有施法动作"

- 技能来源查清了：**EventAI**（`creature_ai_scripts` 2328101..2328111 / 2328201..2328209），不是 `spell_template` 的问题。
  火系技能：40032 Fiery Breath（6s，castFlags=1=CAST_INTERRUPT_PREVIOUS）、9573 Flame Breath（5s）、
  40719 Flame Buffet（Insidion）、40717 Hellfire（Obsidia）、另有 40505 Cleave / 15847 Tail Sweep / 36922 Bellowing Roar。
- **我们的 EventAI 与上游 WotLK cmangos 的 `wotlkmangos.creature_ai_scripts` 逐行一致** ⇒ 不是我们改坏的。
- `spell_template` 数据（来自客户端 DBC）：40032/40719/40717 的 `CastingTimeIndex = 1`（瞬发），只有 9573 = 5。
- 待查方向：瞬发法术客户端不播"施法姿态"，动画只来自 `SpellVisual` 套装；但**官服同一份客户端数据却能看到动作**，所以嫌疑落在**服务端给的动画状态**上——这几条龙 `InhabitType = 4` 会永久带 levitate（飞行动画），可能把施法动画压掉了。**[AIR-CLAMP] 上线后要复测这一条**。

#### 7. 任务「失落的祭品」召唤出来的单位不消失

站长 2026-09-30 报：**召唤过之后不消失，需要检查**。
- 待查：先定位是哪个任务/哪次召唤（`quest_template` 里标题含"失落的祭品"的 entry）、召唤走的是 `SummonCreature` 的哪种 despawn 类型（`TEMPSPAWN_*`）、还是 EventAI / dbscript 召唤。
- 常见根因：`TEMPSPAWN_MANUAL_DESPAWN` 没有对应的手动 despawn、或召唤物没有绑到任务结束事件上。查完再定修法。

#### 8. 关于"没有 .map"的重要澄清（站长 2026-09-30）

**有些地图区域没有 `maps/*.map` 是正常的**：那说明该区域**没有 ADT 地面，只有 WMO 模型**（实例图基本都是这种）。
- 所以 `556`（塞泰克大厅）没有 `.map`、`vmaps` 是 **non-tiled**（只有 `556.vmtree`、没有 `556_xx_yy.vmtile`）**都属于正常**，不是数据缺失 —— 原先"vmap 对 556 缺几何"的推断要按这条重新审视。
- `.gps` 里 `Map: 0 VMap: 1` 正是这个含义：没有 ADT、但有 WMO 碰撞。
- 相应地，"柱子不挡视野"**不能再归因于 vmap 数据缺失**：柱子在 WMO 里，LOS 应当命中。两个待查点本身 `vmapH10/HL/HU = NONE` 只说明**那两点所在的竖直列**在搜索距离内没有面（点悬在结构中间是正常的），与"两点之间有没有柱子"无关 —— 要用**沿两点连线的 LOS 射线**判定，而不是这两点的竖直查询。

---

### [寻路/工具] 2026-10-14/15 导航网格参数审计：4 条覆盖是假的、2 条归因是错的、5 格静默丢失（2026-10-14/15）

> **起因**：排查"怪物悬空"（`.gps` 实测 Z 比 FloorZ 高 0.62 码）时把 **体素高度 `ch` 从
> `BASE_UNIT_DIM`(0.2667) 调到 `0.1778`**，过程中顺手把整套 mmap 参数审计了一遍。
>
> **关联**：`4ca129086`、`629a637a3`（mmap 生成器）、`dev/tools/config_prod.json`、
> `_hf_dump/` 下的审计脚本（`climb_probe.py` / `spot_probe.py` / `poly_gap.py` /
> `doorway_ab.py`；普查脚本在 `_hf_530/offmesh_census.py`）。
>
> ⚠️ **本章全部是只读审计 + 临时目录里的生成实验**，没有改过一行生产代码，
> `x64_Debug\mmaps`、`_regen` 全程未动（除 556 那一格见 §6）。

#### 一、`config.json` 的四个数值字段是 `int`，写小数会被**静默截断**

`MapBuilder.cpp` → 配置读取段（原 :71-74，行号可能已漂移）：

```cpp
config.walkableSlopeAngle = j["walkableSlopeAngle"].get<float>();   // 唯一的 float
config.walkableHeight      = j["walkableHeight"].get<int>();
config.walkableClimb       = j["walkableClimb"].get<int>();
config.walkableRadius      = j["walkableRadius"].get<int>();
```

**13 条 per-map/tile 覆盖里有 4 条写的是小数，实际生效值是截断后的整数：**

| map / tile | 配置里写的 | **实际** | 真实数值 | 后果 |
|---|---|---|---|---|
| **0 / 3653** | `walkableClimb: 7.9` | **7** | 1.8667 码 | 注释里"贴着 8 的临界值"**不存在** |
| **545**（整图） | `walkableClimb: 4.5` | **4** | 1.0667 码 | **等于默认值 —— 纯空操作** |
| **554**（整图） | `walkableClimb: 4.5` | **4** | 1.0667 码 | 同上 |
| **562**（整图） | `walkableRadius: 0.99` | **0** | 0 | **完全无腐蚀**（作者本意是"约 1"，实际是 0，意外） |

**证据**是盘上 `.mmtile` 头 `base+68` 记的实际值（配置值 × `BASE_UNIT_DIM`）：

```
0005336.mmtile  ->  walkableClimb 1.867 码   (7 × 0.2666666，不是 7.9 × 0.2666666 = 2.1067)
5453131.mmtile  ->  walkableClimb 1.067 码   (4，不是 4.5)
5621930.mmtile  ->  walkableRadius 0.000 码  (0，不是 0.99 × 0.2666666 = 0.264)
```

**⇒ 以后写 per-map 覆盖只能写整数。** 想要小数必须先把字段改成 `float`（`walkableSlopeAngle`
是 float，可以写小数）。

#### 二、`map 0 / tile 3653` 那条的注释**归因是错的**

配置注释原文：`walkableClimb <= 8 else .go c 1000403 goes over the edge`

隔离实验（**各生成一遍 map 0 全图，512 格**，只用配置文件区分）：

| 变体 | `0005336.mmtile` | 相对全默认 |
|---|---|---|
| `maxSimp 1.0` + `detailSampleDist 0.5` + `walkableClimb 7.9` | 2,652,036 B | +57.1% |
| `maxSimp 1.0` + `detailSampleDist 0.5`（**只去掉 climb**） | 2,645,268 B | +56.7% |
| 全默认 | 1,687,592 B | — |

- `as_is` vs `noclimb`：差 **6,768 B = 0.26%**
- `noclimb` vs `climb4`：差 **957,676 B**

**⇒ `walkableClimb` 只贡献 0.26%；让那一格变化 57% 的是同一条里那**两个没有注释**的参数
（`maxSimplificationError: 1.0`、`detailSampleDist: 0.5`）。注释把功劳记在了错误的旋钮上。**

而且**只影响这一格**：512 格里 **511 格逐字节相同**。

> 附带：`walkableClimb` 在管线里同时往**相反**方向使劲 ——
> ② `rcFilterLowHangingWalkableObstacles` 让它更容易走 vs
> ③ `rcFilterLedgeSpans` 让它更容易被判成"边缘、不能走"。
> 这正是"<= 8 否则掉下边缘"这种双向约束的由来，也是它作为旋钮很"钝"的原因。

#### 三、556 门洞那条 A/B 结论**也是错的**

`_ab_556/config_B.json` 的注释：`Sethekk Halls - 门洞被 walkableRadius 蚀断`。

**用今天这套二进制、默认 `walkableRadius: 2`、`config_A`** 重新生成 556（tile 5563131），
沿 `世界Y = 150.30` 扫 `世界X 40.00 → 48.00`：

| 变体 | 门洞（X 43.25~45.00） |
|---|---|
| 现役生产 `5563131.mmtile`（09-30，120,376 B） | **........  全是空洞** |
| 今天二进制 + `config_A`（**默认 radius 2**） | XXXXXXXX 有面 |
| 今天 + `ch=0.2667` | XXXXXXXX 有面 |
| 今天 + `preErosionMedianPasses: 0` | XXXXXXXX 有面 |
| 今天 + `ch=0.1778` | XXXXXXXX 有面 |

**并排除了全部其它变量**：`go_bake_all.txt` 里 **map 556 一条都没有**；`offmesh_530_all.txt`
只有 530；`_regen\vmaps\556.vmtree` 与 `x64_Debug\vmaps\556.vmtree` **md5 完全相同**；
`closeThinSeams` 在 556 只 `closed=1`。

**⇒ 真正的变量是 09-30 那个二进制 / 那份数据，不是 `walkableRadius: 1`。**
那条 A/B 同时改了两样东西（配置 + 换了生成器），把功劳记给了配置。

#### 四、`closeThinSeams` 在**静默**修补，默认不打日志

生成器内置的填缝函数（`MapBuilder.cpp` → `closeThinSeams()`（原 :1548-1694，调用点原 :1878，行号可能已漂移），`4ca129086` 引入；2026-10-16 更正：原写 `MapBuilder.cpp:1299-1445`，实为该符号 1548-1694），在
`rcBuildCompactHeightfield` **之前**跑：只处理"整根柱子一个可行走 span 都没有"的格子，
要求有对面一对可行走邻居、高差 ≤ `walkableClimb`、且柱子里几何没高出邻居
`walkableClimb + seamBridgeMaxRise`（默认 0），通过就把柱子截到邻居高度补一个 span。

**map 530 全图实测**（`MMAP_SEAM_STATS=1`，496 tile）：

```
closed   196,371    其中 rise<=1: 188,701 (96%) / 2-4: 4,893 / 5-8: 2,767 / >8: 10
wall     295,493    1.5%
steep  11,012,499   54.2%
noFlank 8,632,822   42.5%
```

**它补了 19.6 万根柱子 —— 而且默认一个字都不打。**
⇒ 我们"看到的结果"和"参数表看起来的样子"之间已经隔了一层看不见的修补。
**排查任何寻路问题时，先开 `MMAP_SEAM_STATS=1` 看一眼。**

#### 五、"空图，生成器永远不写"是**错的** —— 实际静默丢了 5 格

旧说法（本章别处 / 前人记录）：`0004242.mmtile` 是空图，生成器永远不写，要从归档补回。

**真相**：09-30 生成日志里的原话是

```
[Map 000] [42,42]:  No polygons to build on tile!
```

生成器**建了**这一格、喂了 `0004242.map`（**66,642 B 的实几何**）、跑完整个 Recast 管线，
但 `rcBuildPolyMesh` 出来 **0 个面** → 不写盘（`MapBuilder.cpp` → 判断与 printf 两处（原 :1442-1449，printf 在 :1448；2026-10-16 更正：原写 `MapBuilder.cpp:1199`，实为 1442-1449 判断 / 1448 printf；:1199 是 `offMeshConnections.append`））。
而旧集里 `0004242.mmtile` 有 **628 个面 / 101,232 B**（2025-06-26，与 `.map` 同日）。

**09-30 那次全量生成的 `No polygons to build on tile!` 共 54 条**，其中
**只有 5 格在旧集（`mmaps_archive_20260929`）里是有面的**：

| map | tile | 旧集面数 | 旧集大小 |
|---|---|---|---|
| 000 | [42,42] | 628 | 101,232 B |
| 169 | [36,35] | 632 | 169,364 B |
| 566 | [26,29] | 850 | 142,012 B |
| **566** | **[27,29]** | **5,615** | **1,028,112 B** |
| 566 | [28,30] | 9 | 2,012 B |

其余 **49 格本来就是空的**（旧集里也没有对应文件），所以"空图"只对它们成立。

⚠️ **一次干净目录的全量重生成会丢掉这 5 格**；09-30 那次没丢，是因为**手工从旧集取回**了。

> **未查清**：这 5 格为什么在这次参数下产出 0 个面（是坡度刷掉了、腐蚀吃掉了、
> 还是 region 建不出来）。**这是独立待办**，不能再用"空图"糊过去。

#### 六、体素高度 `ch` 的改动与残留问题

**动机**：导航面比真实地面**永远偏高**（map 556 大厅 805 点采样：中位 +0.320 码 / P90 +0.490 /
最大 +1.051），根因是**体素高度 `ch` 的量化**，与 Recast 参数无关（原始数据 +0.331、调过参数的 +0.320）。

**改法**（`MapBuilder.h` / `MapBuilder.cpp`，**已于 `962939d7c` 提交**（2026-10-14 21:07，与 `--autoOffMesh` 同一提交）；2026-10-16 更正：原写"未提交"）：

```cpp
const static float CELL_SIZE   = BASE_UNIT_DIM;      // cs：水平格宽，**保持原值**
const static float CELL_HEIGHT = 0.1777778f;         // ch：垂直格高 = BASE_UNIT_DIM * 2/3
```

⚠️ **`cs` 绝对不能跟着改**：本 fork 把一张 533 码的格子切成
`TILES_PER_MAP(25) × VERTEX_PER_TILE(80)` 个子格，总覆盖 = `25*80*cs`。
**`cs` 一变，格子就被截断**（实测 map 556 只出 2/4 格）。

⚠️ **`walkableHeight` / `walkableClimb` 传进 Recast 的是**体素数**，配置值的单位是
`BASE_UNIT_DIM`。** `ch` 一改这两者就错位 —— 裸改会让 `walkableClimb: 4` 从 1.07 码缩到
0.71 码，可行走面积暴涨（map 530 从 416 MB 涨到 **546 MB，+31%**）。
现在 `buildCommonTile` 开头做了折算：

```cpp
cfg.walkableHeight = (int)roundf(BASE_UNIT_DIM * float(tileCfg.walkableHeight) / CELL_HEIGHT);
cfg.walkableClimb  = (int)roundf(BASE_UNIT_DIM * float(tileCfg.walkableClimb)  / CELL_HEIGHT);
```

**残留问题（未修）**：`round` 带来的量化偏差，只影响那几个小数覆盖：

| map / tile | 配置 | 折算体素 | Recast 侧实际 | Detour 侧记录（`.mmtile` 头） | 差 |
|---|---|---|---|---|---|
| 0 / 3653 | 7.9 | 11.85 → **12** | 2.1333 码 | 2.1067 码 | +1.3% |
| 553（整图） | 9.0 | 13.50 → **14** | 2.4889 码 | 2.4000 码 | +3.7% |

⇒ Recast 侧的判定和 Detour 侧的记录**不一致**。修法是两边都按 `round` 后的体素值写。

**另外两处改动**：
- `dep/recastnavigation/.../RecastMeshDetail.cpp` → 删除硬编码 `+ chf.ch` 处（原 :1329，行号可能已漂移）
  （`verts[j*3+1] += orig[1] + chf.ch;` → `verts[j*3+1] += orig[1];`）。
  它让细节网格整体抬高一个 `ch`。**删掉后细节网格才贴地。**
- `x64_Debug\mmaps` 里 556 的 4 个格子已换成 ch=0.1778 版
  （旧的 C 变体备份在 `x64_Debug\mmaps\_bak_20261014_ch02667\`）。

**收益**：556 大厅上浮量 中位 **+0.320 → +0.177**（↓45%），P90 +0.490 → +0.324，最大 +1.051 → +0.507。

#### 七、⚠️ 工具陷阱：两个 reach probe **不认 off-mesh link**

`dev/tools/mmtile_reach_probe.py` 和 `mmtile_islands_probe.py` **只沿 `dtPoly::neis` 洪水填充**
（`dev/tools/mmtile_reach_probe.py` 里 `links` 出现 **0 次**；`dev/tools/mmtile_islands_probe.py` 里出现 **5 次**——`n_int_links`/`n_ext_links`，行 332/337/341/378/379；2026-10-16 更正：原写"两个文件里 `links` 出现 0 次"）。而 off-mesh 连接**不在 `neis` 里** —— 生成器把 off-mesh
多边形追加在 `offMeshBase` 之后，通过 tile 的 `dtLink` 数组
（`dtPoly.firstLink` / `dtLink.next`）连到端点。

**⇒ 用这两个工具查"补连有没有生效"，会全部报成没通。**

认 link 的工具：`_agent_tmp/check_reach_offmesh.py`（单格点对点）、
`_hf_530/offmesh_census.py`（整图分量，另带"不带 link"的对照组）。

#### 八、530 的 off-mesh 补连在 ch 改动下**完整保住**

用当前二进制（ch=0.1778）+ **生产配置 + `offmesh_530_all.txt` + `go_bake_all.txt`**
重新生成 map 530，与现役 `_regen\mmaps` 对照：

| | 新 ch=0.1778 | 旧生产 |
|---|---|---|
| tile | 496 | 496 |
| 体积 | **422.5 MB** | 423.3 MB（−0.2%） |
| **off-mesh 多边形** | **33,838** | **33,838** ✅ 完全相同 |
| link 边（遍历到的） | 5,106,276 | 5,129,940 |
| 瓦片内分量（带 link） | 214,471 | 212,666 |
| 补连消掉的分量（带 vs 不带 link） | 49,924 | 51,118（差 −2.34%） |

点位验证（文档里那个"地狱火 3-poly 孤岛"，tile 5303026）：
该点所在分量 **旧 166 面 / 新 172 面**（补连之前是 **3 面**）。

> ⚠️ 口径：这是**瓦片内部**分量，**没有**合并跨 tile portal，
> 所以绝对数不能和本章别处的"全图 74,285 个分量"直接比（那个数含跨格 portal）。

#### 九、547 门洞：**删腐蚀没用，挡路的是硬编码的 50° STEEP 带**

站长指出奴役围栏（map 547）"官服有一条路可以走，我们走不了"。
面 #671 是 **2 个面的孤岛**，水平缺口 1.708 码、但比下方主分量**高 2.933 码**（≈60°）。

**实验：`walkableRadius: 0`（完全删掉腐蚀）重新生成 547**：

| | 现役 radius=2 | 无腐蚀 radius=0 |
|---|---|---|
| poly | 5,293 | 7,850（**+48.3%**） |
| 体积 | 943,036 B | 1,379,964 B（**+46%**） |
| 分量 | 666 | 661 |
| 最大分量 | 574 | **824（+43.6%）** |
| ≤5 poly 小分量 | 542 | 463 |
| **#671 所在分量** | **2 面** | **12 面** |
| **连上主分量了吗** | **否** | **否** |

**⇒ 删腐蚀整体有改善（主分量 +43.6%、小孤岛 −79），但救不了这一格。**
挡路的是旁边那些 `GROUND_STEEP` 面，而 STEEP 是**硬编码的 50°**，来自调用点 **`MapBuilder.cpp` → `rcModAlmostUnwalkableTriangles` 调用处（原 :1864，行号可能已漂移）**
（`rcModAlmostUnwalkableTriangles(m_rcContext, 50.0f, ...)`；2026-10-16 更正：原写"STEEP 是 `MapBuilder.cpp:35` 里硬编码的 50°"，实为调用点 :1864；:35 是函数定义）：

```cpp
rcModAlmostUnwalkableTriangles(m_rcContext, 50.0f, tVerts, ...);   // 50° 写死
```

50~60° 的面被标成 `NAV_AREA_GROUND_STEEP`，而**过滤器不含 STEEP**——⚠️ **该"不含"只适用于不含 `ENABLE_PLAYERBOTS` 宏的构建**（`build_nobot` / `build2`）
（本段原写"`PathFinder` 的 bitmask 只有 GROUND|WATER|MAGMA"⇒**生物和玩家都永远走不上去**；2026-10-16 更正：在 `BUILD_PLAYERBOTS=ON` 的构建 `build1` 里**生物含 STEEP**（`PathFinder.cpp` → 生物 walk 过滤器（原 :1353，行号可能已漂移））——本段的"不含/永远走不上去"只对不含该宏的构建成立；另见下文 9706 起的更正）。

**待决定**：把 50° 抬到 60~70（或做成 per-map 配置）。
风险 —— STEEP 现在是故意做的"谁都走不了"的障碍，放开后会有本该是墙的 50~60° 面变成可走。

#### 十、审计脚本位置（**不提交 git**）

| 脚本 | 用途 |
|---|---|
| `_hf_dump/climb_probe.py` | 读每个 `.mmtile` 头里实际记录的 `walkableHeight/Radius/Climb`，并按图统计 |
| `_hf_dump/spot_probe.py <mmaps> <map> <世界X> <世界Y> [半径]` | 单点导航面诊断：最近若干面的面积类型/高度/分量大小 + 覆盖网格 + vmap 层与坡度 |
| `_hf_dump/poly_gap.py <mmaps> <格文件> <面号>` | 某个面到最近其它分量的 `(dh, dv)`，并判定 offmesh 规则会不会连它 |
| `_hf_dump/doorway_ab.py` | 556 门洞 A/B（沿 Y=150.30 扫 X 40→48 的覆盖） |
| `_hf_530/offmesh_census.py <mmaps> [map]` | **认 off-mesh link** 的整图分量普查，带"不带 link"对照组 |

---

### [寻路] 2026-10-15 `[AUTOOFFMESH]` 把"补连"做进生成器（不再需要外部 offmesh 文件）（2026-10-15）

> **关联**：`dev/tools/config_prod.json`、`_agent_tmp/gen_offmesh.py`、`_hf_530/` 下的验证脚本。
> **紧接上一章**（导航网格参数审计）。

> ⚠️ 2026-10-16 合章标注：标题/本章宣称的「不再需要外部 offmesh 文件」已被同组 **[寻路] 2026-10-15 530 手工 off-mesh 表被丢掉导致「卡闪避」**部分推翻 —— 那张表并非"已被取代"，丢掉它直接造成卡闪避复发；当前做法是 `--autoOffMesh` 与那张表**一起喂**，以那一章为准。

#### 一、动机

530 的 off-mesh 补连一直是**外部文件 + 跑两遍**：`gen_offmesh.py` 扫一遍 mmaps 生成
`offmesh_530_all.txt`（34,609 行），再用 `--offMeshInput` 喂回生成器。
改了 `ch` 或任何生成参数就得**整份重算**，而且那份文件的**生成参数没有任何留档**
（见 §5）。

#### 二、做法

`MoveMapGen` 新增 **`--autoOffMesh`**（默认关）。在 `buildMoveMapTile()` 里、
`dtCreateNavMeshData` **之前**，直接对 `rcPolyMesh` 算连通分量并追加 off-mesh 连接：
**一次生成、不需要外部文件。**

规则（**只做格内、不跨格**）：
- 对每个面数 ≤ `autoOffMeshMaxComp` 的连通分量 C，遍历**所有**不在 C 里的面 o
- 每对 (C, o) 取二者之间**最近的一对顶点**；`dh ≤ autoOffMeshMaxDH` 且 `|dv| ≤ autoOffMeshMaxDV`
  就补一条**双向**连接
- 每个小分量连**所有**近的面（**不是**只连最近一条）

⚠️ **与 `gen_offmesh.py` 刻意不同**：它每个小分量只补**最近的一条**。同等阈值下本实现链接数明显更多。

##### 三个踩过的坑（都在代码注释里）

1. **`rcPolyMesh` 没有 `neis` 成员** —— 顶点和邻居同存在 `polys` 里，步长是 `nvp*2`：
   `polys[i*nvp*2 + 0..nvp-1]` 是顶点（`RC_MESH_NULL_IDX` 结尾），
   `polys[i*nvp*2 + nvp..2nvp-1]` 是邻居（本格面号 / `RC_MESH_NULL_IDX` / `0x8000|dir`）。
   写成 `polys[i*nvp]` 会读到邻居半段，`vi` 拿到 `0x8000|dir` → `verts` 越界 →
   **段错误 `0xC0000005`**（实测踩过，只在跑到第 75 格时才炸）。
2. **`offMeshConVerts` 要绝对世界坐标、轴序 `(世界Y, 高度, 世界X)`**。
   `dtCreateNavMeshData` 把 navVerts 用 `bmin + v*cs/ch` 展开成绝对坐标存盘，
   而 off-mesh 端点是**原样存**的。所以要用 `polyMesh->bmin + v*cs/ch` 换算，**不要做轴交换**。
3. **`generator.cpp` 无 BOM、纯 ASCII** —— 往里写中文**串字面量**会让 MSVC 按 GBK 解码而语法崩。
   只加 ASCII 文本（中文注释可以，但那文件本来就没有）。

#### 三、三条必须记住的结论

##### ① `|dv|` 不得超过 `walkableClimb`

实测 `maxDV=1.5` 时：**12.8% 的连接 `|dv| > walkableClimb`（1.0667 码）**。
`walkableClimb` 是"人走的"判定 —— 超过它的高差 Recast **故意**判成不连通；
用 `|dv| ≤ 1.5` 把它连回来 = **生物能"爬"上原本走不上去的台阶/矮墙**。
而 off-mesh 补连的本意是修**水平方向**被腐蚀掉的缝，不是补台阶。

改成 `autoOffMeshMaxDV = 1.0` 后：**`|dv| > climb` 的比例 = 0.0%**，链接 536,581 → 472,296（−12%）。

> 当年 `gen_offmesh.py` 的阈值扫描记录里，**`dh≤1.5 / dv≤1` 本来就是"能接通地狱火"的四组之一**；
> 当时写"取最严的 `dh≤2.0 / dv≤1.5`"是**说反了** —— 最严的是 `dv≤1` 那组。

##### ② ⚠️ 必须排除 `NAV_AREA_GROUND_STEEP`

`PathFinder::createFilter()`（`PathFinder.cpp` → `createFilter()` 的过滤位（原 :1325，行号可能已漂移））是 **`#ifdef ENABLE_PLAYERBOTS`** 分叉的：

```cpp
#ifdef ENABLE_PLAYERBOTS
    includeFlags |= (NAV_GROUND | NAV_WATER | NAV_GROUND_STEEP);   // 玩家（非 bot）分支 ← 含 STEEP
#else
    if (creature->CanWalk()) includeFlags |= NAV_GROUND;           // ← 我们的构建走这支
#endif
```

（2026-10-16 更正：原把上面代码块里本行标成"生物 walk ← 含 STEEP"，错。本行在 `#ifdef ENABLE_PLAYERBOTS` 内的**玩家（非 bot）**分支，实际位于 `PathFinder.cpp` → 玩家（非 bot）分支（原 :1345，行号可能已漂移）；**生物** walk 是 `PathFinder.cpp` → 生物 walk 分支（原 :1353，行号可能已漂移）（`includeFlags |= (NAV_GROUND | NAV_GROUND_STEEP)`，**不含** WATER）。）
`build1\CMakeCache.txt` → `BUILD_PLAYERBOTS` 行（原 :42，行号可能已漂移）：**`BUILD_PLAYERBOTS:BOOL=ON`** ⇒ `ENABLE_PLAYERBOTS` **已定义**
⇒ **生物 walk = `NAV_GROUND | NAV_GROUND_STEEP`**（`PathFinder.cpp` → 生物 walk 分支（原 :1353，行号可能已漂移）），**STEEP 可走**。
（2026-10-16 更正：原写 `build1\CMakeCache.txt`：**`BUILD_PLAYERBOTS:BOOL=OFF`** ⇒ `ENABLE_PLAYERBOTS` 未定义、⇒ **生物只拿 `NAV_GROUND`，STEEP 不可走**；实为 `build1` 的 `BUILD_PLAYERBOTS=ON`（`build1\CMakeCache.txt` → 该行（原 :42，行号可能已漂移））⇒ 宏已定义 ⇒ 生物含 STEEP；写 OFF 的是 `build_nobot\CMakeCache.txt` → 该行（原 :45，行号可能已漂移） / `build2\CMakeCache.txt` → 该行（原 :42，行号可能已漂移）。）
⚠️ **前提不成立**：本节下文"未过滤时的实测"与"过滤后"两段的前提（生物过滤器不含 STEEP）在本构建里不成立；"STEEP 不可走"只对**不含该宏**的构建成立（同一代码块 `#else` 支的"我们的构建走这支"标注同样作废）。

**未过滤时的实测**（`maxDV=1.0`）：**53.4% 的连接端点在 STEEP 面上** ——
全是**死连接**，而且会把生物放到过滤器不认的面上、下一次寻路直接失配。

**过滤后**（只允许两端都在可走面上）：链接 **472,296 → 49,235（−90%）**，
体积 **485.3 → 422.6 MB**，端点面变成 **GROUND 98.5% / WATER 1.5%**。

⚠️ **生成器是独立工具、编不到 `ENABLE_PLAYERBOTS`，所以现在是无条件排除 STEEP。**
**哪天开了 playerbots，这条要重新评估。**
（顺带更正本章上文过去反复出现的说法"STEEP 运行期永远走不了" —— 那**只对本套构建成立**。
`MoveMapSharedDefines.h` → `// unused in cmangos` 注释处（原 :49，行号可能已漂移）也已经过时。）

##### ③ `maxComp` 定 3

530 全图有 **230,151 个连通分量**（干净版）。`maxComp=3` + "所有近的" →
49,235 条链接 / 422.6 MB，与部署版（33,838 条 / 423.3 MB）基本持平。

#### 四、效果与地基验证

##### 效果对照（map 530，496 格）

| | 链接 | 总 poly | 体积 | 用时 |
|---|---|---|---|---|
| 干净版（无补连） | 0 | 2,348,423 | 415.4 MB | 112 s |
| 部署版（外部 offmesh 文件） | 33,838 | — | 423.3 MB | — |
| **内置 `--autoOffMesh`** | **49,235** | **2,384,062** | **422.6 MB** | **109 s** |

##### 地基验证：与 `gen_offmesh.py` 逐格对账

先把内置版做成"只补最近一条"（与 `gen_offmesh.py` 同口径），在**同一份干净产物**上比：

| tile | 内置版 | `gen_offmesh.py` | 差 |
|---|---|---|---|
| 5302920 | 2,731 | 2,707 | +0.9% |
| 5302919 | 2,636 | 2,615 | +0.8% |
| 5302520 | 2,364 | 2,344 | +0.9% |
| 5302821 | 2,273 | 2,239 | +1.5% |
| 5302619 | 2,227 | 2,201 | +1.2% |
| 5302721 | 2,028 | 1,991 | +1.9% |

**吻合 1~2%** ⇒ 分量分析和"最近面"搜索都对；残差来自 `rcPolyMesh`（Detour 之前）
与最终 tile 的细微区别。

> ⚠️ **对账前必须先确认输入是干净的。** 第一次比出"差 2 倍"是因为生成对照产物时
> **忘了清空 `mmaps`**，`shouldSkipTile` 全部跳过，结果把**已经带 2,706 条 off-mesh 的产物**
> 喂给了 `gen_offmesh.py` —— 它把 off-mesh 面也算成小分量，凭空多出 5,820 个。

##### 穿墙抽检（线段-三角形 vs vmap 几何）

`_hf_530/wall_check2.py`：把每条连接当线段，和该格 vmap 做线段-三角形求交（Möller–Trumbore）。

抽 5 格共 203 条：**15 条（7.4%）与三角形有交点，但全部是 `交 1`** ——
只碰到**一个**三角形，是"擦过"的特征（穿墙应该是"进+出"两个以上，即 `交 ≥ 2`）。
**抽样里没有发现一条确认的穿墙。**

> ⚠️ 同一脚本里那个"埋点"判别量**是错的，别用**：它取的是同一 XZ 上**最高**的几何层，
> 会把屋顶 / 上层楼 / 远处山体全算进来（打印出来的"最严重"那几条全是 `埋 11/11、交 0`，
> 线段根本没碰到任何三角形）。正确做法是取"线段**正上方最近**的那一层"。

#### 五、⚠️ 那份外部 offmesh 文件的生成参数**无从考据**

`offmesh_530_all.txt`（34,609 行）生成于 09-30 02:26，**命令没留档、也不在任何日志里**
（`stage3_mmaps.log` 是当晚 18:17 那次全量生成的）。

用它的输入集（`mmaps_archive_20260929`，**干净的**，off-mesh = 0）反推 `max_comp`：

| max_comp | ≤该值分量数 | 隐含命中率 |
|---|---|---|
| 2 | 28,153 | **1.23（>1，不可能）** |
| 3 | 36,516 | 0.95 |
| 4 | 43,741 | 0.79 |

但**逐格对不上**：tile 5300744 部署 24 条、`mc=3` 只给 6、`mc=4` 只给 10；
5300745 部署 87 条、`mc=3` 给 52、`mc=4` 给 57。

⇒ 那份文件**不是从 `mmaps_archive_20260929` 生成的**，或当时阈值 / `max_comp` 不同。
**结论：不要再考古，直接按"要什么效果"重定参数。**
这和第①章的"13 条覆盖里 4 条没注释"是同一类问题：**最关键的一步没记。**

（后续结论：那份表的参数已被下一章复原为 `gen_offmesh.py` 的默认值 `dh=2.0 / dv=1.5 / max_comp=50`。）

#### 六、代码与工具

| 文件 | 改动 |
|---|---|
| `contrib/mmap/src/MapBuilder.h` | 构造函数参数 `bool autoOffMesh`、成员 `m_autoOffMesh` |
| `contrib/mmap/src/MapBuilder.cpp` | `buildAutoOffMeshConnections()`（新增，约 190 行）、`walkable()` 面积过滤、默认配置 `autoOffMeshMaxDH 2.0 / MaxDV 1.0 / MaxComp 3` |
| `contrib/mmap/src/generator.cpp` | `--autoOffMesh`（用法文本用 ASCII） |
| `dev/tools/mmtile_vis.py` | 3D 叠加的 **off-mesh 图层**（`#ffc83c`，与单格视图图例同色）+ 状态栏报条数；payload 增加 `m`（面类型） |

审计/验证脚本（**不提交 git**）：

| 脚本 | 用途 |
|---|---|
| `_hf_530/validate_autooff.py` | 与 `gen_offmesh.py` 逐格对账 |
| `_hf_530/wall_check.py` / `wall_check2.py` | 穿墙抽检（线段-三角形 vs vmap） |
| `_hf_530/infer_maxcomp.py` | 反推 `max_comp` + 连接 `dh/dv` 分布 |
| `_hf_530/offmesh_census.py` | **认 off-mesh link** 的整图分量普查 |

---

### [寻路] 2026-10-15 530 手工 off-mesh 表被丢掉导致「卡闪避」——**改动生成参数时忘了 `--offMeshInput`**（2026-10-15）

> **关联**：`contrib/mmap/src/MapBuilder.cpp`（`buildAutoOffMeshConnections`）、
> `_regen/offmesh_530_all.txt`（人工表）、`_regen_full/`（丢表的那次全量）、
> `src/game/MotionGenerators/PathFinder.cpp`。线上站点：530 / 3784 铸魔营地 / 刀锋山。

#### 一、现象与根因链

站长报：`Map:530 Zone:3522(刀锋山) Area:3784(铸魔营地:恐怖)`，
`X:1383.20 Y:7392.80 Z:367.69`，「这个位置**还是**卡闪避」。

云端 `[PFDBG]` 日志（每次寻路都打，全精度可离线复现）：

```
GPS map=530 x=1383.19995117 y=7392.79931641 z=367.68551636
BuildPolyPath startPoly=9955 endPoly=9952 distS=0.00000000 distE=0.07232666
findPath dtResult=0x40000040 polyLength=1 type=8 polyPath: #9955(z=367.6855)
```

链路（**三段闭合**：日志 → 代码 → 网格数据）：

| 步 | 事实 | 依据 |
|---|---|---|
| 1 | `findPath` 只返回起点面自己（`polyLength=1`） | 上引日志 |
| 2 | `BuildPointPath` 于是只生成 1 个点（`pointCount=1`） | 日志 `[ZCORR-DEBUG] BuildPointPath pointCount=1` |
| 3 | `pointCount < 2` ⇒ `BuildShortcut(); m_type = PATHFIND_NOPATH;` | `PathFinder.cpp` → `BuildPointPath` 的 `pointCount<2` 分支（原 :1230，行号可能已漂移） |
| 4 | 生物拿到一条**假的直线 "捷径"**（`FINAL npts=2 type=8`）⇒ 走不了 ⇒ 原地卡住，闪避也回不去 | `type=8` = `PATHFIND_NOPATH`（`PathFinder.h` → `PathType` 枚举（原 :68；2026-10-16 更正：原写 `PathFinder.h:62`，实为 :68；:62 是 `enum PathType`；行号可能已漂移）） |

#### 二、真正的原因：**丢了一张 off-mesh 表**（它是**脚本生成的**，不是手工挑的）

> ⚠️ **先纠正一个说法**：`offmesh_530_all.txt` 一开始被记成"人工维护的表"。
> 它是 **`_agent_tmp/gen_offmesh.py` 脚本生成的**（见下方"参数复原"；2026-10-16 更正：原写 `dev/tools/gen_offmesh.py`，该路径不存在，实际在 `D:\Game\cmangos\_agent_tmp\gen_offmesh.py`，与本章上文 `_agent_tmp/` 的写法一致）。
> 之所以像"手工"，是因为它的生成命令没有留档。**别把它当成人工资产** ——
> 它完全可复现，参数已经找回来了。

这个点在那张表里有条目：

```
_regen/offmesh_530_all.txt   L16033（该数据文件的行号，可能已漂移）
    530 18,29 (1384.800 7392.533 367.419) (1384.533 7394.133 366.085) 0.5
    —— 第一端 (1384.8, 7392.5) 就贴着站长报的 (1383.2, 7392.8)
```

而 **2026-10-15 那次全量重生成，命令里喂的是 `_regen_full/offmesh.txt` = 0 字节**，
并且改用了新的 `--autoOffMesh`：

```
D:\Game\cmangos\_regen_full\offmesh.txt   0 字节      ← 表没了
5302918 的 off-mesh 数：新集 236 / 旧集(09-30) 376    ← 少 140 条
```

**⇒ 线上回归。** 修复 = `--autoOffMesh` 与那张表**一起喂**（两者都是往
`meshData.offMeshConnections` 追加，实测叠加无去重：327 + 376 = 703）。

#### 二·补、参数复原（2026-10-15，**逐字节复现成功**）

`_agent_tmp/gen_offmesh.py` 的参数走 `sys.argv[5..7]`，**默认值就是答案**（2026-10-16 更正：原写 `dev/tools/gen_offmesh.py`，该路径不存在）：

```python
max_dh   = float(sys.argv[5]) if len(sys.argv) > 5 else 2.0
max_dv   = float(sys.argv[6]) if len(sys.argv) > 6 else 1.5
max_comp = int(sys.argv[7])   if len(sys.argv) > 7 else 50
```

用 `gen_offmesh.py <mmaps> 530 5302918 <out> 2.0 1.5 50` 跑
`mmaps_archive_20260929`（离线无 off-mesh 的干净集），产物里**逐字节出现了**上引两条：

```
530 18,29 (1384.800 7392.533 367.419) (1384.533 7394.133 366.085) 0.5
530 18,29 (1386.667 7399.466 366.885) (1385.067 7400.533 367.152) 0.5
```

统计也吻合（生成 vs 表里）：`dh` max **1.941 vs 1.943**、
`|dv|` max **1.333 vs 1.334**。

**⇒ 那张表 = `gen_offmesh.py` 默认参数 `dh=2.0 / dv=1.5 / max_comp=50`。**

**⇒ 而 `--autoOffMesh` 默认是 `dh=2.0 / dv=1.0 / max_comp=3` —— 两处更严：**

| | `gen_offmesh.py`（旧表） | `--autoOffMesh`（新） | |
|---|---|---|---|
| `max_dh` | 2.0 | 2.0 | 同 |
| `max_dv` | **1.5** | **1.0** | 严 ✗ |
| `max_comp` | **50** | **3** | **严 16 倍** ✗ |

（早先 `infer_maxcomp.py` 从命中率反推出的"≈3"是**错的** —— 那个反推建立在
错误的假设上，脚本默认值才是 50。）

**⇒ 如果将来要让 `--autoOffMesh` 完全取代那张表，需要把 `maxDV` 提到 1.5、
`maxComp` 提到 50**，然后逐格比对两者产物。**本次没做**（站长指示参数保持原样）。

#### 三、⚠️ 为什么 `--autoOffMesh` 复现不了这张表（关键数据）

把整张表盘了一遍（34,609 条，100% map 530，覆盖 426 格，radius 统一 0.5）：

| | 表里实际用到 | autoOffMesh 的阈值 | 结论 |
|---|---|---|---|
| `dh`（水平） | 中位 1.555 / 90% 1.867 / **最大 1.943** | `<= 2.0` | **够用** |
| `\|dv\|`（高差） | 中位 0.534 / 90% 1.333 / **最大 1.334** | `<= 1.0` | **够不着** ✗ |

端点相同的（零长度，即"同一处把上下/被切开的面连起来"）**1,682 条**；
有实际位移的 32,927 条。

**站长报的那个点，`|dv|` 正好 = 1.334 = 整张表的最大值** —— 而
`autoOffMeshMaxDV = 1.0`（当初为了不超过 `walkableClimb = 1.0667` 而定的）
把它挡在门外。

**⇒ 实测三组对照：**

| 配置 | `5302918` offMesh | 目标连接 |
|---|---|---|
| 只 `--autoOffMesh`（maxComp=3） | 236 | 无 ✗ |
| 只 `--autoOffMesh`（maxComp=5） | 327 | 无 ✗ |
| `--autoOffMesh` + `offmesh_530_all.txt` | 612 | **有 (1384.5, 7393.3)** ✓ |

**所以 `maxComp`/`maxDH` 都不是解** —— 站长裁定：**autoOffMesh 参数一律保持原样**
（`dh=2.0 / dv=1.0 / maxComp=3`），这个点**单独用那张表补**。
（`autoOffMeshMaxComp` 曾试改 5，已回退；提交 `53dfed4a9`。）

#### 四、⚠️ `|dv| > walkableClimb` 那 31% 到底是什么

**表里有 10,204 条（31.0%）的 `|dv| > walkableClimb(1.0667)`。**

**它不代表"站长手工补了三成 1.3 码的台阶"** —— 那张表是脚本生成的
（`gen_offmesh.py`，`max_dv=1.5`），这 31% 只是**那个脚本当时允许的判据范围**。

但结论依然成立、而且更硬：

> **旧生成器用 `|dv| <= 1.5` 跑了很久，线上是好的。**
> 说明 `walkableClimb(1.0667)` 这个界限**比实际需要更严** —— 地形上真实有
> 1.1~1.33 码的小坎，Recast 判它"不可走"，而通行上它本该能过。

这条**暂不动**（按站长指示保持原样）。将来要重估 `walkableClimb` 或
`autoOffMeshMaxDV` 时，**这次复原出来的 `gen_offmesh.py` 参数（dh2.0/dv1.5/comp50）
就是最直接的参考值**。

#### 五、教训（写下来防止再犯）

1. **改生成参数/换生成路径时，必须确认 `--offMeshInput` 还在不在用。**
   这次是把那张表当成「已被新的 `--autoOffMesh` 取代」而丢掉的 ——
   属于**想当然**，而且丢的东西在日志里完全无声（生成器照常跑完、exit 0）。
2. **工具参数要比对，不要靠反推。** 我一开始用 `infer_maxcomp.py` 从命中率反推出
   "`max_comp ≈ 3`"，**是错的**（真实默认值 50）。直接读脚本的 `sys.argv` 默认值
   一次就定了 —— **有源码就别反推。**
3. **别把生成物叫成"手工资产"。** 我把它记成"人工维护的表"，导致对它的维护方式、
   参数范围、可否重生成全都判断错了。
4. **排查"A 是不是回归"时，别只看一个数据面。** 我第一次比对新旧集时只查了
   **面的邻居（`neis`）**，没查 **off-mesh 连接** —— 而条目恰恰存在 off-mesh 里，
   于是得出了"旧集也坏、不是回归"的错误结论。**离线产物要多查一层。**
5. **`.mmap` 是裸的 `dtNavMeshParams`（28 字节），没有 magic。** 校验它只能看"是否 28 字节"
   （我一度写成查 `MMAP` magic，误报 72 个文件全异常）。
6. **`mmtile` 里的顶点已经是世界坐标**（生成器喂 Detour 前就换算过），不要再减
   `MID = 17066.667`。我因此把一个本该命中的检查写成了"40 码内 0 个"。
7. **`gen_offmesh.py` 的 `neis` 用的是 `raw - 1`**（`nb = raw - 1`，即文件里存的是
   "面号 + 1"），而且把 `raw == 0` 当"无邻居"。写自己的解析器时要跟它对齐，
   否则和它的分量划分对不上（我在这次排查里正是因为这点反复算错分量大小）。

#### 六、2026-10-18 追加：两个生成器 bug + 「530 那片 ADT 为什么碎」+ 555 悬空面结案

##### 6.1 两个**真** bug（已报上游 → `cmangos/issues#4303`）

**① `--tile` 模式下 `maxTiles = 0`，整格被丢**

`MapBuilder::buildNavMesh()` 里 `int maxTiles = tiles.size();` —— 但 `--tile X,Y` 走到这里时
`tiles` **还没被填**（它是在后面 `buildMoveMapTile` 的循环里才填的），于是：

```
maxTiles = 0 ⇒ dtNavMesh 一个 tile 槽都没有 ⇒ 每次 addTile 返回 DT_OUT_OF_MEMORY ⇒ 整格丢弃
而地图级最后仍打印 "Movemap build is complete!"
```

修复：`if (maxTiles < 1) maxTiles = 1;` —— 实测 `--tile` 从 **0 格** 变 **1 格**。

**② `1 << DT_POLY_BITS` 溢出，负值被写进每一份 `.mmap`**

上游 `083d78c6f` 把 `DT_POLY_BITS` 从 12 改成 **31**，而 `MapBuilder` 还写
`int maxPolysPerTile = 1 << polyBits;` ⇒ `1 << 31 = -2147483648 (0x80000000)`，
这个值经 `navMeshParams.maxPolys` **原样写进 `<map>.mmap` 的第 24..27 字节**。

实测线上（改动前）：

```
map 555 : maxTiles=9    maxPolys=-2147483648 (0x80000000)
map 543 : maxTiles=72   maxPolys=-2147483648
map 530 : maxTiles=800  maxPolys=-2147483648
```

运行期 `dtNavMesh::init(&params)` 会算出 `m_polyBits=31`、`m_saltBits ≤ 1` —— 在带
`if (m_saltBits < 10) return DT_FAILURE|DT_INVALID_PARAM;` 的 Detour 版本上**直接初始化失败**，
不带的版本上则是**多边形引用只剩 ≤1 个 salt 位**，tile 重载后 ref 极易撞车。

修复：`MMAP_POLY_BITS = 16`（一个 533 码 tile 实测最大 2887 面，16 位足够）。
**注意：改这个值等于改 `.mmap` 内容，`.mmap` 与 `.mmtile` 必须一起重生成。**

##### 6.2 三个「静默失败」的坑（这才是排查卡这么久的原因）

| 坑 | 表现 | 修法 |
|---|---|---|
| `m_rcContext = new rcContext(false);` | **Recast 自己的错误日志被整个关掉** ⇒ 数组溢出/region 超限/分配失败全无声 | 改 `true` |
| `if (!solidVerts.size() && !liquidVerts.size()) return;` | 地形和 vmap 都读不到时**静默 return**，整格消失 | 加 `[TILE-EMPTY]` 打印 |
| `addTile` 失败只 `continue` | 整格不写盘，地图级仍报 complete | 加 `[TILE-FAILED]` 打印 |

批量烘焙后扫一遍即可：

```
findstr /C:"[TILE-EMPTY]" /C:"[TILE-FAILED]" build.log
```

##### 6.3 `config.json` 的两个坑（我为此白跑了 4 轮，**站长当场指出"改坡度不可能面数不变"**）

```cpp
// generator.cpp
const char* configInputPath = "config.json";        // ① 相对**当前工作目录**，不是 --workdir
// MapBuilder.cpp → getMapIdConfig()
std::string key = std::to_string(mapId);            // ② 必须按地图 ID **嵌套**
if (m_config.find(key) != m_config.end())           //    平铺的配置**根本不会被读到**
    config.merge_patch(m_config.at(key));
```

**正确写法**（放在启动时的 CWD 里）：

```json
{ "530": { "terrainSlopeAngle": 90.0, "walkableClimb": 5, "minRegionArea": 10 } }
```

**教训：改配置做对照实验时，先证明配置真的生效**（比如把某个能反映到 `.mmtile` 头里的值改一下看变不变），
否则"数值一模一样"只说明**参数没进去**，不说明"参数没用"。

##### 6.4 `--tile` 的参数顺序

`MoveMapGen --tile X,Y` 收的是 **`gy,gx`**，而内部 `loadMap(mapID, tileX, tileY)` 要 **`(x,y)`**。
所以 530 的 `5302619`（gy=26 gx=19）必须写 `--tile 19,26`；写反了会去加载另一个 tile，
走到"无几何"分支**静默退出**。

##### 6.5 「530 那片 ADT 为什么没有 navmesh」（站长：官服 ADT 完全可走）

**现象**：`530` 的 `(3024.3, 6793.5)` 是**纯 ADT 地形**（垂直射线在 377→368 打空 0 次，无任何 WMO/M2），
但整片 406×292 码、起伏 118 码的区域只生成 **854 个面**（覆盖率约 0.7%）。

**三项参数的作用**（同一格 `5302619` 单格对照）：

| 配置 | 该格面数 | 目标连通块 |
|---|---|---|
| 基线（全 60°、climb 4、minRegion 60） | 12,401 | **856** |
| 全域 90°（含 WMO）、climb 5、minRegion 10 | 15,599 | 3,402 |
| **仅地形 90°**、climb 5、minRegion 10 | 13,452 | **2,653** |

**结论**：

- `minRegionArea = 60` 经 `rcSqr()` 变成 **3600 cell ≈ 256 ㎡** —— Recast 会
  **整块删除**小于它且不接触边界的区域（`RecastRegion.cpp` 的 `mergeAndFilterRegions`）。
  崎岖地形被切成大量小块 ⇒ 一块块被删 ⇒ 这就是"几乎没有 navmesh"的直接原因。改 **10**（=100 cell）。
- **`walkableClimb` 4 → 5**（1.0667 → 1.3333 码）：实测有一处台沿高 **1.18 码**，只比旧阈值高 0.11 码，
  被判定"爬不上去"⇒ 那个平台成了 5 面孤岛（`530` 的 `X1387.0 Y7392.7`）；改 5 后同一位置 **1758 面**。
- **地形坡度单独放宽**：官服能走的缓坡我们 60° 烘出来是碎的。但 90° 对 **建筑模型**不合适
  （WMO 垂直面会被当成可行走、怪物贴墙走）⇒ 只对 **ADT 三角**放宽，模型仍守 60°。

**实现方式**（`MeshData::terrainTriCount` + `MapBuilder::buildCommonTile()`）：
地形先加载（`loadMap`）、模型后加载（`loadVMap`）⇒ `solidTris` 前段是地形。
`rcClearUnwalkableTriangles(60°)` 之后，只对前 `terrainTriCount` 个三角按 `terrainSlopeAngle`（默认 90）
重新放行；`rcModAlmostUnwalkableTriangles` 跑完后，再把地形段里的 `STEEP` 还原成 `GROUND`。
新配置项：`terrainSlopeAngle`（默认 90）。

**遗留**：全量重烘后 `5303252` / `5304255` 两格报
`No polygons to build on tile!`（线上有 102.7 / 123.8 KB），地形放宽后 region 过滤结果变了，**待查**。

##### 6.6 555 的「悬空面」结案：不是几何问题，是 offmesh 补连的产物

线上 `5553232` 的 `#1935` / `#1936` 是**同一 footprint、只差 11.3777 码**（= **64 × ch**，ch=0.1777778）
的两个面，上面那个（28.51）垂直射线打空 ⇒ 看着像"飘着的面"。

**结论**：用**不补 offmesh** 的方式重烘后，那个位置 **3 码内 0 个面**（地面仍在，5.5 码外）。
⇒ 它是**旧烘焙补连（`--autoOffMesh` / `offmesh_*.txt`）的产物**，不是网格或几何的 bug。
另：`5553231` 的 2 个面在旧/新里**高度完全相同**，也印证那些面是 Recast 的确定性输出。

##### 6.7 `spawn_link.py` 补缝改量「硬边界顶点」

原来把岛的顶点连到主网格的**面中心**（`centers`）⇒ `dh` 天然多出半个面的距离 ⇒ 1.5/2 码这种阈值
几乎把所有岛都判成"太远"。改为量到主网格的**硬边界顶点**（`neis == 0` 的那条边的端点），
`dh` 才是真正的缝宽。

改完后仍然 **0 条** —— 因为那几个岛不是"缝"：最近的主网格面在 **4.26 码**外、**高差 1.18 码**，
而 `/conn` 报的 0.377 码缺口其实是个 **≈80° 的垂直台沿**。⇒ **这类孤岛不该用 off-mesh 连，该调参数。**

##### 6.8 本轮改动清单（提交）

| 提交 | 内容 |
|---|---|
| `eef5f4c11` | `1 << DT_POLY_BITS` 溢出修复（`MMAP_POLY_BITS = 16`） |
| `afe144a82` | `maxTiles = 0` 修复 + `[TILE-FAILED]` |
| `72434f9c6` | `[TILE-FAILED]` 标记（单独提交，便于回溯） |
| `39f9d0a0f` / `f10ccd7fd` | `.contour` / `.pmesh` / 合并图转储（`MMAP_DEBUG_DUMP`） |
| `5be1c50` / `aa5fc2d` | `dev/tools/mmap_dump_probe.py`（按世界坐标定点查任意转储） |
| `d58598d07` | 地形单独放宽坡度 + `minRegionArea` 10 + `rcContext(true)` + `[TILE-EMPTY]` |
| — | `walkableClimb` 4 → 5；`spawn_link` 硬边界顶点 |

**上游 issue**：<https://github.com/cmangos/issues/issues/4303>

---

##### 6.9 2026-10-22 追「召唤点变孤岛」揪出的四个问题（参数定型 r=1 / climb=6 / mr=60）

> **关联**：`contrib/mmap/src/MapBuilder.cpp` → `getDefaultConfig()`、`buildCommonTile()`；
> `contrib/mmap/src/TerrainBuilder.cpp` → `loadVMap()`。
> 现场：553 生态船（法术 `34673 Teleport Self` 的目标点、生物 `17980 Laj`）、
> 530（X1387.0 Y7392.7）、547（副本地形窄条）。

**① `walkableHeight` / `walkableClimb` 的换算用 `roundf` 会少算一格（真 bug）**

```cpp
cfg.walkableClimb = (int)roundf(BASE_UNIT_DIM * tileCfg.walkableClimb / CELL_HEIGHT);
```

`0.2666666 × 5 / 0.1777778 = 7.4999999…`（浮点）⇒ `roundf` 得 **7 格 = 1.2444 码**，
而设计值是 1.3333 码。改用 `ceilf` 后得 **8 格 = 1.4222 码**。
**教训：凡是"物理量 ÷ ch"的换算，一律用 `ceilf`，不要 `roundf`** —— 抬升方向的误差应该偏向放宽。

**② `minRegionArea = 0` 会**保留碎块**，反而制造孤岛（与直觉相反）**

`mergeAndFilterRegions()` 是两步：① 小于 `mergeRegionArea` 的并进邻居 ② 小于 `minRegionArea` 的删掉。
设 0 之后第 ② 步一刀不砍，本该清掉的碎块全留下、各自成分量。
实测 553 的 `34673` 点：`mr=0` → 可达 7 面（碎块上）；`mr=60` → 可达 511~835 面。**定 60。**

**③ `walkableRadius` 的三档取舍 —— 定 1**

| 值 | 物理 | 547 面数 | 结果 |
|---|---|---|---|
| 0 | — | 6558 | **贴墙爬**（怪贴墙根往上走）✗ |
| **1** | 0.267 码 | **5438** | 与旧线上（5396）持平，窄条保住 ✓ |
| 2 | 0.533 码 | 4673 | 地形窄通道被整条侵蚀掉（5473232 −29%）✗ |

**④ `walkableClimb` 5 → 6（1.6000 码 / 9 格）**

553 的 `34673`（`Teleport Self` 目标，落在一块高出地面 ~2.8 码的全息台面上）：
`climb=5`（8 格 1.42 码）时是 **1 面孤岛**，`climb=6`（9 格 1.60 码）时与 `17980` 同属 **825 面**分量。
说明真实台阶在 1.42~1.60 码之间，是"大台阶"而非爬墙。上游默认 4（1.07 码）同样连不上。

**⑤ 导航面整体比几何高 ~0.2 码（Recast 固有，不是本轮引入）**

`rcSpan` 高度按体素格保存、取**格顶**（`bmin[1] + smax*ch`），加上 detail mesh 采样取整。
实测 553 的 `5533231`：新数据平均 **+0.212 码**、旧线上 **+0.306 码**。
**2027-01-01 更新（替代下文的默认值与选参依据）**。当前 `MapBuilder.cpp → getDefaultConfig()` 默认下移 2 格，每格 0.1777778 码。四图候选仅将 `navZShiftCells` 改为 1，未修改生成器默认值和正式数据。按地图 ID 配置 548、550、552、553，使用与本地原版相同的半径 1、攀爬 6、净高 6。不要套用另一个 Extractors 配置中 553 的 9/10 覆盖值。

- 重新生成 27 个分块后，普通多边形、精细三角索引和顶点 XY 保持一致。5483133 的 11 个普通顶点从 11508.833 回到 -141.835 码，符合 `MapBuilder.cpp → buildMoveMapTile()` 对无符号量化高度减两格时下溢的特征。生成器仍需单独解决边界，不能假定一格对任意分块都安全。
- 以精细三角形水平面积加权抽取重心，每图 1500 次，对照本地静态 VMAP，排除无命中及上下 3 码内交点高度跨度达到 0.05 码的样本。一格版保留 4396 次，中位偏差 -0.031 码，平均绝对误差 0.153 码，偏高超过 0.3 码占 9.99%。两格版分别为 4389 次、-0.209 码、0.249 码、4.44%。一格降低平均误差但增加偏高比例，需配合实际脚底校正。548 仅 161 次有效，不能外推到水域、多层或全世界。
- `MoveSplineInit.cpp → Launch()` 在地面路径定稿后复用 `BotGroundMovement.h → GroundBotFootZ()` 校正干地脚底，保留起点并检查相邻段净空。`MovementActions.cpp → CalculateJumpParameters()` 区分脚底与碰撞探测高度，下降时独立判定地形交叉与模型支撑。原始网格高度不再直接决定机器人脚底。

- Detour 实载两套分块后，四图的有向连接集合完全一致。每图固定随机抽 200 对地面多边形中心，131 对两版均可达，669 对均不可达，无新增断路。该抽法包含不同孤岛，不代表游戏任务路线成功率。
- 提取实际脚底函数，用单支撑面回放上述 4396 个静态高差，4026 个触发修正，平均绝对误差降至 0.045 码。模拟碰撞拒绝、水中及下落时保留原路径。模拟跳跃覆盖正负高度、原地跳、模型桥、深水、无地面和撞墙。Windows x64 Release、WSL Ubuntu-20.04 mangosd 编译通过。离线模拟没有覆盖实际动态物体、游戏客户端表现及运行开销，未作副本实战。

**2027-01-01 后续修正与本地实测（替代上文“生成器仍需单独解决边界”和仅离线验证的状态）**

- `MapBuilder.cpp → buildMoveMapTile()` 平移 Recast 垂直原点和 Detour 上下界，精细网格世界高度同步平移。原始 uint16 坐标不做减法。Windows x64 Release 和 Ubuntu-20.04 的 MoveMapGen 构建通过。5483133 按 0、1、2 格独立生成，原异常 11 点分别为 -141.657、-141.835、-142.013 码，相对零格期望位移最大误差低于 0.000005 码。正式数据与默认两格配置未变。
- 使用新的一格分块 5303422、5303428、5303723、0003835，在本地服实际地图更新中驱动临时机器人。湿地桥、模型地板、外域平台、短台阶双向、螺旋楼梯局部行走成功。桥面、平台、地板、上层和下台阶的方向跳均落在支撑面，下台阶跳比方向点远 3.835 码。塔底一处停点高出支撑 0.500 码。
- **跨层未通过**。赞加塔楼从 (-1091.07,5200.93,18.429) 到 (-1092.60,5196.40,31.935)，`PathFinder.cpp → calculate()` 给出 NORMAL，但校正前终点 Z=18.188，样条终点 18.236。反向仍在上层。二至三层请求的目标高 44.393，实际停在 31.934。原始导航多边形间存在连通链。须继续核查平滑及地面约束改道时的终点楼层，不能通过修改 XY 到位条件处理。
- 临时门 184517 关闭时绕行、拒绝直跳，开启时直行与跳跃均通过，行进中关门会在门前截停。每条实测路径热缓存重复 64 次校正，桥面中位 0.9 微秒，螺旋段 45.4 微秒（P95 76.1），关门绕行 11.4 微秒（同场景 12 次寻路中位 1395.9 微秒）。没有测全服并发、真实客户端或副本实战。数据为独立测试目录，仅试验进程使用。首轮探针退出异常，改由地图回调传入两张现行地图后，后两轮服务正常退出。

**2027-01-01 跨层与脚底复测（替代上轮一格网格的跨层失败、浅水终点和跳距结论）**

- 原始楼梯路径正确，碰撞约束受阻后直接绕向最终 XY，沿面查询把终点换成当前层。GroundPathQuery.h → Trace() 以网格可攀升高度核对末端支撑，PathFinder.cpp → ConstrainGroundPath() 对跨层绕行先接回受阻段后的原路径并继续验证。到位判据未改。
- 同一组下移一格网格，本地服务器机器人 22 项。上楼、下楼、二至三层的终点高度误差从 −13.699、+13.504、−12.459 码均降到 0.000。三条路径热缓存寻路中位数分别 1.156、1.189、2.798 ms（各 12 次），脚底校正中位数 134、156、224 μs（各 64 次）。旧路径提前结束，耗时不能直接当作同路程基准。
- MoveSplineInit.cpp → Launch() 处理浅水步行底部余量，塔底终点离地从 0.500 降至 0.000 码。上楼、二至三层途中仍采到 1.122、0.879 码间隙。原路径已有超出 BotGroundMovement.h → GroundBotFootZ() 半码修正范围的点，楼梯转角相邻支撑面有明显断差，未放宽全局落差限制。
- MovementActions.cpp → JumpToPoint() 按下降时间限制水平速度，越过目标时最多减速重算一次。下台阶水平误差 3.835 → 0.095 码，平台 1.389 → 0.000，上层 1.086 → 0.012。桥上仍差 0.313，12 码目标仍差 5.961，保留速度和碰撞限制。关门拒跳、步行绕行，途中关门截停，开门通行。仅本地服务端测试，未做客户端观察或负载测试。

**2027-01-01 楼梯转角连续性复测（替代上一节仅按服务器位置描述的途中间隙）**

- 一格网格参数不变。MoveSplineInit.cpp → FitGroundCorner() 在两端贴地的短段上沿原 XY 加密取支撑面，复用身体扫掠，校正失败保留原段。BotGroundMovement.h → GroundBotMaySettle() 仅在导航样条贴地入口允许涉水起步，解决浅水离开时仍有水中标记、整条干地楼梯跳过校正的问题。游泳、下落和跳跃仍排除。
- 本地 22 项服务端复测。三条跨层路线均到达目标楼层，最终样条各段身体扫掠均通过。沿线间隔不超过 0.04 码。上楼原离地 1.072、1.467 的两个点恢复至 0.000，全程最大离地 0.072 码，急升处最低相对支撑面 −0.259 码。下楼最大离地 0.231 码。
- 二至三层平台原高出 0.835 码的拐点已贴地。边缘实际支撑高度从约 45.93 降至 44.39，紧贴边缘下降会碰撞，现有过渡仍有约 0.324 码水平距离离地超过半码，峰值 1.503 码。服务器位置峰值 1.025 码，前轮为 0.879，稀疏位置不能代表整条样条。另有 11 个早段采样点在当前探测窗口内无有效支撑读数。两轮后仍未完全消除，后续可验证同层绕行，或将真实断差交给公共下落流程。

**2027-01-01 三楼缓坡绕行与下落复测（替代上一节断差和 11 个缺失读数的待处理结论）**

- 保留下移一格。BotGroundMovement.h → GroundBotFootZ() 在原探测失败时只为有相邻点的步行路径复查。原 11 个位置的碰撞面高出路径 0.512～0.639 码，超过原向上 0.5 码窗口。复查后仍检查相邻段碰撞。
- MoveSplineInit.cpp → BypassGroundDrop() 从断差前与落地面高度相近的路径点开始，按行进方向在两侧有限试路，复用 PathFinder、支撑探测、身体扫掠及危险区检查。二至三层水平长度 39.68 → 51.53 码，样条时长 6.418 → 7.929 秒。沿样条间隔最多 0.04 码，1146 点中缺失 11 → 1416 点中缺失 0，最大离地 1.503 → 0.291 码，最小差值 −0.216 码，受阻段 0。终点 XY 和 Z 误差均 0.000。
- MoveSplineInit.cpp → FitGroundCorner() 无法绕行时只发经过碰撞验证的前段。MotionMaster.cpp → UpdateMotion() 对导航前段终点重新核对支撑，在大于半码且小于角色碰撞高的断差复用 MoveFall()。单独注入断边短路径，观察到下落状态，从 45.933 降至 44.393，脚底间隙 0.000。该测试无持续移动指令，停在落点，离原方向点 4.777 码，后续需由上层移动意图重新寻路。未验证自动续走。
- 本地服务器共 23 项，含原有 22 项与上述下落场景。无真人客户端观察或负载测试。

**2027-01-01 断边落地续走（替代上一节直接样条落地后停在 4.777 码处的结论）**

- PointMovementGenerator.cpp → Reset() 已能在下落动作结束后重新规划。直接下发样条时没有对应的定点生成器，断边截短会丢掉原终点。MoveSplineInit.cpp → FitGroundCorner() 仅在绕行失败且原导航路径完整时保留截短前的终点。MotionMaster.cpp → UpdateMotion() 将直接移动的前段编号与本次原生下落关联。GroundDropResume.h → Execute() 在正常落地且未被其他移动替换时按原跑走模式调用 MovePoint() 重新寻路。死亡、传送、跨地图或实例、动作锁和施法等情况下不恢复旧目标。
- 同一组下移一格网格，本地服务器 26 项。断边直接样条在 802 ms 采到落地，902 ms 采到指向原目标的新路径，剩余水平距离 4.777 → 0.000 码。MovePointTo 入口也经过真实下落和重新寻路。两者终点高差和脚底间隙均为 0.000 码。测试只在起步下发一次原目标。中途改令到达新点，明确标为不完整的路径落地后没有擅自续走。三楼正常绕行仍到达目标。未做真人客户端观察或副本实战。

**2027-01-01 普通 NPC 跨分块巡逻（补充当日全量上线记录，仅本地）**

- 原日志的三段坐标分别匹配地图 530 的 20450（刷点 72438，模板首点）、地图 1 的 2952（刷点 24905，路点 2 → 3）和地图 0 的 14439（刷点 79768，模板路点 1 → 2）。均跨 533⅓ 码分块边界。旧日志没有记录查询对象或分块状态，以下为同坐标本地复现。
- WaypointMovementGenerator.cpp → BuildIntPath() 经 PathFinder.cpp → calculate() 请求补载。在目标分块只缓存 .map 的条件下，GridMap.cpp → TerrainInfo::Load() 看到地形指针即返回，尚未加载目标 M-Map。三条路径均为空，手动补齐后均可通行。现按 GetGrid() 既有规则检查 IsFullyLoaded()，只在完整加载请求时升级缓存。另修正补载成功仍误走同格直连的分支。保留真正缺块时拒绝跨格直连的行为，并在首次告警区分查询对象和两端分块。
- 在同一格下移参数和原分块文件上复测，三条首次查询均为 PATHFIND_NORMAL，未使用直连，测试服日志无 PATH-NOMMAP。无需重新生成网格。

**2027-01-01 一格全量生成与普通 NPC 补测（替代此前仅有候选分块的结论）**

- 本轮按地图 ID 明确设置 navZShiftCells=1，保留生成器默认值。对照云端旧版，72 个地图头、2743 个地图分块及 18 个交通工具模型文件全数匹配文件名和分块索引。车辆模型走独立生成流程，原文件原样保留。572 保持原版无额外跨区连接。抽样线上旧文件比一格候选高约 0.178 码，本机原版比候选低约 0.178 码。
- 19 个分块仍有精细顶点异常，来源为 RecastMeshDetail.cpp → buildPolyDetail() 把 RC_UNSET_HEIGHT 当高度。轮廓边缺失时保留原线性插值，内部缺失时不加入样本。重建这 19 块，主网格顶点逐字节相同，精细顶点通过有限性及分块上下界检查。部分副本单格独立构建无法获得正确地图原点，需按整张地图生成并核对 Detour 头索引。
- 最终发布版本地 26 项机器人验证，三条跨层路径均到目标，二至三层 1416 个样本无缺失，最大离地 0.291 码，原生下落后两个入口均重新到达原点位。
- 同一野外水岸新旧程序各 10 项普通 NPC 定点移动测试。285 鱼人与 40 矿工均能进深水和上岸，候选上岸时退出游泳，离地由 0.768 降至 0.590 码。水深 0.244 码时仍在水面步行。118 纯陆生狼新旧均先给不完整路径，重寻路后进入深水。21508 纯水栖鱼候选在 8.584 秒观察结束时止于浅水，旧版到达干地。此为显式 MovePoint 的行为，不能外推至战斗追击。未改普通 NPC 通行规则。
- 2027-01-01 北京时间 11:32:57 在零真人、零世界连接窗口上线。旧程序和网格均有备份。线上程序 MD5 与发布版一致，正式目录 2833 文件 MD5 复核通过，3724、8086 监听和握手正常。启动日志地图 530、1、0 各有一次 PATH-NOMMAP，相关分块在清单中。PathFinder.cpp → calculate() 在导航对象、查询对象或端点分块不可用时可能拒绝跨格直连并返回空路径，每张地图只报一次，具体原因及持续频率未确认。

**历史记录**

新增配置项 `navZShiftCells`（单位 = `ch`，默认 0）：`1.0` 下移一格后中位从 **+0.205 → +0.077 码**。
⚠️ `polyMesh->verts` 与 `polyMeshDetail->verts` **必须同时移**，否则查询高度与贴地高度打架。

**⑥ 两个现场点的定性（不用修）**

| 对象 | 是什么 |
|---|---|
| `19555 TK Atrium Channel Target` | **不可选中的法术锚点**（`UnitFlags = 0x02000000`、无 AIName、从不移动），中庭全息光束的落点。新网格里 1 面孤岛**不影响玩法** |
| `34673` | 法术 **`Teleport Self`** —— 就是把玩家传送到全息台面上的那个法术，所以"平台必须可达" |

**⑦ 全量重烘结果（2026-10-22，参数 r=1 / climb=6 / mr=60 / slope=60 / terrainSlope=90）**

```
2743 格 + 18 个 go 格 = 2761 格 / 72 图 / TILE-FAILED 0 / No polygons 60 / 13.3 分钟
```

| 校验点 | 旧线上 | 新全量 | 结论 |
|---|---|---|---|
| 553 `17980` | 511 面 | 694 面 | ✓ |
| 553 `34673` 召唤点 | 511 面 | 694 面 | ✓ 与 17980 同一分量 |
| 553 `5530140` | 939 面 | 1254 面 | ✓ |
| 553 `5530141` | 948 面 | 1 面 | 可接受（法术锚点，见 ⑥） |
| 530 台沿（X1387.0 Y7392.7）| 5 面 | 2362 面 | ✓ |

**⑧ 提交**

| 提交 | 内容 |
|---|---|
| `e793b3c31` | `minRegionArea` 改回 60 |
| `4ca660c83` | 换算改 `ceilf` + 默认 `walkableRadius 1` / `walkableClimb 6` + `navZShiftCells` + `[CFG]`/`[HF-STAGE]`/`[VMAP-INST]` 调试输出 |

**⑨ 工具侧的固定流程（2026-10-22 站长口径）**

- 烘焙结果**一律替换** `D:\Game\cmangos\viewer_mmaps`（固定路径，**不要来回改 `--mmap-dir` 指向**）
- `dev/tools/bake_all.ps1`：全量烘焙 → 补 `go*.mmtile` → 镜像进 `viewer_mmaps` → 重启 viewer
- `dev/tools/deploy_mmap.ps1`：viewer → 本地 → WSL（符号链接跟随）→ 云端（`-Cloud` 显式指定）

