# gacha-daily-agent — agent 使用说明

这是一个本地编排层，负责驱动《鸣潮》（ok-ww）和《绝区零》（绝区零一条龙）的日常与活动自动化。
你（agent）通过 CLI 或 MCP 调用它，不需要自己截图点游戏，除非遇到引擎未适配的活动。

## 快速判断

1. `python -m gacha_agent.cli doctor` — 两个引擎是否在线、注册了哪些任务/应用。
2. 引擎不在线 → `python -m gacha_agent.cli start all`，再 doctor。
3. `python -m gacha_agent.cli plan` — 看今日计划（周一含周常）。
4. 用户确认执行后：`python -m gacha_agent.cli run plan`（幂等，当天已完成会跳过）。
5. 单任务：`run wuwa <任务名或任务ID>` / `run zzz <app_id>`。

## 活动处理流程

1. 拿到活动页文本（玩家口述、截图 OCR、或 ZZZ 的 `analyze_screen`）。
2. `python -m gacha_agent.cli events <wuwa|zzz> --text "<文本>"`。
3. 输出里的 `steps` 是引擎已适配、可直接跑的任务；`manual` 是引擎未适配的活动，按其中 `fallback` 字段的说明用引擎的点击/OCR 工具交互（ok-ww 用 MCP `run_code`；ZZZ 用 `analyze_screen` / `click_game` / `key_tap`）。
4. 新活动反复出现同一玩法时，把原型/映射补进 `gacha_agent/knowledge/<game>.json`，不要写死在代码里。

## 约定

- 默认不执行消耗/不可逆操作：声骸强化/合成/改属性、驱动盘拆解、活动商店兑换、充值/邀请类活动。
- 每次执行结果写入 `state/runs.json`，可用 `history` 查。
- ok-ww 由 `gacha_agent.okww_config` 包装配置启动，locale 固定 `zh_CN`，以注册简中活动任务。
- 需要操作由管理员启动的游戏时，ok-ww 服务本身也必须是管理员权限（`scripts/start_okww_elevated.py` 以 RunAs 拉起）。
- 活动长流程（如 3.8「第二索拉：未名之梦」）在跑之前先 `python -m gacha_agent.cli patch ok-ww` 检查本地补丁，
  有 `pending` 就 `--apply` 并 `reload_tasks` 再跑；补丁定义在 `gacha_agent/okww_patches.py`。
- 活动长流程每轮结束后核对「限时奖励 x/14」「常驻奖励 x/15」，用户目标通常是把含星声的限时奖励拿满。
- 测试：`python -m unittest discover -s tests -v`（引擎不在线时联机测试自动跳过）。
