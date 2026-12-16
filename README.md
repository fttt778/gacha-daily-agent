# gacha-daily-agent

Agent 驱动的《鸣潮》/《绝区零》日常与限时活动自动化。

它不再只是给现成脚本套壳，而是让 agent 自己完成「看 → 想 → 做」的闭环：高权限截屏 + 独立中文 OCR 理解画面，状态机决策，真实键鼠输入，动作前后差分校验。开源引擎（ok-ww / 绝区零一条龙）作为可选加速器保留，用来处理复杂的战斗与刷本流程。

## 架构

```
                     ┌─────────────────────────────────────────────┐
   agent (MCP/CLI) ──▶ gacha_agent                                 │
                     │  ├─ see.py       截图 + OCR（看）            │
                     │  ├─ guard.py     信封/校验/接管/破坏性闸门   │
                     │  ├─ wuwa_guide.py  鸣潮界面识别与导航        │
                     │  ├─ wuwa_daily.py  鸣潮日常状态机            │
                     │  ├─ deskdive.py  可选 DeskDive stdio MCP     │
                     │  ├─ planner/runner/knowledge  活动识别与编排 │
                     │  └─ okww.py / zzz.py  引擎适配器（可选）     │
                     └───────┬───────────────────────┬─────────────┘
                             ▼                       ▼
              desk_daemon.py (管理员)      ocr_daemon.py (ppocrv6)
              真实键鼠 + 截屏              onnxocr 中文识别
              127.0.0.1:18765              127.0.0.1:18766
```

### 为什么需要高权限守护进程

游戏由 WeGame / 米哈游启动器以管理员权限拉起（高完整性级别），普通权限进程发出的 `PostMessage` / `SendInput` 会被 Windows UIPI 丢弃。实测 ok-ww 普通权限运行时日志里出现 92 次 `PostMessage ... 拒绝访问`，任务在跑但画面纹丝不动。因此本项目的输入与截图统一走以管理员权限运行的 `desk_daemon.py`（由 `gacha_agent.desk.ensure_daemon()` 自动拉起）。

### 看（Eyes）

- **截图**：`desk_daemon` 用 `ImageGrab` 抓全屏（2560x1440 约 0.1s）。
- **OCR**：`ocr_daemon.py` 复用绝区零一条龙 venv 里的 onnxocr（ppocrv6，CPU，2560x1440 约 0.5s），返回文字 + 坐标框。独立进程，模型只加载一次。
- **状态识别**：`wuwa_guide.classify()` 根据 OCR 文本判断当前画面（大世界 / 终端主菜单 / 索拉指南活跃度 / 周度游历 / 活动页 / 获得弹窗）。

### 做（ActionGuard）

