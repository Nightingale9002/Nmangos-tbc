# [内存] mangosd 内存增长与泄漏总账 — 2026-08-17 ~ 2026-10-16（本章合并自 5 章：[内存] mangosd 内存持续增长（active 怪网格永不卸载）— 2026-08-20 已修、[内存] 2026-10-02 定案：日增 ~600MB ＝ **active 怪的「出生网格锁」把网格永久钉住**（8-20 只修了一半）— 本地已修，待云端、[PlayerBots/内存] 20 bot 配置：内存分解、对应代码改动、WSL 编译台与诊断开关 —— 2026-10-15、[内存/上游bug] `urand()` 每次调用泄漏约 5.4KB：Boost 1.66 的 `thread_specific_ptr::get()` 恒返回 null —— 2026-10-16、[内存/懒加载] 0 玩家时"补刷/生成"仍会整格载入 terrain+vmap —— 启动 +470MB（已修，本地实测 −487MB）—— 2026-10-16）

> **合章说明（2026-10-16）**：本章由 4 个旧章合并；旧结论一律保留，被后续推翻/取代的已就地标注。
> **两类泄漏必须分列，不能互相否定**：①**网格常驻型**（active 怪的「出生网格锁」，7609 定案）＝"不是每 tick 泄漏，而是当天加载的东西不再释放"；②**启动期线程 RNG 每次重建型**（`urand()` 每次调用漏约 5.4KB，10225 定案）＝每次随机调用都漏。两者类型不同，见对应小节。

### 2026-12-01：后台行情、通用检查与刷怪索引开销优化（非 OOM 根因定案）

- **范围**：站长明确取消机器人后台读取拍卖行情。`RandomPlayerbotMgr.cpp → UpdateAIInternal()`不再周期复制拍卖行，删除`MirrorAh()`、副本容器和访问接口；`ItemUsageValue.cpp`删除依赖副本的中位价/最低价判断及无调用者的`DesiredPricePerItem()`，清理旧配置项和调试输出。物品用途保留原有模板、商人、材料和人工配置规则；服务器拍卖行、做市引擎及拍卖师处动作不受此改动影响。
- **热点证据**：20秒云端采样289个CPU样本，28个经过旧镜像路径（9.69%），该窗口总CPU约占单核30.47%。仅代表此窗口，不能当作战斗高峰或删除后整服CPU收益。
- **副本量级**：本地只读从库14217条拍卖、复制延迟0秒，重放删除前完整函数及核心`AuctionEntry`结构；镜像存活请求字节1996752（约1.90MiB），首次8447次分配、累计请求3626588字节。卖家名称采用合成8字符名，属于离线测量，不能等同云端堆/RSS快照。
- **OOM边界**：11月30日三次OOM发生于不同战斗；仅第三次在马拉卡斯，不能定为该Boss专属策略问题。旧perf确认第二次触发线程为世界主线程，但最后申请内存的线程不等于异常增长来源。常规镜像大小不足解释约2GiB突增，取消此功能不能宣称已修复OOM。
- **验收**：离线量化完成；本地WSL Ubuntu-20.04完整`mangosd`编译通过，新产物中已无删除函数的符号，10个修改源文件与构建记录哈希一致。无战斗实测；本轮未部署、未重启云端，生效须新二进制上线。
- **事件检查分配**：`ReactionEngine.cpp → ProcessEventTriggers()`原每轮为`checked/observed`的每个树结点独立分配；改为共用当轮8KiB栈上PMR单调资源，容量不足由标准库扩展，函数结束释放。最多两个引擎来源改用栈数组；仍用有序map/set，检查、节流、Reset顺序及待答包保留规则不变，无跨轮缓存。既有CPU样本中32/289经过本函数，13个含临时map插入，属于同一路径的包含统计。
- **事件检查验收与边界**：真实旧/新函数及原生`Event/WorldPacket`，控制触发器/世界接口；固定CPU、五轮交换前后次序，16/64/256/1024个独立触发器在双引擎注册，覆盖空事件及带参数事件，中位局部耗时下降6.4%～20.1%。64个全空触发器分配130→1次；1024个时2050→6次，但当轮堆请求容量270360→344064字节，另用8KiB栈，不能称为常驻内存节省。ASan/UBSan夹具2289项检查与完整WSL编译通过，尚无云端整服收益或OOM修复证据；原始测量与构建记录见工作区`_agent_tmp/event_scratch_20261201/`。
- **空敌集打断规划**：`TargetValue.cpp → interrupts::Plan()`在完成敌情观察、过期治疗怪记录清理和队员记忆同步后，敌人集合为空即返回；省掉原先仍会执行的全队技能/冷却查询和空任务分配，不添加缓存、不改变存在敌人时的分配。修改前后各232项真实函数ASan/UBSan检查通过；固定CPU、五轮交替计时的空敌集夹具中，单人/四人`Select()`中位耗时下降60.5%/71.4%，技能查询4/24→0次，过期记录清理同步一致。完整WSL编译通过；此为空场局部收益，不能外推为战斗或整服收益，未发布云端。证据在工作区`_agent_tmp/interrupt_empty_20261201/`。

- **刷怪索引常驻与空格增长**：`ObjectMgr.h → CellObjectGuids`的全局生物/物件编号集合改为有序连续集合；读取仍在原互斥锁内复制快照，保留去重和升序。`ObjectMgr.h / MapPersistentStateMgr.h → GetCellObjectGuids()`改为查找缺失格，不再由只读查询永久创建空记录。实例动态集合保持`std::set`，避免加载回调增删池怪时破坏迭代器；`ObjectGridLoader.cpp → LoadHelper()`支持两种集合，不改刷怪和寻路规则。
- **刷怪索引离线验收**：本地只读副本145242行（排除事件/池记录，未重演全部启动验证）、展开150480个编号、79975个非空格；前后编号/顺序校验相同。原生容器及实际方法夹具中，索引请求字节19934520→10744452，减少8.76MiB；分配器可用块字节减少7.14MiB，均非云端RSS。完整遍历逐格复制的累计临时请求6019200→601920（-90%，不是同时存活的峰值），分配150480→94386次。20000次缺失格查询原版新增常驻3366096字节，新版0。ASan/UBSan 76014项检查通过，两个恢复旧查询写法的负对照均捕获增长；完整WSL整服编译通过，生产源文件哈希与构建副本一致；无游戏实测或云端收益测量。证据在工作区`_agent_tmp/memory_compact_20261201/`。
- **其余内存量级核实**：历史本地堆快照中13299件完整拍卖物品共6.50MiB，不是GiB级常驻项。六类本地化表及广播翻译在本地副本按原始字节查重，内容冗余11.51MiB，仅为原始内容量，未扣共享存储的引用/字典开销，尚无新实现或净收益结论；保留全部语言。空格索引增长及上述优化不能作为11月30日OOM已经归因或修复的证据。

