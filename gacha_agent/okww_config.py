"""给 ok-ww 用的配置包装：在引擎自带 config 基础上把 locale 固定为 zh_CN。

ok-ww 无界面模式默认 locale 是 en_US，会过滤掉只支持简体中文的任务
（如「第二索拉：未名之梦」GalGameTask、「拉海洛方块·逆转」RahaiBlocksTask、
「培养目标」CultivationTask）。以 `-c gacha_agent.okww_config:config` 启动即可全部注册。

注意：本模块只在 ok-ww 的 working 目录作为 cwd 时被导入（`from config import config`
解析到的是 ok-ww 自己的 config.py）。
"""

from config import config as _base  # type: ignore[import-not-found]

config = dict(_base)
config["locale"] = "zh_CN"
