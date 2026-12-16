"""gacha-daily-agent：Agent 驱动的《鸣潮》/《绝区零》日常与限时活动自动化。

两条驱动路线：
  1. 引擎路线（可选）：通过 MCP 驱动本机运行的开源引擎
       - ok-ww（鸣潮）          默认 http://127.0.0.1:8765/mcp（token 自动发现）
       - 绝区零一条龙（ZZZ OD） 默认 http://127.0.0.1:23001/mcp
  2. 自研 Eyes 路线（默认主力）：不依赖引擎任务，由 agent 自己「看 → 想 → 做」
       - see.py    截图（高权限 desk_daemon）+ 独立 OCR（ocr_daemon, ppocrv6）
       - guard.py  动作守卫：观察信封 / 动作后差分校验 / 用户接管检测 / 破坏性确认
       - wuwa_*.py 鸣潮索拉指南日常的状态机与解析
       - deskdive.py 可选 DeskDive stdio MCP 客户端（借鉴其围栏与校验设计）

只依赖 Python 标准库；OCR 与 PIL 来自本地引擎的虚拟环境。
"""

__version__ = "0.2.0"