### ⚠️ 已被取代的旧结论（先看这里）
- **《[内存] mangosd 内存持续增长（active 怪网格永不卸载）》标注的「2026-08-20 已修」** ⇒ **降级为"部分修复"**：2026-10-02 定案指出「**8-20 只修了一半**」（原文：「这条锁我们 8-20 只拆了一半」——只拆掉了 `ForceLoadGrid` 里的显式锁，`AddToActive/RemoveFromActive` 的引用锁仍在把网格钉住）。以 2026-10-02 那章为准。
- **2026-09-17 那轮"对象侧没有泄漏，涨的是分配器/THP（②③④）"的结论** ⇒ 已被 2026-10-02 定案判定为**不完整**（`creatures` 计数摆在那里，对象确实还在内存里，不是单纯的 arena 不归还）。以 2026-10-02 那章为准。
- **《20 bot 配置》里"AhBot 吃 510MB"的 A/B 归因** ⇒ 已被同章（`urand()` 那章）就地自纠：实为 `AhBot.Enabled = 0` 导致 `AvailableItemsBag::Init()` 被整段跳过（连带跳过 ~10 万次 `urand()`）；真正的账在 `urand()` 每次调用。
- **跨章（重要）**：本组 250/7609 的修法（去掉 `setUnloadExplicitLock`、`ActiveObjectsNearGrid` 只查玩家+transport）**正是 T07 的 5238 定案的"换格崩溃"根因** —— 上游靠"网格里有活物就不许卸载"的不变量兜着，本服把这个不变量拆了。两章必须一起读，详见 T07。

---

### [内存] mangosd 内存持续增长（active 怪网格永不卸载）— 2026-08-20 已修

> ⚠️ 2026-10-16 合章标注：本章标题里的「2026-08-20 已修」须**降级为"部分修复"** —— 2026-10-02 定案指出「这条锁我们 8-20 只拆了一半」（只拆了 `ForceLoadGrid` 的显式锁，`AddToActive/RemoveFromActive` 的引用锁仍在），以本文件《[内存] 2026-10-02 定案》为准。
>
> 🔗 另见 T07：本章的"省内存"修法（去 `setUnloadExplicitLock`、`ActiveObjectsNearGrid` 只查玩家+transport）正是 5238 定案的"换格崩溃"根因。

#### 现象
- 云端 mem_monitor.log：每次重启后 mangosd 以 **25-80MB/小时** 持续增长，峰值 1485-1539MB 后 OOM 崩溃（load 飙到 27+）。
- 8-16 20:25→20:45 玩家外域移动：20 分钟 +680MB。
- 无玩家时段也涨（8-17 14-18h：1402→1465MB）——非玩家活动引起。

#### 根因链（通过 [GRIDDBG] 日志证实）
1. **`Autoload.Active = 1`**（配置）→ 启动时 `ObjectMgr::LoadActiveEntities` 对 227 个
   `CREATURE_EXTRA_FLAG_ACTIVE` 怪物的坐标调 `ForceLoadGrid` → **启动即加载 74 个网格/9479 只怪**。
2. `ForceLoadGrid`（Map.cpp）调用 `setUnloadExplicitLock(true)` **永久锁定**网格（上游 cmangos 原版问题，
   无任何地方调用 false 清除）。
3. active 怪的事件 AI **无玩家也在运行**（这正是 active 的意义）→ 跨网格移动/召唤 →
   `EnsureGridLoadedAtEnter` 加载新网格 → 网格含 active 怪 → `ActiveObjectsInGrid()>0` +
   `ActiveObjectsNearGrid()`（检查 `m_activeNonPlayers`）→ **网格永不转 IDLE/永不卸载**。
4. 循环：网格只增不减 → 内存无限增长。

实测（本地 GRIDDBG）：启动后无玩家，网格 74→86（+12），怪物 9479→10957（+1478），全部 playersInMap=0。

#### 修复（2026-08-20，本地验证有效）
1. **`ForceLoadGrid` 去掉 `setUnloadExplicitLock(true)`**（Map.cpp）——该锁由
   `AddToActive`/`RemoveFromActive` 的 `inc/decUnloadActiveLock()` 引用锁覆盖，冗余且泄漏。
2. **`Map::ActiveObjectsNearGrid` 只检查玩家 + transports**（Map.cpp）——移除 `m_activeNonPlayers`
   检查（active 怪不再阻止网格卸载）。
3. **`GridStates.cpp` ActiveState::Update**：转 IDLE 只依据 `!ActiveObjectsNearGrid`（即玩家/transport），
   去掉 `ActiveObjectsInGrid()==0` 条件。
4. **Transport 保护**：`ActiveObjectsNearGrid` 对 `m_transports`（船/飞艇/电梯）所在网格返回 true——
   运输工具是地图级对象，网格卸载会删除其所在网格，故必须保留（防载具消失）。
5. **`Autoload.Active = 0`**（云端+本地配置）：启动不再预加载 active 网格。

#### 验证结果（本地）
| 配置 | 启动内存 | 启动网格 | 10分钟增长 |
|---|---|---|---|
| Autoload.Active=1（修复前） | ~1180MB | 74 | 25-80MB/小时 |
| Autoload.Active=0（修复后） | ~600MB | 1-3 | ~9MB/10分钟 |

- 启动内存 **省 ~600MB（50%）**；网格加载从 74 → 1-3（仅 transport 网格）。
- 行为变化：**完全懒加载**——无玩家时网格（含 active 怪）卸载，事件怪只在玩家附近活动
  （玩家离开区域 → 网格卸载 → 事件怪消失，回到懒加载语义）。用户确认接受此权衡。

#### 遗留/注意
- `[GRIDDBG]` 日志（Map.cpp LoadN/Unload、ObjectGridLoader LoadN）**保留**，便于云端检查网格加载/卸载。（2026-10-16 更正：该调试日志已不在源码中——grep 全仓无 `[GRIDDBG]` 匹配；文档此前记为"保留"，实际已清理）
- 云端需等凌晨脚本编译部署新二进制 + `Autoload.Active=0` 配置（已改 `/opt/mangos/bin/mangosd.conf`，
  备份 `mangosd.conf.bak_autoload_20260820_022208`）。
- 若未来需要 active 怪无玩家推进事件（如跨服事件），需重新评估此改动。

#### 三层对照（2026-09-17 整理；分清"哪一层被验证过"）

> 起因：复查"内存基线从 ~1200MB 降到 ~670MB"的归因时发现手册记错 —— 那下降是**配置**的功劳，不是 mallopt。

| 层 | 问题 | 措施（提交） | 实测收益 | 验证状态 |
|---|---|---|---|---|
| ① 真泄漏 | active 怪 + `ForceLoadGrid` 永久锁 → 网格只增不减 | `8499927c2`（8-20）+ **配置** `Autoload.Active=0` / `mmap.preload=0` / `Instance.UnloadDelay=600000` | 启动内存 **~1180 → ~600MB**、启动网格 **74 → 1-3** | ✅ 已量化 |
| ② 分配器归还策略 | glibc 的 `M_MMAP/M_TRIM_THRESHOLD` 会**动态上调**（128KB → MB 级），涨上去后大块 free 不再归还 OS | `7fb83c8ae`（8-29）：两者钉死 128KB + 启动 `malloc_trim(0)` | **未单独量化**（同两天还在改配置，混在一起） | ⚠️ 原理成立、效果未证 |
| ③ arena 数量 | glibc 默认最多 `8×nproc` 个 arena（本机 nproc=2 → 16），实测长出 **6 个 ~64MB**（≈380MB），碎块不归还 | 2026-09-17：`MALLOC_ARENA_MAX=2`（写进全部 13 个启动脚本） | **本地 A/B 测不出差别**（见下） | ⚠️ 疑似 no-op |
| ④ 内核页粒度 | THP=`always` 时 **522MB 位于 2MB 大页**，大页**不可部分归还**（页内剩一个小对象整块就还不了） | 2026-09-17：THP → `madvise`（systemd 单元 `thp-madvise.service`） | **机制确认生效**（大页→0）；**RSS 效果为噪声级** | ⚠️ 生效但收益不明 |

