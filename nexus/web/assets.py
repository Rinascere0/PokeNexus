"""网页端的素材：把素材仓里的图原样递给浏览器，让浏览器自己去解码。

桌面版用 Qt 读 ``pkm/<species_id>.gif``（棋子动图）和 ``icon.zip``（小图标）；网页版不把 Qt 拉进
服务器进程，也不引入 Pillow——这里只按 species_id 找到文件、把原始字节连同 MIME 递出去，
GIF 的动画和 PNG 的解码都由浏览器完成。species_id 必须在规则数据的图鉴里：一是路径校验，
二是 ``..`` 之类的路径进不来。素材仓找不到时图就没有（页面退化为色块与文字），不报错。

素材仓的目录查找与 ``presentation.assets.find_assets`` 同一套规则（环境变量 ``PBE_ASSETS``，
再从工程根往上找 ``resource/assets/pkm``）；那份文件为了不依赖 Qt，这里另写了一份查找。
"""

import os
import zipfile
from pathlib import Path
from typing import Optional

#: 本工程的 assets/（这个游戏自己的图，网页端暂未用到；列出只为说明查找顺序）
OWN = Path(__file__).resolve().parents[2]
ENV = "PBE_ASSETS"
LEVELS = 3


def _is_assets(folder: Path) -> bool:
    return (folder / "pkm").is_dir()


def find_assets() -> Optional[Path]:
    """素材仓（PBE_assets 的一次检出）的目录；找不到返回 ``None``。"""
    told = os.environ.get(ENV)
    if told:
        folder = Path(told)
        return folder if _is_assets(folder) else None
    here = OWN
    for _level in range(LEVELS):
        folder = here / "resource" / "assets"
        if _is_assets(folder):
            return folder
        here = here.parent
    return None


class WebAssets(object):
    """按 species_id 取图。``pieces``：棋子动图（``pkm/<id>.gif``）；``icons``：小图标（icon.zip）。"""

    def __init__(self, species_ids, folder: Optional[Path] = None) -> None:
        self.folder = folder if folder is not None else find_assets()
        self.allowed = set(species_ids)
        self._archive = None  # type: Optional[zipfile.ZipFile]

    @property
    def available(self) -> bool:
        return self.folder is not None

    def piece(self, species_id: str) -> Optional[tuple]:
        """棋子动图的 (字节, MIME)。名字不在图鉴里、或素材仓里没有这个文件时返回 ``None``。"""
        return self._file("pkm", species_id, ".gif", "image/gif")

    def icon(self, species_id: str) -> Optional[tuple]:
        """小图标的 (字节, MIME)：icon.zip 里的 ``icon/<id>.png``（名字里的 ``-`` 在 zip 里被去掉了）。"""
        if species_id not in self.allowed or self.folder is None:
            return None
        if self._archive is None:
            try:
                self._archive = zipfile.ZipFile(str(self.folder / "icon.zip"))
            except OSError:
                return None
        for name in (species_id, species_id.replace("-", "")):
            try:
                data = self._archive.read("icon/%s.png" % name)
                return data, "image/png"
            except KeyError:
                continue
        return None

    def _file(self, sub: str, species_id: str, suffix: str, mime: str) -> Optional[tuple]:
        if species_id not in self.allowed or self.folder is None:
            return None
        path = self.folder / sub / (species_id + suffix)
        if not path.is_file():
            return None
        try:
            return path.read_bytes(), mime
        except OSError:
            return None
