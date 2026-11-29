"""PokéNexus · 宝可梦超融合战棋。

分层：
- ``nexus.core``        纯 Python 规则核心（禁止依赖 Qt）
- ``nexus.app``         对局控制器、存档、回放
- ``nexus.ai``          规则 AI（只看 PlayerView）
- ``nexus.presentation`` PyQt5 界面
"""

__version__ = "0.4.0"      # 里程碑版本：M4 可玩（界面、热座、规则 AI、存档与回放）。存档 / 回放的兼容性看 SCHEMA_VERSION 与 rulesetHash，不看它
SCHEMA_VERSION = 1
