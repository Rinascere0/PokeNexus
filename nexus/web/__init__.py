"""浏览器端界面：一个只用标准库的 HTTP 服务把引擎与投影搬给页面。

服务端复用桌面版的全部非 Qt 层（``app.match_controller``、``presentation.view_model``、
``battle_text``、``targeting``、``result_text``），页面只负责把投影画出来、把点击翻译成
"引擎给出的合法命令之一"。规则计算一概不在前端。
"""