吸收 [DeskDive](https://github.com/lymvista/DeskDive) 的四个设计（其客户端在 `gacha_agent/deskdive.py`，可选）：

1. **观察信封**：每次 `observe()` 生成 `observation_id`，动作必须带上它，用过即作废，过期信封被拒绝。
2. **动作后校验**：动作前后各截一帧，缩成 64x36 灰度指纹做差分，给出 `changed / unchanged / uncertain`。
3. **用户接管检测**：每次动作前检查鼠标是否被真人移走（超过 deadband），是则暂停并拒绝后续动作。
4. **破坏性闸门**：带「购买/兑换/分解/强化/合成/消耗/充值」等关键词的动作必须显式 `confirm=True` 才执行。

## 本机实测记录（2026-12-16，2560x1440）

| 项目 | 结果 |
|---|---|
| ok-ww v3.8.31 MCP | 10 工具可用；`zh_CN` 包装后注册 21 个任务（含简中活动任务） |
| 绝区零一条龙 v2.6.2 后端 | 28 个 MCP 工具，20 个应用；离线 OCR 可用 |
| 自研 Eyes：截图 + OCR | 鸣潮大世界/终端/索拉指南文字全部正确识别（见下文流程） |
| 自研 WuwaGuide | F2 打开索拉指南、识别「活跃行迹」、解析任务行与活跃度数字（20）、点击「领取」、点 20 分宝箱并关闭「获得」弹窗、ESC 回大世界 |
| 自研 WuwaDaily | 端到端 16s：解析 5 条任务行 → 领取 → 返回大世界 |
| ActionGuard | 过期信封拒绝、破坏性拒绝、F2/ESC 差分校验 changed 0.94、DeskDive 客户端 6 工具可用 |
| DeskDive v0.1.1 | `doctor --json` 抓屏/输入/显示器全部 ok；普通权限能观察鸣潮窗口，但按键进不了高权限游戏（UIPI），需以管理员运行 |
| ok-ww 3.8 GalGame | 打上 8 处本地补丁后，从活动首页「继续旅程」跑到 12/03 结局；限时奖励 14/14 拿满（星声），常驻 12/15 |
| 单元测试 | 33 项通过（5 项联机测试在引擎未运行时跳过） |

**未完成的部分**：鸣潮日常里的刷本项（消耗结晶波片、梦魇聚落、击败怒涛级敌人）还需要战斗/副本导航，目前只做了「读活跃度 + 领奖励 + 宝箱」；绝区零一侧还没接入自研 Eyes 流程。复杂战斗建议继续交给 ok-ww 的 AutoCombat 触发任务。

## 使用

前置：Windows、Python ≥3.10（编排层只用标准库）、已部署引擎（`scripts/install.ps1` 或手动）。PIL 与 OCR 模型来自本地引擎目录。

```powershell
# 自研 Eyes：看（截图+OCR，输出文字与坐标）
python -m gacha_agent.cli see --focus 鸣潮

# 自研 Eyes：做（高权限键鼠）
python -m gacha_agent.cli click --text 活动 --focus 鸣潮
python -m gacha_agent.cli key esc --focus 鸣潮 --after 1.5

# 鸣潮日常（自研流程）：读活跃度 → 领奖励 → 宝箱 → 回大世界
python -m gacha_agent.cli wuwa-daily
python -m gacha_agent.cli wuwa-state
```

### MCP 服务（14 个工具）

```json
{
  "mcpServers": {
    "gacha-daily-agent": {
      "command": "python",
      "args": ["-m", "gacha_agent.mcp_server"],
      "cwd": "D:/aaa/bbb/gacha-daily-agent"
    }
  }
}
```

- 自研：`gacha_see`、`gacha_do`、`gacha_wuwa_daily`、`gacha_guard`
- 编排：`gacha_status`、`gacha_plan`、`gacha_run_plan`、`gacha_run_task`、`gacha_tasks`、`gacha_knowledge`、`gacha_events`、`gacha_start_engine`、`gacha_stop`、`gacha_history`

agent 的典型循环：`gacha_see` 拿 `observation_id` 和文字坐标 → 决策 → `gacha_do` 带 `observation_id` 执行 → 看返回的 verdict → 再次 `gacha_see`。

### 引擎路线（可选）

```powershell
python -m gacha_agent.cli start all
python -m gacha_agent.cli doctor
python -m gacha_agent.cli plan
python -m gacha_agent.cli run plan
```

注意：ok-ww 任务要操作由管理员启动的游戏时，ok-ww 进程本身也必须是管理员权限（`scripts/start_okww_elevated.py` 用于以高权限启动它）。

### 活动长流程：3.8「第二索拉：未名之梦」（GalGame）

这是目前跑通过的最长活动流程，走 ok-ww 的 `GalGameTask`：

```powershell
python -m gacha_agent.cli patch ok-ww            # 只读检查 8 处本地补丁的状态
python -m gacha_agent.cli patch ok-ww --apply    # 幂等写入；首次会把原文件备份为 GalGameTask.py.bak
python -m gacha_agent.cli run wuwa GalGameTask   # 从活动首页或当前旅程开始，跑到结局并领奖
```

本机实测 ok-ww v3.8.31 原版会在以下界面停下，补丁定义在 `gacha_agent/okww_patches.py`：

- 属性提升弹窗被「倍速播放」分支吞掉 → 优先点「确定」
- 属性检定需要先点选项看成功率、再点一次确认、最后点「完成」
- 学院手册 / 学生证页面不被识别 → 能领奖并关闭
- 地图红点误匹配左下角属性面板（人气/知识等）→ 跳过该区域
- OCR 把「特别委托」识别成繁体「特別委托」→ 两种都认
- 日程页右下角按钮文字是活动名而不是「外出」→ 同样点进去

跑完一轮后看日志里的 `奖励进度 {'限时奖励': '14/14', '常驻奖励': '12/15'}`；含星声的限时奖励 14/14 即目标达成。剩余常驻项为「最终考察」「卡提希娅相伴结局」「长离相伴结局」，不含星声。

## 活动识别

`gacha_agent/knowledge/*.json` 保存两个游戏的任务说明、配置项、活动原型（机制、引擎映射、fallback）。`gacha-agent events <game> --text "<活动页 OCR 文本>"` 会识别活动名并映射到引擎任务或给出 agent 交互方案。新活动出现时只更新知识库，不改代码。

## 目录结构

```
gacha-daily-agent/
├── gacha_agent/
│   ├── cli.py            # 命令行入口
│   ├── mcp_server.py     # stdio MCP 服务（14 个工具）
│   ├── see.py            # 看：OcrClient + Eyes 门面
│   ├── desk.py           # 高权限 desk_daemon 客户端
│   ├── winput.py         # Win32 键鼠/窗口原语（ctypes）
│   ├── guard.py          # ActionGuard：信封/差分/接管/破坏性闸门
│   ├── deskdive.py       # 可选 DeskDive stdio MCP 客户端
│   ├── wuwa_guide.py     # 鸣潮界面识别与导航
│   ├── wuwa_daily.py     # 鸣潮日常状态机
│   ├── okww_patches.py   # ok-ww GalGameTask 本地补丁（幂等、可检查）
│   ├── mcp_client.py     # Streamable HTTP MCP 客户端
│   ├── okww.py / zzz.py  # 引擎适配器（可选）
│   ├── planner.py / runner.py / state.py / config.py
│   └── knowledge/        # wuwa.json / zzz.json
├── scripts/
│   ├── desk_daemon.py    # 管理员权限键鼠/窗口/截图 HTTP 守护
│   ├── ocr_daemon.py     # 独立 OCR HTTP 守护（ppocrv6）
│   ├── win_input.py      # 早期高权限输入脚本
│   ├── start_okww_elevated.py
│   └── install.ps1
└── tests/
```

## 说明

- 上游引擎协议：ok-ww AGPL-3.0，绝区零一条龙 GPL-3.0；本仓库不包含它们的源码，安装时从官方 Release 下载。
- 本工具通过模拟用户界面操作游戏，请遵守游戏用户协议并自行评估账号风险。
