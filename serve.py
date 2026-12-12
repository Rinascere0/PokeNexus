"""网页版的入口：``python serve.py``，然后浏览器打开提示的地址。

与桌面版 ``python run.py`` 并列的另一条入口。同一套规则引擎与投影，页面只负责画与点；
素材（棋子动图、小图标）从素材仓原样递给浏览器解码。参数见 ``--help``。
"""

import sys

from nexus.web.server import main

if __name__ == "__main__":
    sys.exit(main())
