"""运行期目录：这个游戏写下的东西都在一个目录之下。

- ``saves/``：存档。界面设置 ``saves/settings.json`` 也在这里
- ``replays/``：回放

独立运行时这个目录就是工程根目录（``DEFAULT``，不进版本管理）。嵌在别的程序里运行时（比如
Pokemon_Battle_Env 的大厅），宿主指定一个目录：不往这个工程的检出里写东西。
"""

from pathlib import Path


class Dirs(object):
    """一个运行期目录之下的三样。"""

    __slots__ = ("root", "saves", "replays", "settings")

    def __init__(self, root) -> None:
        self.root = Path(root)
        self.saves = self.root / "saves"
        self.replays = self.root / "replays"
        self.settings = self.saves / "settings.json"


#: 独立运行时的默认：工程根目录，与从哪个工作目录启动无关
ROOT = Path(__file__).resolve().parents[2]
DEFAULT = Dirs(ROOT)
