"""gacha-daily-agent：Agent 驱动的《鸣潮》/《绝区零》日常与限时活动自动化编排层。

只依赖 Python 标准库；通过 MCP（Streamable HTTP）驱动本机运行的两个上游引擎：
  * ok-ww（鸣潮）              -> 默认 http://127.0.0.1:8765/mcp（token 来自 connection.json）
  * 绝区零一条龙（ZZZ OD）     -> 默认 http://127.0.0.1:23001/mcp
"""

__version__ = "0.1.0"