- **归因更正（重要）**：手册早期写的"mallopt 上线后空载基线 ~1200MB → ~670MB"是**错误归因** —— 那 1200→600MB 实测来自
  ①的配置项 `Autoload.Active=0`（见上表 8-20 数据）。② 的作用是"**防止阈值随运行时间动态上调**"，
  原理上对"跑久了才涨得明显"这个症状是对症的，但没有单独做过 A/B。
- **本机 2026-09-17 实测（改动前基线）**：mangosd RSS 1,188MB / 20h、`AnonHugePages` **522MB（占 44%）**、
  6 个 ~64MB anon arena 段、无 `MALLOC_*` 环境变量；同时 `creatures/gameobjects` 随玩家活动正常增减、
  下线 5 分钟后回落近半 → **对象侧没有泄漏**，剩余增长属于 ②③④（分配器/页层）。
  > ⚠️ 2026-10-16 合章标注：本句「对象侧没有泄漏」已被《[内存] 2026-10-02 定案》判定为**不完整** —— `creatures` 计数摆在那里，对象确实还在内存里（active 怪的出生网格锁把网格钉住），不是单纯的 arena 不归还；以 2026-10-02 那章为准。
- **验证顺序（分步单变量）**：先测 ③④（2026-09-17 晚随 nightly 生效，配置不动 → 干净 A/B）→
  若仍涨，再回头单独 A/B ②（临时去掉 mallopt 跑一天）→ 仍不行才上 heaptrack 类工具。
- **配套观测**（2026-09-17 起）：`[MEMSTAT]` 每 5 分钟记录 `maps/creatures/pets/gameobjects/dynobjs/players`
  （Linux 另含 `heap_inuse/free/arena`），写入 `/opt/mangos/logs/MemStat.log`；一键体检 `bash /opt/mangos/mem_detail.sh`。

#### 本地 Linux（WSL Ubuntu）A/B 实测 —— 2026-09-17 凌晨

**怎么测的**：本地 WSL2(Ubuntu 26.04 / 内核 6.18 / glibc 2.43) 里用 `file://` 从本仓库克隆 release 分支，
`RelWithDebInfo -O2 -g -fno-omit-frame-pointer` 编译（**538MB 带完整调试符号**），数据从 `x64_Debug` 拷入 WSL 内盘，
DB 指向 Windows 上的 MySQL（`wow@%` 用户），用 `screen` 起进程（**必须**：直接 nohup 会因控制台读 stdin EOF 而自杀），
采样 `/proc/pid/smaps_rollup` + `pmap -x` + `MemStat.log`。脚本：`_agent_tmp/wsl/wsl_ab_mem.sh`（A/B）、`wsl_build.sh`、`wsl_prepare_data.sh`。

| 场景 | ③④ 关（ARENA=16, THP=always） | ③④ 开（ARENA=2, THP=madvise） | 结论 |
|---|---|---|---|
| 空闲（8 分钟） | 起 677 → 末 **557MB**；`AnonHugePages` 462~600MB | 起 677 → 末 **508MB**；`AnonHugePages` **0** | ④ 生效；RSS -49MB（略好） |
| 带负载（`Autoload.Active=1`，10.6k 怪，8 分钟）⚠️ **非云端同构，见下** | 起 1,070 → 末 **1,036MB**；大页 **652MB**；~64MB 段 **3**；`heap_arena` 760MB | 起 1,074 → 末 **1,046MB**；大页 **0**；~64MB 段 **3**；`heap_arena` 739MB | ④ 生效；**③ 无差别**；RSS 略差 10MB |

- ⚠️ **方法论更正（站长指出，代码已核实）**：第二组"带负载"用 `Autoload.Active=1` 是**无效对照** ——
  active 怪会给自己**出生网格**挂 `unloadActiveLock`（`Map.cpp` → `incUnloadActiveLock` / `decUnloadActiveLock` 两处（原 :1700 / :1735，行号可能已漂移）），
  而 `GridStates.cpp` → `RemovalState::Update`（原 :59，行号可能已漂移）要求 **`if (!info.getUnloadLock())` 才允许卸载** →
  **只要 active 怪在活动列表里，那 74 个预加载网格永远不会被回收**。也就是说该组构造的是"网格被钉住"的场景，
  与云端 `Autoload.Active=0`（完全懒加载）**不同构**；其内部对比（③④ 同负载）仍成立，但不能外推到云端。
  以后要测"有负载"，正确做法是 **`Autoload.Active=0` + 真实玩家活动**（本地客户端登录，或直接用云端 3~4 人的日常负载）。
  > ⚠️ 2026-10-16 合章标注：本段"active 怪给自己出生网格挂 `unloadActiveLock`、74 个预加载网格永不回收"正是《[内存] 2026-10-02 定案》的结论（8-20 只修了一半），以那章为准；并见 T07（5238 换格崩溃）。
- **③ `MALLOC_ARENA_MAX=2` 很可能是 no-op**：两种配置下 ~64MB arena 段都是 **3 个**、`heap_arena` 几乎相同（760 vs 739MB）
  → 说明 glibc 在该负载下**本来就没长出很多 arena**，限制它没有内存收益，反而强制串行化分配（理论上有轻微吞吐代价）。
  云端那"6 个 ~64MB 段"的成因需要云端实测确认（可能包含主堆 brk 段）。
- **④ THP→madvise 机制确认、收益不明**：`AnonHugePages` 652/600MB → **0** 是干净的生效证据；但 RSS 效果是**噪声级**
  （空闲 -49MB、带负载 +10MB）→ **不能声称它省内存**。
- **两组都没有出现"增长"**（8 分钟内净变化为负，世界加载完后释放）→ 本地**测不出**"增长被治好"，也测不出"变坏"；
  增长需要**真实玩家 + 更长时间**才有意义。
- **溢出结论**：本地 Linux 证明 ③ 大概率无用、④ 只解决"大页不可部分归还"这个理论问题而实测无感 →
  **"内存还在涨"这件事不能指望 ③④ 解决**；若云端数据也无改善，应转向 **② mallopt 单变量 A/B** 或 **bpftrace memleak 在线附着**（零停机）定位真实分配点。

---

### [内存] 2026-10-02 定案：日增 ~600MB ＝ **active 怪的「出生网格锁」把网格永久钉住**（8-20 只修了一半）— 本地已修，待云端（2026-10-02）

> 起点是站长一句"被访问过的地图网格/生物缓存没有清理吗"，以及"以 CPU 换内存，现在 CPU 基本空闲"。
> 结论：**清理机制是好的，但有一条锁让网格永远回不去**；这条锁我们 8-20 只拆了一半。

#### 一、现象与数据（先把"是不是泄漏"钉死）

样本：云端 `mem_monitor.log` 8542 条 + `MemStat.log` 4198 条（5 分钟粒度，2026-09-17 起）。

