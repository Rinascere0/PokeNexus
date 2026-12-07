"""素材加载与缓存（设计 06 §7）：棋子的动图在运行时逐帧读出、拼成条带图，按当前格尺寸缩放一次并缓存；
小图标整数倍放大保持像素感；属性特效图等比缩放到需要的尺寸；背景和程序图标原样加载。缺项时返回空 / None，
界面照常工作，只是没有图。

素材分两处：
- **宝可梦的图**（棋子的正面动图、小图标）不在本工程里：它们在素材仓 PBE_assets，和 Pokemon_Battle_Env 共用
  同一个仓库（挂在那里的 ``resource/assets``）。本工程也把它挂成子模块（独立运行时用）；嵌在
  Pokemon_Battle_Env 里运行时用宿主的那一份，由宿主指定。动图在运行时逐帧读出，在内存里拼成条带图
  （``QImageReader``）；小图标从 ``icon.zip`` 里读。
- **这个游戏自己的图**（属性特效图 ``fx/``、背景和程序图标 ``ui/``）在本工程的 ``assets/`` 下。

素材仓的目录先看 ``AssetStore(shared=...)`` 给的，再看环境变量 ``PBE_ASSETS``，最后从这个工程的目录往上找
（``find_assets``）。
"""

import os
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PyQt5.QtCore import QRect, Qt
from PyQt5.QtGui import QImage, QImageReader, QPainter, QPixmap

#: 本工程的 assets/：这个游戏自己的图
OWN = Path(__file__).resolve().parents[2] / "assets"
#: 环境变量：素材仓的目录。自动查找找不到时用它指定
ENV = "PBE_ASSETS"
#: 往上找几层：本工程 → 上一级（Pokemon_Battle_Env 把本工程挂在它的下一级目录里时，它的 resource/assets 在再上一级）
LEVELS = 3


def _is_assets(folder: Path) -> bool:
    return (folder / "pkm").is_dir()


def find_assets(start: Optional[Path] = None) -> Optional[Path]:
    """素材仓（PBE_assets 的一次检出）的目录，找不到返回 ``None``。

    先看环境变量 ``PBE_ASSETS``；再从 ``start``（默认是本工程的根目录）起逐级往上，找 ``resource/assets/pkm``：
    自己挂的那个子模块（独立运行），或者所在的 Pokemon_Battle_Env 的那一个（嵌在它里面运行）。
    """
    told = os.environ.get(ENV)
    if told:                                     # 指定了就只认它：指错了是不该悄悄换一个的
        folder = Path(told)
        return folder if _is_assets(folder) else None
    here = Path(start).resolve() if start is not None else OWN.parent
    for _ in range(LEVELS):
        folder = here / "resource" / "assets"
        if _is_assets(folder):
            return folder
        here = here.parent
    return None


