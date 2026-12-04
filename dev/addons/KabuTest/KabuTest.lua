-- WoW 2.4.3 / Lua 5.1. Real client login and the existing public commands.
KabuTest = { VERSION = "1.0.0", SIZE = 25, LEVEL = 70, BOSS = 19044 }
local T = KabuTest
local terminal = { KILL=true, WIPE=true, RESET=true, NOT_STARTED=true,
    TIMEOUT=true, ABORTED=true, INTERRUPTED=true }

local function now() return time() end
local function say(text)
    DEFAULT_CHAT_FRAME:AddMessage("|cff66ccff[KabuTest]|r " .. text)
end
local function bounded(list, value, limit)
    table.insert(list, value)
    if #list > limit then table.remove(list, 1) end
end
local function record(kind, text)
    if T.run then bounded(T.run.events, { at=now(), kind=kind, text=text }, 400) end
end
local function status(text)
    T.status = text
    if T.label then T.label:SetText(text) end
end
local function fail(text)
    record("blocked", text)
    status("停止在当前步骤：" .. text)
    say(text)
    return false
end
function T.LocalEndpoint()
    local host = string.lower(GetCVar("realmList") or "")
    host = string.gsub(host, "^%s*(.-)%s*$", "%1")
    if host == "localhost" or host == "::1" then return true end
    host = string.gsub(host, ":%d+$", "")
    local a,b,c,d = string.match(host, "^(%d+)%.(%d+)%.(%d+)%.(%d+)$")
    a,b,c,d = tonumber(a),tonumber(b),tonumber(c),tonumber(d)
    if not a or a > 255 or b > 255 or c > 255 or d > 255 then return false end
    return a == 127 or a == 10 or (a == 192 and b == 168) or
        (a == 172 and b >= 16 and b <= 31)
end
local function leader()
    if GetNumRaidMembers() > 0 then return IsRaidLeader() end
    return GetNumPartyMembers() == 0 or IsPartyLeader()
end
local function member(unit)
    local hp, maximum = UnitHealth(unit), UnitHealthMax(unit)
    local mana, maxmana = UnitMana(unit), UnitManaMax(unit)
    return { unit=unit, name=UnitName(unit) or unit, guid=UnitGUID(unit),
        level=UnitLevel(unit), online=not not UnitIsConnected(unit),
        exists=not not UnitExists(unit), visible=UnitIsVisible and not not UnitIsVisible(unit),
        dead=not not UnitIsDeadOrGhost(unit), combat=not not UnitAffectingCombat(unit),
        hp=hp, maxhp=maximum, mana=mana, maxmana=maxmana,
        manaUser=UnitPowerType(unit) == 0 }
end
function T.Roster()
    local rows = {}
    local n = GetNumRaidMembers()
    if n > 0 then
        for i=1,n do table.insert(rows, member("raid" .. i)) end
    else
        table.insert(rows, member("player"))
        for i=1,GetNumPartyMembers() do table.insert(rows, member("party" .. i)) end
    end
    return rows
end
local function signature(rows)
    local keys = {}
    for _,m in ipairs(rows) do table.insert(keys, m.guid or ("unknown:" .. m.unit)) end
    table.sort(keys)
    return table.concat(keys, ",")
end
local function boss()
    if not UnitExists("target") then return nil end
    local guid = UnitGUID("target")
    -- 2.4.3 creature GUID: 0x + high16 + entry24 + low24.
    local entry = guid and tonumber(string.sub(guid, 7, 12), 16)
    if entry ~= T.BOSS then return nil end
    local m = member("target")
    m.entry = entry
    return m