- 每天 04:10 夜间重启把 RSS 打回 **~540MB**，一路涨到夜里 **~1.25GB**（约 **+30MB/h**），22 点后走平。
- **重启后的基线两周没漂**：`heap_inuse` 每日最小值一直 312–338MB ⇒ **不是"每 tick 泄漏"**，是"当天加载的东西不再释放"。
- 关键新证据（两次全量扫描）：
  - 把"5 分钟内掉 >2000 只怪"的事件全列出来，**掉到接近 0 的每一次时间点都对得上进程重启/停服**；
    纯运行中的卸载**最大只掉过 2884 只**。
  - 玩家走光后世界**回不到空载基线**：`10-02 01:00`（世界中 0 人）仍 **7521 只怪**；`09-30 01:30–03:00`（0 人）仍 **4831–4928**。
  - 一天里的"地板"**单向爬升**（`10-01`：05:00 地板 903 → 10:00 3516 → 14:00 6529 → 20:00 7621）。
- ⇒ 2026-09-17 那一章"对象侧没有泄漏，涨的是分配器/THP（②③④）"的结论**不完整**：
  `creatures` 计数摆在那里，**对象确实还在内存里**，不是单纯的 arena 不归还。

#### 二、定位：`unloadLock` 自锁（新增 `[MEMSTAT] grids/glocked/gremoval` 后本地实测）

- 本地服（`Autoload.Active=0`，**0 玩家**）：`grids=8 glocked=6 gremoval=8`，**15 分钟一动不动**
  ⇒ 8 个网格全在"该卸载"状态（REMOVAL），其中 **6 个被锁卡死**。
- 卸载只有两个条件（`src/game/Grids/GridStates.cpp` → `RemovalState::Update`（原 :59，行号可能已漂移））：`if (!info.getUnloadLock())` + 清除计时到期。
- 锁的**唯一**来源：`Map::AddToActive`（`src/game/Maps/Map.cpp` → `AddToActive()`（原 :1710-1727，行号可能已漂移））——
  `Creature::AddToWorld()`（`Creature.cpp` → `AddToWorld()`（原 :245，行号可能已漂移））对带 **`CREATURE_EXTRA_FLAG_ACTIVE`** 的怪调
  `SetActiveObjectState(true)` → `AddToActive` → 给它的**出生网格** `incUnloadActiveLock()`。
  （`setUnloadExplicitLock` 全仓**没有调用点**，所以观测到的锁只可能来自这个引用计数。）
- 解锁的唯一入口 `RemoveFromActive` 只有三个调用点：
  `ObjectGridUnloader::Visit`（**卸载之后**才跑，即我们 9 月的 `[GRIDFIX]` 防 UAF 那处）、
  `SetActiveObjectState(false)`（只有脚本与 `HomeMovementGenerator` 回家还原）、`Camera`。
  `Creature::RemoveFromWorld` **不调**它。
- ⇒ **自锁**：网格因为锁卸不掉，而解锁只发生在"卸掉时"。
- 8-20 的 `8499927c2「修复内存泄漏」` 只拆掉了 `ForceLoadGrid` 里的**显式锁**，注释原文写的
  "Grid lifetime is already managed correctly by AddToActive / RemoveFromActive … so this lock is redundant"
  **是错的**：两把锁不等价，剩下的那把同样还不了。
  上游 `3fb122cc3「Implement active objects support」` 本来就是同一结构（其 `ActiveState` 还额外要求
  `ActiveObjectsInGrid()==0`），所以**这不是我们引入的 bug，是上游设计**；我们 8-20 只是把"永不卸载"
  从 ACTIVE 状态挪到了 REMOVAL 状态。
- 受影响面：`creature_template.ExtraFlags & 4096` 共 **227 个模板 / 1133 个刷点**（跨 14 张图），
  普通怪一只不涉及。

#### 三、修法（站长先选 **A**，实测后又确认 **A+**）

文件：`src/game/Maps/Map.h`、`src/game/Maps/Map.cpp`、`src/game/Grids/GridStates.cpp`。

1. `Map::AddToActive`：**锁与"活动列表成员"严格配对**（重复 Add 不再重复计数 —— 否则计数永远还不清）。
2. `Map::RemoveFromActive`：不在活动列表里就**直接 return**（幂等）。
   顺带修掉一个隐患：旧代码在 `m_activeNonPlayersIter == end()` 分支里 `erase(itr)`，当对象不存在时
   是 `erase(end())`（**UB**）。幂等还有第二个用处：A+ 的"收起"会先放锁，随后队列里的删除路径
   会**再调一次** `RemoveFromActive`，此时必须是 no-op。
3. 新增 `Map::ReleaseActiveGridLocks(x, y)`：解绑**出生点在本网格**的 active 怪，分两类：
   - **人还在本网格里** → 直接解绑（随后的卸载会删掉它）；
   - **人已经跨到别的网格** → 见第 5 条（A+）。
4. `RemovalState::Update`：无玩家 + 清理计时到期 → 先解绑，**同一 tick 内卸载**
   （不留"解绑了却没删掉"的窗口）；若解绑后锁仍在（有玩家旁观的持有者），重置计时下次再试。
5. **A+（2026-10-02 追加，站长确认）**：只做 A 时仍有残留，`[MEMLOCK]` 诊断一跑就抓到了真相 ——
   被钉住的网格**每个只有 1 个持有人**，而且持有人**只走出了 6.5 / 6.5 / 21.5 / 21.9 码**
   （即出生点就在网格边界附近，日常游荡跨过一条线而已），且**全部 `playersNearIt=0`**。
   于是对这类"人跑出去了"的持有者再分两种：
   - **它当前所在网格附近有玩家** → 保留锁（那格有人用；等玩家走开、持有人随自己那格被卸载时自然释放）；
   - **它当前所在网格附近也没有玩家** → **随本网格一起收起**：`RemoveFromActive()` 当场放锁 +
     `AddObjectToRemoveList()` 交给标准删除路径（`Map::Remove` 会 `SaveRespawnTime()` 再删，
     网格下次加载时按 DB 在出生点重生）。语义与"它自己那格被卸载时一起消失"完全一致。

#### 四、验证（本地，2026-10-02）

**A 的第一轮**（站长登录玩了一会儿，正好当压力测试）：

| 时间 | players | grids | glocked | gremoval | creatures | mangosd RSS |
|---|---|---|---|---|---|---|
| 08:59 | 0 | 5 | 5 | 5 | 1666 | — |
| 09:04 | 1 | 140 | 30 | 113 | 14736 | 1228MB |
| 09:09 | 0 | 59 | 16 | 55 | 6544 | 849MB |
| 09:14 | 0 | 28 | 14 | 27 | 4127 | 852MB |
| 09:24 | 0 | 24 | 13 | 21 | 3520 | — |

⇒ 修前"6-8 个网格 15 分钟不动"的形态消失，但**稳定后仍有 ~13 个网格被锁**（就是 A+ 要治的那批）。

**`[MEMLOCK]` 诊断抓到的持有人**（0 玩家、刚启动）：

```
09:44:17 [MEMLOCK] map=530 grid=(37,44) STILL LOCKED unbound=0 kept=1
09:44:17 [MEMLOCK]   holder guid=9010400 entry=22304 spawn=(37,44) cur=(36,45) movedBy=21.9yd playersNearIt=0
09:44:17 [MEMLOCK] map=530 grid=(22,32) STILL LOCKED unbound=0 kept=1
09:44:17 [MEMLOCK]   holder guid=9010471 entry=23188 spawn=(22,32) cur=(23,32) movedBy=21.5yd playersNearIt=0
09:47:11 [MEMLOCK] map=530 grid=(24,32) STILL LOCKED unbound=0 kept=1
09:47:11 [MEMLOCK]   holder guid=9010457 entry=23188 spawn=(24,32) cur=(23,32) movedBy=6.5yd playersNearIt=0
```

