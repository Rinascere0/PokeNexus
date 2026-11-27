"""PokéNexus · 宝可梦超融合战棋。

分层：
- ``nexus.core``        纯 Python 规则核心（禁止依赖 Qt）
- ``nexus.app``         对局控制器、存档、回放
- ``nexus.ai``          规则 AI（只看 PlayerView）
- ``nexus.presentation`` PyQt5 界面
"""

__version__ = "0.1.0"
SCHEMA_VERSION = 1