end
function T.Check(full)
    local errors, rows, seen = {}, T.Roster(), {}
    if not T.LocalEndpoint() then table.insert(errors, "realmList须为本机/WSL的本地地址") end
    if UnitLevel("player") ~= T.LEVEL then
        table.insert(errors, "队长实际等级=" .. tostring(UnitLevel("player")) .. "，要求70")
    end
    if not leader() then table.insert(errors, "请由真人队长操作") end
    if UnitOnTaxi("player") then table.insert(errors, "队长正在飞行") end
    local inside, kind = IsInInstance()
    if full and (not inside or kind ~= "raid") then table.insert(errors, "须在团队副本内") end
    if full and (#rows ~= T.SIZE or GetNumRaidMembers() ~= T.SIZE) then
        table.insert(errors, "实际人数=" .. #rows .. "，要求总计25人（含真人）")
    end
    for _,m in ipairs(rows) do
        local bad = {}
        if not m.guid or seen[m.guid] then table.insert(bad, "身份未知/重复") end
        if m.guid then seen[m.guid] = true end
        if not m.online or not m.exists then table.insert(bad, "离线/未加载") end
        if m.level ~= T.LEVEL then table.insert(bad, "等级" .. tostring(m.level)) end
        if m.dead or m.hp <= 0 then table.insert(bad, "死亡/血量未知") end
        if m.combat then table.insert(bad, "战斗中") end
        if full then
            if not m.visible then table.insert(bad, "不在客户端可见范围，无法确认同场") end
            if m.maxhp <= 0 or m.hp ~= m.maxhp then table.insert(bad, "未满血/血量未知") end
            if m.manaUser and (m.maxmana <= 0 or m.mana < m.maxmana * .8) then
                table.insert(bad, "法力不足80%/未知")
            end
        end
        if #bad > 0 then table.insert(errors, m.name .. "：" .. table.concat(bad, "/")) end
    end
    return #errors == 0, errors, rows
end
local function needRun()
    if not T.run then return fail("先点“新建本轮”") end
    if T.run.pullIssued or terminal[T.run.stage] then return fail("本轮已封存；查看报告，不再发令") end
    return true
end
local function check(full)
    local ok, errors, rows = T.Check(full)
    if not ok then return fail(table.concat(errors, "；")) end
    return true, rows
end
local function send(text)
    record("command", text)
    local ok, err = pcall(SendChatMessage, text, "SAY")
    if not ok then return fail("命令发送异常：" .. tostring(err)) end
    return true
end
function T.New()
    if T.run and T.run.filling then
        return fail("当前补位仍在途；等待回执，必要时在游戏内 .添加 取消 后结束记录")
    end
    if T.run and T.run.pullIssued and not terminal[T.run.stage] then
        return fail("当前战斗尚在观察，先结束或停止记录")
    end
    if not T.LocalEndpoint() then return fail("仅用于本机/WSL；先连接本地测试服") end
    KabuTestDB = KabuTestDB or { runs={} }
    KabuTestDB.runs = KabuTestDB.runs or {}
    if T.run and not terminal[T.run.stage] then
        T.run.stage = "ABORTED"
        record("end", "操作者新建轮次，前轮准备终止")
    end
    local id = date("%Y%m%d_%H%M%S") .. "_" .. tostring(#KabuTestDB.runs+1)
    T.run = { id=id, version=T.VERSION, stage="NEW", started=now(),
        realm=GetRealmName(), endpoint=GetCVar("realmList"), observer=UnitName("player"),
        events={}, samples={}, tank="", pullIssued=false }
    bounded(KabuTestDB.runs, T.run, 5)
    status("新建本轮：" .. id)
    record("new", "25人包含真人；首领entry=19044；只发一次pull")
    return true
end
function T.Inspect()
    local ok, errors, rows = T.Check(false)
    if T.run and not T.run.pullIssued then T.run.roster = rows end
    if not ok then return fail(table.concat(errors, "；")) end
    status("队长70级，现有" .. #rows .. "人状态通过；补满后再做全团检查")
    return true
end
function T.Fill()
    if not needRun() then return false end
    if T.run.filling then return fail("已有补位在途，点“招募状态”等待回执") end
    if not check(false) then return false end
    T.run.clearance, T.run.readyAt, T.run.readyAck = nil,nil,nil
    T.run.fillAt, T.run.fillReceipt, T.run.filling = now(),false,true
    T.run.stage = "FILLING"
    status("补位中：等待真实入队，超时或拒绝时停止")
    if not send(".补位25") then T.run.filling=false; return false end
    return true
end
function T.RecruitStatus()
    if not needRun() or not T.LocalEndpoint() then return false end
    return send(".添加 状态")
end
function T.Clearance()
    if not needRun() then return false end
    local ok, rows = check(true)
    if not ok then return false end
    local b = boss()
    if not b or b.dead or b.combat or b.hp ~= b.maxhp then return fail("选中满血脱战的格鲁尔") end
    T.run.filling=false
    T.run.clearance = { at=now(), roster=signature(rows), boss=b.guid, zone=GetRealZoneText(),
        method="GM人工确认：已核对固定/巡逻/id=0随机刷点，保留必要机制及原生前置" }
    T.run.stage = "CLEARANCE_CONFIRMED"
    record("clearance_manual", T.run.clearance.method)
    status("已记录人工清场确认；须在180秒内完成就位与起手")
    return true
end
local function cleared(rows, b)
    local c = T.run.clearance
    return c and now()-c.at <= 180 and c.boss == b.guid and c.roster == signature(rows)
        and c.zone == GetRealZoneText()
end
function T.Ready()
    if not needRun() then return false end
    local ok, rows = check(true)
    if not ok then return false end
    local b = boss()
    if not b or b.dead or b.combat or not cleared(rows,b) then
        return fail("先完成原生前置/清场，选中格鲁尔并点人工清场确认")
    end
    if not DoReadyCheck or not GetReadyCheckStatus then return fail("客户端缺少就位检查API") end
    T.run.readyAt, T.run.readyAck, T.run.readyMembers = now(),false,{}
    T.run.readyBoss, T.run.readyRoster, T.run.stage = b.guid,signature(rows),"READY_WAIT"
    record("ready_request", "请求原生就位检查，等待职责锁定及25人ready")
    DoReadyCheck()
    status("等待本次职责锁定公告与25人ready；不自动起手")
    return true
end
function T.SetTank(name)
    if not needRun() then return false end
    name = string.match(name or "", "^%s*(.-)%s*$")
    for _,m in ipairs(T.Roster()) do
        if m.name == name and not UnitIsUnit(m.unit,"player") then
            T.run.tank=name
            record("tank", name .. "（操作者依据职责公告指定的bot坦克）")
            status("起手bot坦克：" .. name)
            return true
        end
    end
    return fail("坦克名字须为当前团员，且不能是观察者本人")
end
function T.Pull()
    if not needRun() then return false end
    local ok, rows = check(true)
    if not ok then return false end
    local b = boss()
    local r = T.run
    if not b or b.dead or b.combat or b.hp ~= b.maxhp then return fail("选中满血脱战的格鲁尔") end
    if not cleared(rows,b) then return fail("清场确认过期或目标/名单/场地变化，请重新核对") end
    if r.stage ~= "READY" or not r.readyAck or now()-r.readyAt > 120
        or r.readyBoss ~= b.guid or r.readyRoster ~= signature(rows) then
        return fail("本次25人ready/职责锁定未通过或已过期")
    end
    local found = false
    for _,m in ipairs(rows) do if m.name == r.tank then found=true end end
    if not found or r.tank == "" then return fail("先依据职责公告填写bot坦克名字") end
    -- Reserve before sending. Even a send exception consumes this run's only pull.
    r.pullIssued, r.pullAt, r.stage, r.bossGuid = true,now(),"PULL_SENT",b.guid
    r.roster = rows
    record("pull_reserved", "本轮唯一起手已占用；不会自动补发")
    local sent = send(".bot cmd " .. r.tank .. " pull")
    if not sent then r.stage="INTERRUPTED"; return false end
    status("已发唯一起手；保持选中格鲁尔，正在记录")
    return true
end
local function finish(verdict, reason)
    T.run.stage, T.run.ended, T.run.reason = verdict,now(),reason
    record("end", verdict .. "：" .. reason)
    status(verdict .. "：" .. reason)
    say(verdict .. "；点“报告”查看证据")
end
function T.Poll()
    local r = T.run
    if not r or terminal[r.stage] then return end
    if r.filling then
        if GetNumRaidMembers() == T.SIZE then
            r.filling, r.stage = false,"FILLED"
            record("fill_count", "真实团队人数25，含真人；仍须清场及全团检查")
            status("已达25人；核对分队/职责公告、原生前置和清场")
        elseif now()-r.fillAt > 180 or (not r.fillReceipt and now()-r.fillAt > 15) then
            r.filling, r.stage = false,"FILL_BLOCKED"
            fail("补位回执/进展超时；查看招募状态与报告，不自动重发")
        end
    end
    if r.stage == "READY_WAIT" then
        local all, rows = true,T.Roster()
        for _,m in ipairs(rows) do
            local s = GetReadyCheckStatus(m.unit)
            if s == "ready" then r.readyMembers[m.guid or m.unit]=true
            elseif s == "notready" then r.readyMembers[m.guid or m.unit]=false end
            if not r.readyMembers[m.guid or m.unit] then all=false end
        end
        if now()-r.readyAt > 120 then
            r.stage="READY_BLOCKED"; fail("就位检查超时，未起手")
        elseif all and #rows == T.SIZE and signature(rows) == r.readyRoster and r.readyAck then
            r.stage="READY"
            record("ready_pass", "25人ready + 本次服务端职责锁定；起手前仍复查满血/法力/目标/名单")
            status("25人ready且职责锁定；指定bot坦克后可点唯一起手")
        end
    end
    if not r.pullIssued then return end
    local b, rows = boss(),T.Roster()
    if #rows ~= T.SIZE or signature(rows) ~= signature(r.roster) then
        finish("INTERRUPTED","战斗中名单变化，不能据此判完整25人结果"); return
    end
    if not b or b.guid ~= r.bossGuid or not b.visible then
        r.targetLost = r.targetLost or now()
        if now()-r.targetLost >= 10 then finish("INTERRUPTED","目标丢失，无法确认Boss状态") end
        return
    end
    r.targetLost=nil
    for _,m in ipairs(rows) do
        if not m.online or not m.exists or not m.visible then
            finish("INTERRUPTED",m.name .. "离线/不可见，停止完整战斗判定"); return
        end
    end
    if b.combat and not r.firstCombat then
        r.firstCombat, r.stage = now(),"IN_COMBAT"
        record("combat", "目标格鲁尔进入战斗")
    end
    if not r.lastSample or now()-r.lastSample >= 5 then
        bounded(r.samples,{ at=now(), boss=b, members=rows },150)
        r.lastSample=now()
    end
    if r.firstCombat and b.dead and b.hp == 0 then finish("KILL","目标死亡，需结合服务端日志验收机制"); return end
    local dead, combat = 0,false
    for _,m in ipairs(rows) do
        if m.dead and m.hp == 0 then dead=dead+1 end
        if m.combat then combat=true end
    end
    if r.firstCombat and dead == T.SIZE then finish("WIPE","25人均被客户端确认死亡"); return end
    if r.firstCombat and not b.combat and not combat and b.hp == b.maxhp then
        r.resetAt = r.resetAt or now()
        if now()-r.resetAt >= 5 then finish("RESET","交战后Boss满血且全团脱战"); return end
    else r.resetAt=nil end
    if not r.firstCombat and now()-r.pullAt >= 90 then finish("NOT_STARTED","起手命令后90秒未观察到Boss交战"); return end
    if r.firstCombat and now()-r.firstCombat >= 480 then finish("TIMEOUT","战斗观察达到480秒"); return end
end
function T.Chat(text)
    local r = T.run
    if not r or not text then return end
    local relevant = string.find(text,"补位",1,true) or string.find(text,"招募",1,true)
        or string.find(text,"职责",1,true) or string.find(text,"第%d队")
        or string.find(text,"准备完成",1,true)
    if relevant then record("receipt",text) end
    if r.filling and relevant then
        r.fillReceipt=true
        local rejected = {"没有空闲", "补位暂停", "无法全部安排", "招募已停止",
            "账号池为空", "缺少装备权重", "不能准备", "等级过低", "补位已停止"}
        for _,part in ipairs(rejected) do
            if string.find(text,part,1,true) then
                r.filling, r.stage = false,"FILL_BLOCKED"
                fail(text); break
            end
        end
    end
    if r.stage == "READY_WAIT" and string.find(text,"职责已锁定",1,true) then
        r.readyAck=true
        record("ready_roles",text)
    end
end
function T.Stop()
    if T.run and not terminal[T.run.stage] then
        T.run.filling=false
        finish("ABORTED","操作者停止记录；未向服务器发送停服/踢人/重置命令")
    end
end
function T.ReportText()
    local r = T.run
    if not r then return "尚未新建本轮" end
    local lines = {"KabuTest " .. T.VERSION, "run=" .. r.id, "stage=" .. r.stage,
        "observer=" .. r.observer, "realm=" .. r.realm, "endpoint=" .. r.endpoint,
        "tank=" .. r.tank, "pull_issued=" .. tostring(r.pullIssued),
        "first_combat=" .. tostring(r.firstCombat), "reason=" .. (r.reason or "尚未结束"),
        "清场=GM人工确认；本工具不自动核验随机刷点/前置，不自动清场。",
        "职责/站位效果须结合本轮服务器日志；下面不是机制通过证明。", "", "事件："}
    for _,e in ipairs(r.events) do
        table.insert(lines,date("%H:%M:%S",e.at) .. " [" .. e.kind .. "] " .. e.text)
    end
    table.insert(lines,"\n采样：time,boss_hp,boss_maxhp,alive,combat")
    for _,s in ipairs(r.samples) do
        local alive=0
        for _,m in ipairs(s.members) do if not m.dead and m.hp > 0 then alive=alive+1 end end
        table.insert(lines,table.concat({s.at,s.boss.hp,s.boss.maxhp,alive,tostring(s.boss.combat)},","))
    end
    return table.concat(lines,"\n")
end
local function reportWindow()
    if not T.report then
        local f=CreateFrame("Frame","KabuTestReport",UIParent)
        f:SetWidth(650); f:SetHeight(440); f:SetPoint("CENTER"); f:SetFrameStrata("DIALOG")
        f:SetBackdrop({bgFile="Interface\\DialogFrame\\UI-DialogBox-Background",edgeFile="Interface\\DialogFrame\\UI-DialogBox-Border",tile=true,tileSize=32,edgeSize=24,insets={left=8,right=8,top=8,bottom=8}})
        local close=CreateFrame("Button",nil,f,"UIPanelCloseButton"); close:SetPoint("TOPRIGHT")
        local sc=CreateFrame("ScrollFrame","KabuTestReportScroll",f,"UIPanelScrollFrameTemplate")
        sc:SetPoint("TOPLEFT",20,-30); sc:SetPoint("BOTTOMRIGHT",-35,20)
        local edit=CreateFrame("EditBox",nil,sc)
        edit:SetMultiLine(true); edit:SetAutoFocus(false); edit:SetFontObject(ChatFontNormal)
        edit:SetWidth(580); edit:SetHeight(380)
        edit:SetScript("OnEscapePressed",function() f:Hide() end)
        sc:SetScrollChild(edit); T.report,T.reportEdit=f,edit
    end
    T.reportEdit:SetText(T.ReportText()); T.report:Show(); T.reportEdit:SetFocus(); T.reportEdit:HighlightText()
end
function T.UI()
    if T.panel then T.panel:Show(); return end
    local f=CreateFrame("Frame","KabuTestPanel",UIParent)
    T.panel=f
    f:SetWidth(400); f:SetHeight(370); f:SetPoint("CENTER"); f:SetMovable(true); f:EnableMouse(true)
    f:RegisterForDrag("LeftButton")
    f:SetScript("OnDragStart",function() f:StartMoving() end)
    f:SetScript("OnDragStop",function() f:StopMovingOrSizing() end)
    f:SetBackdrop({bgFile="Interface\\DialogFrame\\UI-DialogBox-Background",edgeFile="Interface\\DialogFrame\\UI-DialogBox-Border",tile=true,tileSize=32,edgeSize=24,insets={left=8,right=8,top=8,bottom=8}})
    local title=f:CreateFontString(nil,"OVERLAY","GameFontNormalLarge")
    title:SetPoint("TOP",0,-18); title:SetText("KabuTest · 本地格鲁尔25人")
    local close=CreateFrame("Button",nil,f,"UIPanelCloseButton"); close:SetPoint("TOPRIGHT")
    local label=f:CreateFontString(nil,"OVERLAY","GameFontHighlightSmall")
    label:SetPoint("TOPLEFT",20,-46); label:SetWidth(360); label:SetHeight(62); label:SetJustifyH("LEFT")
    T.label=label; label:SetText(T.status or "先新建本轮。25人包含真人；每轮只发一次pull。")
    local actions={
        {"1 新建本轮",T.New}, {"2 检查队长",T.Inspect},
        {"3 补位25",T.Fill}, {"招募状态",T.RecruitStatus},
        {"4 确认已清场（人工）",T.Clearance}, {"5 就位检查",T.Ready},
        {"6 唯一起手",T.Pull}, {"报告 / 复制",reportWindow},
        {"停止记录",T.Stop}}
    for i,a in ipairs(actions) do
        local b=CreateFrame("Button",nil,f,"UIPanelButtonTemplate")
        b:SetWidth(172); b:SetHeight(26)
        b:SetPoint("TOPLEFT",20+((i-1)%2)*184,-112-math.floor((i-1)/2)*34)
        b:SetText(a[1]); local action=a[2]; b:SetScript("OnClick",function() action() end)
    end
    local hint=f:CreateFontString(nil,"OVERLAY","GameFontHighlightSmall")
    hint:SetPoint("TOPLEFT",20,-292); hint:SetText("依据职责公告填写bot坦克名字，然后点设置：")
    local edit=CreateFrame("EditBox","KabuTestTank",f,"InputBoxTemplate")
    edit:SetPoint("TOPLEFT",26,-314); edit:SetWidth(210); edit:SetHeight(24); edit:SetAutoFocus(false)
    local set=CreateFrame("Button",nil,f,"UIPanelButtonTemplate")
    set:SetPoint("TOPLEFT",248,-314); set:SetWidth(120); set:SetHeight(24); set:SetText("设置坦克")
    set:SetScript("OnClick",function() T.SetTank(edit:GetText()); edit:ClearFocus() end)
end
function T.OnEvent(kind, text)
    if kind == "PLAYER_LOGIN" then
        KabuTestDB=KabuTestDB or {runs={}}
        KabuTestDB.runs=KabuTestDB.runs or {}
        T.run=KabuTestDB.runs[#KabuTestDB.runs]
        if T.run and not terminal[T.run.stage] then
            T.run.filling=false
            finish("INTERRUPTED","重新登录/载入插件；旧检查失效，不自动重发命令")
        end
        say("已加载。输入 /kbtest 打开；只操作本地测试服。")
    elseif kind == "CHAT_MSG_SYSTEM" or kind == "CHAT_MSG_RAID" or kind == "CHAT_MSG_RAID_LEADER" then
        T.Chat(text)
    elseif kind == "ZONE_CHANGED_NEW_AREA" and T.run then
        T.run.clearance, T.run.readyAck = nil,nil
        record("zone_changed","区域变化，清场与就位确认失效")
    end
end
SLASH_KABUTEST1="/kbtest"
SlashCmdList.KABUTEST=function(text)
    local cmd,arg=string.match(text or "","^(%S*)%s*(.-)$")
    local actions={new=T.New,check=T.Inspect,fill=T.Fill,cleared=T.Clearance,
        ready=T.Ready,pull=T.Pull,stop=T.Stop,status=T.RecruitStatus,report=reportWindow}
    if cmd == "tank" then T.SetTank(arg)
    elseif actions[cmd] then actions[cmd]()
    else T.UI() end
end
local driver=CreateFrame("Frame")
for _,e in ipairs({"PLAYER_LOGIN","CHAT_MSG_SYSTEM","CHAT_MSG_RAID","CHAT_MSG_RAID_LEADER","ZONE_CHANGED_NEW_AREA"}) do driver:RegisterEvent(e) end
-- Support both the 2.4 global script arguments and explicit callback arguments.
driver:SetScript("OnEvent",function(selfArg,eventArg,textArg) T.OnEvent(eventArg or event,textArg or arg1) end)
local elapsed=0
driver:SetScript("OnUpdate",function(selfArg,elapsedArg)
    elapsed=elapsed+(elapsedArg or arg1 or 0)
    if elapsed >= 1 then elapsed=0; T.Poll() end
end)
