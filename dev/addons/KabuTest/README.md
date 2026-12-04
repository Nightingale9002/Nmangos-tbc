# KabuTest 1.0.0

魔兽世界 **2.4.3** 客户端插件，目标为本地格鲁尔（entry 19044）、总计25人且含真人。无需Python或重新编译世界服。

将整个 `KabuTest` 文件夹放进客户端 `Interface/AddOns/`，在角色选择页启用插件。登录本地服后输入 `/kbtest` 打开面板。

唯一完整操作流程、检查范围与失败处理见 [单Boss并发测试流程 → 2.2 KabuTest](../../单Boss并发测试流程.md)。插件使用真实客户端登录及现有公开命令，不自动管理WSL/数据库/服务进程。

Lua 5.1离线用例：`dev/tests/test_kabu_test.py`，需另装 `lupa` 后运行pytest；插件使用者不需要这些开发依赖。离线接口桩通过不代表游戏实测通过。

客户端API参考原版2.4.3界面源： [RaidFrame.lua](https://raw.githubusercontent.com/MOUZU/Blizzard-WoW-Interface/master/2.4.3/FrameXML/RaidFrame.lua)、[PartyMemberFrame.lua](https://raw.githubusercontent.com/MOUZU/Blizzard-WoW-Interface/master/2.4.3/FrameXML/PartyMemberFrame.lua)。服务器入口以本仓库 `BotRecruitment.cpp → HandleRaidFillCommand()`、`GroupHandler.cpp → HandleRaidReadyCheckOpcode()` 为准。
