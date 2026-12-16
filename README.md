# gacha-daily-agent

Agent 驱动的《鸣潮》/《绝区零》日常与限时活动自动化编排层。

它自己不做图像识别，而是把两个成熟的开源游戏自动化引擎接在身后，向上提供一套 **agent 可直接调用的工具**（CLI + MCP）：

| 游戏 | 引擎 | 接口 |
|---|---|---|
| 鸣潮 Wuthering Waves | [ok-ww](https://github.com/ok-oldking/ok-wuthering-waves) v3.8.31（基于 ok-script） | MCP Streamable HTTP，默认 `127.0.0.1:8765/mcp`，token 自动发现 |
| 绝区零 Zenless Zone Zero | [ZenlessZoneZero-OneDragon](https://github.com/OneDragon-Anything/ZenlessZoneZero-OneDragon) v2.6.2（一条龙） | 内置后端 MCP，默认 `127.0.0.1:23001/mcp` |

编排层只依赖 Python 标准库，不修改上游引擎源码。

## 能做什么

- **日常/周常计划**：`gacha-agent plan` 生成今日计划（周一自动带周常），`gacha-agent run plan` 依次执行并记录到 `state/runs.json`，当日已完成项自动跳过。
- **单任务触发**：`gacha-agent run wuwa DailyTask`、`gacha-agent run wuwa GalGameTask`、`gacha-agent run zzz charge_plan`。
- **活动识别与映射**：`gacha-agent events wuwa --text "<活动页 OCR 文本>"` 识别活动名 → 匹配活动原型（模拟养成 / 棋盘解谜 / 限时委托 / 战斗挑战 / 签到 / 探索收集 / 终局挑战 / 商店兑换）→ 映射到引擎里已适配的任务（如 ok-ww 的 `GalGameTask`、`RahaiBlocksTask`）或给出 agent 交互方案。
- **机制知识库**：`gacha-agent knowledge [wuwa|zzz]` 输出任务说明、配置项、活动机制、引擎映射与 fallback，给 agent 做决策依据。
- **MCP 服务**：`python -m gacha_agent.mcp_server` 把上述能力以 10 个工具暴露给任意 MCP agent。
- **引擎生命周期**：`gacha-agent start ok-ww|zzz-od|all`、`gacha-agent stop ...`、`gacha-agent doctor`。

## 目录结构

```
gacha-daily-agent/
├── gacha_agent/
│   ├── cli.py           # 命令行入口 gacha-agent
│   ├── mcp_server.py    # stdio MCP 服务（10 个工具）
│   ├── mcp_client.py    # 纯标准库 Streamable HTTP MCP 客户端
│   ├── okww.py          # ok-ww 适配器（发现/启动/任务/run_code）
│   ├── okww_config.py   # 给 ok-ww 固定 zh_CN locale 的配置包装（注册简中活动任务）
│   ├── zzz.py           # 绝区零一条龙适配器（应用/配置/运行/离线 OCR）
│   ├── planner.py       # 日常计划 + 活动原型匹配
│   ├── runner.py        # 计划执行 + 状态落盘
│   ├── state.py         # 每日执行状态（幂等）
│   ├── config.py        # 配置与路径
│   └── knowledge/       # wuwa.json / zzz.json 机制知识库
├── scripts/install.ps1  # 一键部署两个引擎 + 环境
├── tests/               # 单元测试 + 联机只读集成测试
└── engines/             # 本地下载的上游引擎（不入库）
```

## 安装

前置：Windows 10/11、Python ≥3.10（只用标准库）、git、curl、[uv](https://github.com/astral-sh/uv)（仅 ZZZ 一条龙需要，用于建 `.venv`）。

```powershell
# 1. 下载并部署两个引擎（ok-ww 免安装包 + 一条龙源码包）
powershell -ExecutionPolicy Bypass -File scripts/install.ps1

# 2. 启动引擎 MCP 服务
python -m gacha_agent.cli start all

# 3. 体检
python -m gacha_agent.cli doctor
```

`scripts/install.ps1` 做的事：
1. 下载 ok-ww 最新免安装包到 `engines/_downloads/`，解压到 `engines/ok-ww/`；
2. 下载绝区零一条龙 Full 包，解压到 `engines/zzz-od/`；
3. 在一条龙目录执行 `uv sync --group dev` 建 `.venv`（含 MCP 后端依赖）。

> 游戏本体需自行安装并登录。ok-ww 以管理员权限启动游戏时需要在管理员终端运行本工具；绝区零一条龙同样需要游戏处于可操作画面。

## 使用

```powershell
# 看引擎是否在线、任务/应用清单
python -m gacha_agent.cli doctor

# 今日计划（不执行）
python -m gacha_agent.cli plan

# 执行今日计划（幂等；--force 强制重跑；--dry-run 只看）
python -m gacha_agent.cli run plan
python -m gacha_agent.cli run plan --games zzz --force

# 单任务
python -m gacha_agent.cli run wuwa DailyTask
python -m gacha_agent.cli run wuwa GalGameTask
python -m gacha_agent.cli run zzz charge_plan

# 活动页 OCR 文本 -> 活动类型与执行方案
python -m gacha_agent.cli events wuwa --text "第二索拉：未名之梦 模拟养成 限时奖励 0/14"
python -m gacha_agent.cli events zzz --file activity_ocr.txt

# 查看知识库 / 今日记录
python -m gacha_agent.cli knowledge wuwa
python -m gacha_agent.cli history
```

### 作为 MCP 服务接入 agent

在 DSH / Claude / Cursor 等 MCP 客户端里注册一个 stdio 服务：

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

工具列表：`gacha_status`、`gacha_plan`、`gacha_run_plan`、`gacha_run_task`、`gacha_tasks`、`gacha_knowledge`、`gacha_events`、`gacha_start_engine`、`gacha_stop`、`gacha_history`。

## 活动机制：怎么“融会贯通”

二游活动每版本换皮，但玩法骨架反复复用。编排层不硬编码单个活动，而是：

1. **活动页 OCR → 活动名/关键词**（`extract_event_names` / `classify_event_text`）；
2. **关键词 → 活动原型（archetype）**：每个原型记录机制说明、自动化方式、引擎任务映射、引擎未适配时的 fallback 交互方案；
3. **原型 → 执行**：
   - 引擎已适配（如 ok-ww 3.8 的 `GalGameTask` 第二索拉、`RahaiBlocksTask` 拉海洛方块）→ 直接生成可执行 Step；
   - 纯战斗类 → 交给引擎常驻的 `AutoCombatTask` / 自动战斗，agent 只管进出关卡与领奖；
   - 无引擎适配（探索收集、签到领取、活动商店）→ 输出 `manual` 项和 fallback 步骤，由 agent 用引擎的点击/OCR 工具（ok-ww `run_code`、ZZZ `analyze_screen`/`click_game`）交互；
   - 拉新/充值/不可逆操作 → 明确跳过。

活动版本更新后，通常只需更新 `gacha_agent/knowledge/*.json` 里的 `archetypes` 或任务映射，不改代码。

## 本机验证记录（2026-12-16）

- ok-ww v3.8.31：MCP 10 个工具可用；以 `zh_CN` 配置启动后注册 21 个任务，含简中活动任务 `GalGameTask`（第二索拉：未名之梦）与 `RahaiBlocksTask`（拉海洛方块·逆转）。通过 `run_code` 调用已注册任务时，需要游戏窗口在线，否则报 `Target device could not be started`（未开游戏时属预期）。
- 绝区零一条龙 v2.6.2：后端 28 个 MCP 工具可用，列出 20 个应用；`analyze_screen` 离线 OCR 对测试图正确识别中文文本（限时活动 / 每日签到 / 每日任务领取奖励）。
- `python -m unittest discover -s tests`：22 项通过（含 5 项联机只读集成测试）。

## 说明

- 上游引擎协议：ok-ww 为 AGPL-3.0，绝区零一条龙为 GPL-3.0；本仓库不包含它们的源码，仅在安装时从官方 Release 下载。
- 本工具通过模拟用户界面操作游戏，请遵守游戏用户协议并自行评估账号风险。