**A+ 的第二轮**（站长 10:00:30 登录、骑着飞行坐骑满世界跑）：

| 时间 | players | grids | glocked | gremoval | creatures | mangosd RSS |
|---|---|---|---|---|---|---|
| 10:04 | 0（刚下线采样点） | 142 | 25 | 141 | 15668 | **1699MB** |
| 10:09 | 0 | **9** | 5 | 9 | 1510 | **693MB** |
| 10:14 | 0 | 9 | 7 | 9 | 1297 | 696MB |
| 10:19 | 0 | 10 | 6 | 7 | 1364 | 696MB |

⇒ 关键两点：① **满世界飞、加载 142 个网格时 `[MEMLOCK]` 一条都没有**（A 那轮同样条件立刻刷 3 条
"STILL LOCKED"）；② 下线后 5 分钟内 **RSS 1699 → 693MB**、网格 142 → 9。
全程无崩溃、无 `stale grid` 断言；GCC 预检（WSL `_agent_tmp/_wsl_preflight.sh`）对改动的 TU 全部通过（`ninja rc=0`）。

#### 五、待办 / 残余风险

- **云端未部署**（10-02 04:06 那次夜间构建失败，见下一章），等 10-03 04:06 窗口或站长指定的手工窗口。
  上线后要盯：夜间 `glocked` 是否趋 0、`mangosd_rss` 是否不再日增、有没有 `stale grid` 与 `[MEMLOCK]` 报错。
- **小残留（9-10 个网格 / ~1200-1360 只怪 / ~700MB，已确认不是永久钉住）**：A+ 后本地 0 玩家时
  稳定在这个地板（10:19→10:49 七个采样：grids 10/7/10/10/10/9/10、creatures 1364/1140/1360/1362/1359/1180/1363、
  RSS 704MB），而且这段时间 **`[MEMLOCK]` 一条都没有** ⇒ 没有任何网格被判"锁着卸不掉"，
  `creatures` 也在 ±10% 来回摆（**滚动加载**的形态，不是钉死）。
  ⚠️ **归因更正（2026-10-02 当天）**：我最初写"运输工具 + 常驻事件滚动加载"**站不住**，已核实：
  - 运输工具模板 `gameobject_template.ExtraFlags = 0`（`transports` 表 10 条全是 0）⇒ **不是 active 对象**，
    `Map::Add` 对非 active 对象只 `EnsureGridCreated`（`Map.cpp` → `Map::Add` 内（原 :500-503，行号可能已漂移）），**不会加载网格内容**；
  - **事件系统也不加载网格**：`GameEventMgr` 只在 `map->IsLoaded(...)` 时才生成事件对象
    （`GameEventMgr.cpp` → 生成处（原 :871/881，行号可能已漂移））；池系统同理（`PoolManager.cpp` → 生成处（原 :450/491，行号可能已漂移）只在已加载时生成）；
  - 实测本地当前 18 个激活事件 = **78 个刷点、10 个网格，且 `active_flag_spawns = 0`**（没有一个带 ACTIVE 标记）
    ⇒ 事件既不加载网格、也不通过 `AddToActive` 锁网格。
  0 玩家时**真正还能加载网格**的调用点只剩三类（全仓 `EnsureGridLoaded*/ForceLoadGrid` 调用点核对）：
  `CreatureCellRelocation`（非 active 的怪自己跨过网格边界，`Map.cpp` → 该调用点（原 :1245，行号可能已漂移））、
  `GameObjectRelocation`（非 active 的 GO 移动，`Map.cpp` → 该调用点（原 :1217，行号可能已漂移））、脚本/`ForceLoadGrid`
  （`ObjectMgr::LoadActiveEntities` 的 active 预载、Malchezaar、Cinematics）。**具体是哪一类尚未证实**；
  要证实只需再加一条"0 玩家时记录网格加载来源 + 格子坐标"的日志（与 `[MEMLOCK]` 同级的量级）。
- **✅ 2026-10-02 当天已证实（`[GRIDLOAD]` 日志，本地 0 玩家新开服）**：链条是
  **`AddToActive` → 级联 `creature-cross`**：
  ```
  14:02:51 [GRIDLOAD] map=530 grid=(37,44) src=AddToActive  by=Creature entry=22304 DBGuid:160814
  14:02:51 [GRIDLOAD] map=530 grid=(39,42) src=AddToActive  by=Creature entry=23153 DBGuid:161145
  14:03:27 [GRIDLOAD] map=530 grid=(37,45) src=creature-cross by=Creature entry=22304 DBGuid:160814
  14:04:09 [GRIDLOAD] map=530 grid=(22,32) src=AddToActive  by=Creature entry=23188 DBGuid:160669
  14:04:35 [GRIDLOAD] map=530 grid=(23,32) src=creature-cross by=Creature entry=23188 DBGuid:160669
  ```
  即：**带 `ACTIVE` 标记的怪在"它的网格还没加载"的情况下被生成出来**（dynguid/刷怪组的重生路径
  `SpawnManager` 不看网格是否加载，与事件系统 `if (map->IsLoaded(...))` 的做法不一致），
  随后 `Creature::AddToWorld` → `SetActiveObjectState(true)` → `AddToActive` → **`EnsureGridLoaded`
  把那一格拉起来**（`Map.cpp` → `AddToActive` 内的 `EnsureGridLoaded`（原 :1713，行号可能已漂移），全仓唯一一条"没有玩家也能加载网格内容"的路径）；
  这些 active 怪再自己巡逻跨格 → `creature-cross` 级联，一格接一格（每格约 130 只怪）。
  **这就是 0 玩家时那 9-10 格 / ~1300 只怪 / ~70-105MB 的来源。**
  若要彻底抹掉这个地板，正解是与事件系统对齐：**dynguid/刷怪组重生也只在"网格已加载"时才生成**
  （否则 active 怪就不该出现在未加载的格里，`AddToActive` 也就无从加载网格）。**未实施**。
- C 方案（数据侧减量）：1133 个 ACTIVE 刷点里，天灾入侵那 271 个（25027/25028/25030）本质是事件怪，
  可改由 `game_event` 驱动，直接减少会被钉住的网格。

---

### [PlayerBots/内存] 20 bot 配置：内存分解、对应代码改动、WSL 编译台与诊断开关 —— 2026-10-15（2026-10-15）

#### 一、这轮新确立的编译/验证模式（已同步写进 `HANDOFF_卡布魔兽运维.md` §六）

> **站长口径（2026-10-16）：不带模块的二进制 ⇒ 在云端手动编（或留作备份）；带模块的二进制 ⇒ 本地（WSL）编好上传。**
> `nightly_build_restart.sh` 已是 `PB_LOCAL_BUILD_ONLY`（不再自动编译，只做 dev SQL 应用 / 安装 / 起服）。
> 安装源固定是云端 `/root/Nmangos-tbc-build/src/mangosd/mangosd`——手工编的或 WSL 传来的都放这里，再跑 nightly 安装+起服。

