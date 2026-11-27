"""规则核心：纯 Python，不依赖 Qt。

子包：
- ``core.data``      数据定义与注册表（JSON 在 ``core/data/json``）
- ``core.systems``   规则子系统（纯函数或以 state 为首参的小类）
- ``core.engine``    引擎：建局、校验、费用、执行、轮次、投影、序列化

``tests/test_isolation.py`` 用 AST 扫描强制本包不引用 PyQt5 / random / time。
"""