class AssetStore(object):
    FRAME_MS = 110          # 精灵每帧停留的毫秒数（动图自带的延迟只有 30ms / 40ms，原速太快看不清）

    def __init__(self, shared=None, own: Path = OWN) -> None:
        """``shared``：素材仓的目录（里面是 ``pkm/``、``icon.zip``……）；不给就 ``find_assets`` 找，找不到时
        ``self.shared`` 是 ``None``，没有棋子和图标。``own``：这个游戏自己的图的目录。"""
        self.shared = self._shared_folder(shared)
        self.own = Path(own)
        self._strips = {}  # type: Dict[str, Optional[QPixmap]]
        self._shapes = {}  # type: Dict[str, Tuple[int, int, int]]       # species_id -> (frame_w, frame_h, frames)
        self._frames = {}  # type: Dict[Tuple[str, int], List[QPixmap]]
        self._icons = {}  # type: Dict[Tuple[str, int], Optional[QPixmap]]
        self._archive = None  # type: Optional[zipfile.ZipFile]         # icon.zip，用到时才打开；None 是打不开
        self._fx = {}  # type: Dict[Tuple[str, int], Optional[QPixmap]]
        self._empty = QPixmap(1, 1)

    @staticmethod
    def _shared_folder(shared) -> Optional[Path]:
        if shared is None:
            return find_assets()
        folder = Path(shared)
        if not _is_assets(folder) and _is_assets(folder / "assets"):    # 给的是它上一级（resource/）也认
            folder = folder / "assets"
        return folder if _is_assets(folder) else None

    @property
    def available(self) -> bool:
        """素材仓在不在：棋子和小图标有没有图。"""
        return self.shared is not None

    # ---- 棋子 -------------------------------------------------------------------------------
    def frames(self, species_id: str, height: int) -> List[QPixmap]:
        """某个形态的逐帧精灵，统一缩放到 height 像素高。没有素材时返回空列表。"""
        height = max(1, int(height))
        key = (species_id, height)
        cached = self._frames.get(key)
        if cached is not None:
            return cached
        cached = []
        if species_id not in self._strips:
            self._strips[species_id] = self._read_strip(species_id)
        strip = self._strips[species_id]
        if strip is not None and not strip.isNull():
            width, source_height, count = self._shapes[species_id]
            scaled = strip.scaledToHeight(height, Qt.SmoothTransformation)
            frame_width = max(1, int(round(width * height / float(source_height))))
            for index in range(min(count, scaled.width() // frame_width)):
                cached.append(scaled.copy(QRect(index * frame_width, 0, frame_width, height)))
        self._frames[key] = cached
        return cached

    def _read_strip(self, species_id: str) -> Optional[QPixmap]:
        """把 ``pkm/<species_id>.gif`` 的每一帧并排拼成一张条带图。没有这个文件或解不出帧时返回 ``None``。"""
        if self.shared is None:
            return None
        path = self.shared / "pkm" / (species_id + ".gif")
        if not path.is_file():
            return None
        reader = QImageReader(str(path))
        frames = []
        while True:
            frame = reader.read()
            if frame.isNull():
                break
            frames.append(frame)
        if not frames:
            return None
        width, height = frames[0].width(), frames[0].height()
        strip = QImage(width * len(frames), height, QImage.Format_ARGB32_Premultiplied)
        strip.fill(Qt.transparent)
        painter = QPainter(strip)
        for index, frame in enumerate(frames):
            painter.drawImage(index * width, 0, frame)
        painter.end()
        self._shapes[species_id] = (width, height, len(frames))
        return QPixmap.fromImage(strip)

    # ---- 小图标 -----------------------------------------------------------------------------
    def icon(self, species_id: str, box: int) -> Optional[QPixmap]:
        """小图标（``icon.zip`` 里的 ``icon/<species_id>.png``）：整数倍放大到不超过 box×box。没有时返回 ``None``。"""
        box = max(8, int(box))
        key = (species_id, box)
        if key not in self._icons:
            pixmap = self._read_icon(species_id)
            if pixmap is not None and not pixmap.isNull():
                factor = max(1, box // max(pixmap.width(), pixmap.height()))
                pixmap = pixmap.scaled(pixmap.width() * factor, pixmap.height() * factor, Qt.KeepAspectRatio,
                                       Qt.FastTransformation)
            self._icons[key] = pixmap
        return self._icons[key]

    def _read_icon(self, species_id: str) -> Optional[QPixmap]:
        if self.shared is None:
            return None
        if self._archive is None:
            try:
                self._archive = zipfile.ZipFile(str(self.shared / "icon.zip"))
            except (OSError, zipfile.BadZipFile):
                return None
        try:
            data = self._archive.read("icon/%s.png" % species_id)
        except KeyError:
            return None
        pixmap = QPixmap()
        return pixmap if pixmap.loadFromData(data) else None

    # ---- 这个游戏自己的图 --------------------------------------------------------------------
    def fx(self, element: Optional[str], box: int) -> Optional[QPixmap]:
        """属性特效图，等比缩放到 box 以内。"""
        box = max(8, int(box))
        name = (element or "normal").lower()
        key = (name, box)
        if key not in self._fx:
            pixmap = self._load(self.own / "fx" / (name + ".png"))
            if pixmap is not None and not pixmap.isNull():
                pixmap = pixmap.scaled(box, box, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self._fx[key] = pixmap
        return self._fx[key]

    def app_icon(self) -> Optional[QPixmap]:
        return self._load(self.own / "ui" / "app_icon.png")

    def background(self) -> Optional[QPixmap]:
        return self._load(self.own / "ui" / "bg.png")

    @staticmethod
    def _load(path: Path) -> Optional[QPixmap]:
        if not path.is_file():
            return None
        pixmap = QPixmap(str(path))
        return None if pixmap.isNull() else pixmap