- **带模块 ⇒ WSL 编**（本机 WSL **只用 `Ubuntu-20.04`**；另一个 `Ubuntu` 是空壳：gcc 15.2、无 `/opt/openssl3`、无 `/root/nb-build` ✗）：
  源码 `/root/Nmangos-tbc`，构建树 `/root/nb-build`（`BUILD_PLAYERBOTS=ON`），
  命令 **`make -j16 mangosd`**；产物拷成 **`/root/mangosd_pbN`**（`strip` 后约 **45 MB**，**每次记 md5**）。
  脚本：`_agent_tmp/wsl_sync_build_pb8.sh`。
- **不带模块 ⇒ 云端手动编**：云端构建树 `/root/Nmangos-tbc-build`（`BUILD_PLAYERBOTS=OFF` + 云端的省内存 flags
  `-O2 -DNDEBUG --param ggc-min-expand=5 --param ggc-min-heapsize=4096`），配置脚本 `/root/pb_cmake_configure.sh`
  （2026-10-16 已由 ON 改为 OFF 并备份）；编译时按 P0 先停 mangosd/mysqld。
- **本机 Linux 运行/剖析台**：`/root/run_local`（`dbc/maps/vmaps/mmaps` 软链到 `D:\Game\cmangos\x64_Debug`；
  四个库指向 Windows MySQL **`172.19.224.1:3306`**，用户 **`wslbot/wslbotpass`**）。
  两个**必踩的坑**：① 模块 conf 按 **`../etc/`** 找 ⇒ 必须放 `/root/etc/`；
  ② **stdin 必须保持打开**：`tail -f /dev/null | ./mangosd -c mangosd.conf`，
  否则控制台线程立刻 `Halting process`。
- **编码铁律**：`.h` **不要带 UTF-8 BOM** —— 带 BOM + PCH 会让 gcc 的 `#pragma once` 失效，
  报 `redefinition of _D_AIPLAYERBOT_CONFIG`（去掉 BOM 后 0 error）；`.cpp` 保留 BOM。
  `edit` 工具会丢 BOM、并把 CRLF 改成 LF ⇒ **每次改完先跑**
  `_agent_tmp/strip_header_bom.ps1` + `_agent_tmp/normalize_src.ps1` **再编译**。
- **诊断开关（env 门控，不设 = 空操作）**：`PB_RSS_LOG=1`（模块阶段 RSS）、`AHBOT_RSS_LOG=1`（AhBot 阶段 RSS）、
  `PB_NO_FETCH_AREA=1`（跳过 vmap 预载）、`PB_NO_TALENT_FILTER=1`、`PB_SKIP_ENTRY_GUIDPS=1`。

#### 二、代码改动

**模块仓库 `src/modules/PlayerBots`（19 文件，+573 / −70）**

| 文件 | 改了什么 |
|---|---|
| `playerbot/PlayerbotAIConfig.cpp/.h` | 新增 `PlayerbotLogRss()`（12 处里程碑打点）；新增配置 `AiPlayerbot.EnableFishLocations`（默认 `false`）|
| `playerbot/TravelMgr.cpp` | 鱼点默认关闭 + 查询只收 `RandomBotMaps` + 生成路径同样限定；`GetFishSpot()` 空表返回 `nullptr`；`FetchArea()` 加 `PB_NO_FETCH_AREA` 开关（guidps + 探索点）；`LoadQuestTravelTable` 改用引用不再整表拷贝 + `[SZ]` 规模日志 |
| `playerbot/strategy/Value.h` | 新增 `Value<T>::GetRef()`（`CalculatedValue`/`ManualSetValue` 各实现一个）|
| `playerbot/strategy/AiObjectContext.h` | 新增 `GAI_VALUE_REF` 宏（不拷贝取共享值）|
| `playerbot/strategy/values/TravelValues.cpp` | `EntryGuidpsValue` 加 `PB_NO_FETCH_AREA`；`EntryTravelPurposeMapValue` 两个大表改引用；`guidpMap[entry]` → `find()` |
| `playerbot/strategy/actions/FishAction.cpp` | `GetFishSpot()` 空指针防护（2 处；鱼点关掉后本来会崩）|
| `playerbot/RandomPlayerbotMgr.cpp` | 打点：`PrepareTeleportCache` 里程碑 + 每 5 个 bot 登录 RSS |
| `playerbot/RandomItemMgr.cpp` | `Init()` 每个子步骤打点 |
| `ahbot/AhBot.cpp`、`ahbot/ItemBag.cpp` | AhBot 打点（`AHBOT_RSS_LOG`）+ `AvailableItemsBag::Load` 每 2000 物品打点 |

**外层仓库**

- `src/game/AuctionHouseBot/AuctionHouseBot.cpp`（+49）：AhBot 打点 —— ⚠️ **这份是死代码**（真正跑的是**模块版** AhBot），
  **建议整体回滚** ✓。
- `src/game/DBScripts/ScriptMgr.cpp`、`src/game/Server/WorldSocket.cpp` 的改动**不是本会话的**（之前留下的）。
  ⇒ 其中 `WorldSocket.cpp` 另含 **2026-10-15 的"收发包日志默认对每个会话打开"**改动，见下面第四节。

#### 三、本会话实测结论（是事实，不是代码）

- **AhBot（模块版）`availableItems.Init()` = +508 MB** ✓；把模块键 **`AhBot.Enabled = 0`** ⇒ 峰值 **1569 MB vs 2075 MB** ✓。
  核心里那些键（`AuctionHouseBot.Enabled` / `Chance.Sell` / `MarketMaker.CatalogEnabled`）对本构建**全部无效（死代码）** ✓。
  > ⚠️ 2026-10-16 合章标注：本条的 A/B 归因（"AhBot 吃 508MB"）已被本文件《[内存/上游bug] `urand()` 每次调用泄漏约 5.4KB》就地自纠 —— 实为 `AhBot.Enabled = 0` 导致 `AvailableItemsBag::Init()` 整段被跳过（连带跳过约 10 万次 `urand()`），真正的账在 `urand()` 每次调用；以那一章为准。
- `ClearValue("entry guidps")` **只值 24 MB** ✓；之前看到的 **−590 MB 是 `sTerrainMgr.Update(24h)` 释放 `FetchArea()` 预载的 vmap** ✓。
- **地图 530 没有整图载入** ✓：`grids=5 / creatures=1631 / gameobjects=1841 / players=0`
  （`LoadAllGridsOnMaps=""`、`Autoload.Active=0`）✓。
- **鱼点 = +0 MB** ✓（原 +20 MB）—— 88,141 行世界鱼点不再进内存 ✓。
- **glibc `MALLOC_ARENA_MAX` / `TRIM` / `MMAP_THRESHOLD` 调参对 AhBot 无效果** ✓ ⇒ **不是分配器滞留** ✓。
- **Linux 分解（20 bot 配置）**：核心 **761** + tele **13** + `CreateRandomBots` **28** + `PlayerbotFactory::Init` **177** +
  物品 **33** + 文本/Talent **6** + **AhBot(Init) 508** + 启动后 **535** ≈ **2.1 GB** ✓。

#### 四、服务端收发包日志（PacketLog，2026-10-15 打开）

- 机制：`src/game/Server/PacketLog.cpp` —— 开关 = 配置项 **`PacketLogFile`**（配 `LogsDir` 前缀）⇒
  落盘 **`/opt/mangos/logs/packets.pkt`** ✓；格式 = **PKT 二进制**（`Signature 'PKT'`、`FormatVersion 0x0301`）✓，
  **收发双向**（`:125` CMSG/SMSG）✓，可用 WoWPacketParser/嗅探器直接打开 ✓；`fopen(..., "wb")` ⇒ **每次 reload/重启都会截断重写** ✓。
- **两道闸**（`WorldSocket.cpp` → 两个判定处（原 :109/208，行号可能已漂移），2026-10-16 核对）：① `CanLogPacket()` = 文件已打开 ✓；
  ② **`IsLoggingPackets()` = 每会话开关** ✓，原来默认 `m_loggingPackets(false)`（原 `:97`，现 `:100`）✗，
  由 GM 命令 **`.packetlog 1`** 打开 ✓。
- **已改为"每个会话默认打开"**：`WorldSocket.cpp` 把 `m_loggingPackets(false)`
  改成 **`m_loggingPackets(sPacketLog->CanLogPacket())`** ✓ ⇒ 只要 conf 里 `PacketLogFile` 非空，
  **所有角色自动落盘**，不需要在游戏里手动执行 `.packetlog 1` ✓（`.packetlog 0/1` 仍可做会话级临时覆盖 ✓）。
- 生效方式：改配置后 **`.reload config`** 即可让 `PacketLog::Reinitialize()` 重新开文件 ✓
  （`Level3.cpp` → `.reload config` 处理处（原 :357，行号可能已漂移））；但**代码改动需要重新编译安装一次 mangosd** ✓。
- 运维提醒：packet log **增长很快**且**每次重启被截断** ✓ ⇒ 需要按大小轮转/看护 ✓。
---

### [内存/上游bug] `urand()` 每次调用泄漏约 5.4KB：Boost 1.66 的 `thread_specific_ptr::get()` 恒返回 null —— 2026-10-16（2026-10-16）

**症状**：云端 2GB 两次被 OOM（anon-rss 1.43~1.51GB）；本机 WSL 跑同一份 Linux 二进制，
启动峰值 **2.1GB**，且内存**与随机调用次数成正比线性增长**（不是某个业务模块的数据）。

**定位链（每一步都是打点实测，不是推测）**

1. A/B：模块键 **`AhBot.Enabled = 0`** ⇒ 峰值 **2075 → 1569 MB**。当时以为"AhBot 吃 510MB"，
   其实是因为 `AhBot::Init()` 里 `if (!sAhBotConfig.Initialize()) return;`（`Initialize()` 返回 `enabled`）
   ⇒ **`availableItems.Init()` 整个被跳过**，连带跳过了它的 ~10 万次 `urand()`。

   > ⚠️ 2026-10-16 合章标注：本条"AhBot 吃 510MB"的 A/B 归因已被本条就地自纠取代 —— 实为 `AhBot.Enabled = 0` 导致 `AvailableItemsBag::Init()` 整段被跳过。
2. `AHBOT_RSS_LOG=1` 打点：`AvailableItemsBag::Load()` 每 2000 个物品打一行，**全程 1018 MB 不变**；
   **+508 MB 只出现在 `Load()` 返回之后的 shuffle/日志那一段**。
3. 那一段只有 `Shuffle(content[category])`（170 个分类，向量都极小：n = 0~930）+ 170 行 `outDetail`
   ⇒ 唯一可疑的就是 `Shuffle` 里的 **`urand()`**（`Shuffle` 每个分类做 `size*5` 轮、每轮 2 次 `urand`）。
4. `URAND_RSS_LOG=1` 打点（直接打在 `urand()` 里）：**每 5000 次调用 +27 MB** = **5.4 KB/次**（完美线性）；
   启动期约 11 万次调用 = **+1.07 GB**。
5. 再加一个 `initRand()` 计数打点 ⇒ **`initRand` 的调用次数 == `urand` 的调用次数**
   （5000/5000、10000/10000、…）⇒ 线程本地 RNG **每次调用都在重建**。

**根因**（`src/shared/Util/Util.cpp` → 线程本地 RNG 定义处（原 :35，行号可能已漂移），旧代码）：

```cpp
static MaNGOS::thread_local_ptr<std::mt19937> mtRand(&initRand);
std::mt19937* GetRandomGenerator() { return mtRand.get(); }
```

`MaNGOS::thread_local_ptr` 继承 `boost::thread_specific_ptr<T>`（`src/shared/Util/TSS.h` → 该模板定义处（原 :30，行号可能已漂移）），
其 `get()`（`TSS.h` → `get()` 实现处（原 :46-55，行号可能已漂移））逻辑是"`get_value()` 为空 ⇒ `m_generator()` + `reset()`"。
**本构建（Linux/WSL + Boost 1.66）里 `get_value()` 恒为 null** ⇒ 每次 `urand()/irand()/frand()/rand_norm()`
都 **`new std::mt19937`（2,496 B + `std::seed_seq` 开销）并把上一个丢掉** ⇒ **每次随机调用漏约 5.4 KB RSS**
（不报错、不崩、只是慢漏）。

**影响面（关键：不只是 AhBot）**：所有 `urand/irand/frand/rand_norm` 调用点都在漏，**运行期持续增长**
⇒ 这是云端 2GB 被 OOM 的**主因**。AhBot 的 `Shuffle`（`ItemBag.h`）只是**启动期最大的调用者**
（170 分类 × `size*5` × 2 次），所以内存账看起来记在 AhBot 头上。
Windows/MSVC 侧尚未复测（同一份 Boost 族代码，同样可疑）。

**修复**（`src/shared/Util/Util.cpp` → 线程本地 RNG 定义处（原 :31-50，行号可能已漂移））——改用 C++11 `thread_local`，每线程只建一次；
9 处 `mtRand.get()` 全部换成 `GetRandomGenerator()`：

```cpp
static thread_local std::mt19937* mtRand = nullptr;

std::mt19937* GetRandomGenerator()
{
    if (!mtRand)
        mtRand = initRand();
    return mtRand;
}
```

`initRand()` 内容未动 ⇒ **分布与 seed 方式完全不变**（纯内存修复）。

**验证（WSL 本机 Linux 测试台，AhBot 开、AutoDoQuests=0、MaxRandomBots=20）**：

| 指标 | 修复前 | 修复后 |
|---|---|---|
| `AvailableItemsBag::Load()` 期间 | 1018 MB（平坦） | 931 MB（平坦） |
| `ItemBag::Init done` | **1526 MB（+508）** | **931 MB（+0）** |
| 启动峰值 | **2086 ~ 2139 MB** | **1369 MB** |
| `initRand` 调用次数 | 与 `urand` 同步（11 万+） | **1** |

⇒ **单这一处 = 峰值 −700 MB**，并且**消除了运行期的持续泄漏**（重启后不再随时间爬升）。

**教训**

1. **线性泄漏先做"调用次数 × 单次成本"分解**：`5000 次 = +27MB` 一句话就把范围缩到 5.4 KB/次，
   比读实现猜快得多。
2. **"构造函数调用次数 == 业务调用次数"是判定"对象被反复重建"的硬断言** —— 加上这一条打点后立刻定案，
   不需要先看懂 `thread_specific_ptr` 的实现。
3. **别把内存账记在"最显眼的业务模块"上**：AhBot 看起来吃 508MB，实际是它**恰好是启动期最大的 `urand` 调用者**；
   同一条泄漏在 pool/spawn/bot 等所有随机点上也在漏。
4. **上游第三方抽象（boost TSS）可能整段失效且无声**（不报错、不崩、只是慢漏）⇒
   关键路径（RNG、线程本地缓存）值得用自己的 `thread_local` 实现，而不是依赖 `thread_specific_ptr`。

**相关文件**：`src/shared/Util/Util.cpp` → 线程本地 RNG 定义处（原 :31-50，行号可能已漂移）、`src/shared/Util/TSS.h` → 该模板与 `get()`（原 :30-55，行号可能已漂移）、
`src/modules/PlayerBots/ahbot/ItemBag.h`（`Shuffle`，启动期最大调用者）、
`src/modules/PlayerBots/ahbot/AhBot.cpp` + `ahbot/ItemBag.cpp`（`AHBOT_RSS_LOG` 打点，env 门控、可保留）。
### [内存/懒加载] 0 玩家时"补刷/生成"仍会整格载入 terrain+vmap —— 启动 +470MB（2026-10-16，已修，本地实测 −487MB）

#### 现象

- 启动后（**0 玩家**、20 bot、`AutoDoQuests=0`）RSS 从约 840MB 涨到约 1,310MB（**+470MB**），之后进入平台不再涨。
- `server memstat`（控制台命令）平台期读数：`heap_inuse=643MB / heap_arena=648MB`，而 **RSS=1,310MB**
  ⇒ 约 660MB 不在 glibc 主 arena 账上（多线程/大块 `mmap` 分配，`mallinfo` 看不见）。
- **反证**：把拍卖行挂单从 12,095 条降到 4,022 条，这段增长几乎不变 ⇒
  此前"拍卖行挂单 ≈ 450MB"的归因**被证伪**（那是相关性归因，不是因果）。

#### 排除项（全部实测，均无变化）

| 实验 | 峰值 |
|---|---|
| 基线 | 1,327 MB |
| `MALLOC_ARENA_MAX=1` | 1,321 MB |
| `MapUpdate.Threads=1` | 1,314 MB |
| `mmap.enabled=0`（导航网格） | 1,300 MB |
| **`vmap.enableLOS/Height/IndoorCheck=0`** | **698 MB** ⇒ 增长整段消失 |

⇒ 这 +470MB **全在 terrain/vmap 这条链上**；与 arena、map 线程数、导航网格（mmap）都无关。

#### 根因链（massif + `addr2line` 调用栈 + `[GRIDLOAD]`/`[VMAP#]` 计数）

- 前 150 次"按格加载"（`TerrainInfo::LoadMapAndVMap()`，`mapOnly=false`）的调用栈：
  **101 次** `Creature::InitEntry() → IsSwimmable() → GetHeightStatic()`（刷生物时判定"是否在水中"，上游逻辑）、
  **16 次** `Creature::IsAirbornePosition()`（本 fork 的重力 flag 补丁）、
  **13 次** `PlayerbotFactory::Init() → WorldPosition::getAreaLevel()`、**3 次** `GameObject::Create()`。
- 网格加载（`Map::ReportGridLoad()`，`GRIDLOAD_TRACE=1`）：0 玩家时全程只有 **6 次**，且全部是
  `src=AddToActive by=Creature` —— `SpawnManager::Update()` 的**补刷队列不检查网格是否已载**就调
  `SpawnInfo::ConstructForMap()` ⇒ `WorldObject::SpawnCreature()` ⇒ `Map::AddToActive()` ⇒
  `Map::EnsureGridLoaded()`：整格对象连同该格 terrain(`.map`) + vmap 一起被拉进内存。
- 量级：`WorldModel::readFile()`（`VMAP_TRACE=1`）计数 **4,351 个 vmap 瓦片 / 文件总量 130MB**，
  同期 RSS 涨约 700MB（≈ **5.4 倍**文件体积 —— 解析成 mesh/BIH 结构），
  且 **vmap 数据不随网格卸载释放**（所以 `grids=2` 时 RSS 仍然高）。

#### 修复（懒加载口径：**逻辑不改，只挡"按需加载"**）

- `TerrainInfo::VmapLazyScope`（`GridMap.h` / `GridMap.cpp`）：作用域内 vmap **只使用已加载数据**，
  不再因为一次高度/游泳判定载入新瓦片（已加载瓦片仍照常登记，保持 `VMAP-KEEPALIVE` 记账）。
  用于 `WorldObject::SpawnCreature()` / `SpawnGameObject()`（`Entities/Object.cpp`）与
  `ObjectGridLoader::LoadHelper()`（`Grids/ObjectGridLoader.cpp`，网格加载创建整格对象那条路）。
- `SpawnGroup::Spawn()`：`Active` 组不再"隔空刷新"——开放世界与副本统一要求 `Map::IsLoaded()`，
  仅显式 `forced`（例如脚本 `Spawn(true, ...)`）例外；网格加载时 `SpawnGroup::Update()` 会照常刷。
- `SpawnManager::Update()` + 新增 `SpawnManager::IsSpawnGridLoaded()`：补刷对象所在网格未加载则**不刷**，
  等网格真被加载后再刷。

#### 实测（WSL 本机测试台，20 bot，同负载）

| 指标 | 修复前 | 修复后 |
|---|---|---|
| 启动峰值 | 1,327 MB | **840 MB** |
| vmap 瓦片 / 字节 | 4,351 个 / 130 MB | 0 玩家时 **网格加载 0 次** |
| `[GRIDLOAD]` 次数 | 6（全部 `by=Creature`） | **0** |

启动曲线（修复后）：`15s:690MB → 30s:836 → 45s:840(峰值) → 60s:786 → 75s:786`。

#### 诊断开关（env 门控、默认静默，保留）

`GRIDLOAD_TRACE=1`（`Map.cpp` → `Map::ReportGridLoad()`，逐次网格加载 + 调用栈）、
`VMAP_TRACE=1`（`vmap/WorldModel.cpp` → `WorldModel::readFile()`，瓦片计数/字节/RSS）、
`TERRAIN_TRACE=1`（`GridMap.cpp` → `TerrainInfo::LoadMapAndVMap()`，按格加载 + 调用栈；
输出已减去可执行文件加载基址，可直接 `addr2line -f -C -e mangosd <addr>` 解析）。

#### 教训

1. **相关性归因必须做反证实验**：挂单 12k→4k 而增长不变，一句话就推翻了"挂单 450MB"。
2. **消融要挑"最贵且可一键关掉"的那一层**（`vmap.*=0`），比读代码猜快得多。
3. `mallinfo` 只报主 arena ⇒ 多线程/大块 `mmap` 会"隐身"；**`RSS − heap_inuse` 的差值本身就是线索**。
4. 懒加载服务器上，**任何"补刷/生成"都要先问网格载了没有**：否则一个 0 玩家的启动过程
   就能把整张图的地形/导航拉进内存。

**相关文件**：`src/game/Maps/SpawnManager.cpp`（`SpawnManager::Update()` / `SpawnManager::IsSpawnGridLoaded()`）、
`src/game/Maps/SpawnGroup.cpp`（`SpawnGroup::Spawn()`）、`src/game/Maps/GridMap.cpp` + `GridMap.h`
（`TerrainInfo::LoadMapAndVMap()` / `TerrainInfo::VmapLazyScope`）、`src/game/Entities/Object.cpp`
（`WorldObject::SpawnCreature()` / `SpawnGameObject()`）、`src/game/Grids/ObjectGridLoader.cpp`（`LoadHelper()`）、
`src/game/Maps/Map.cpp`（`Map::ReportGridLoad()`）。
