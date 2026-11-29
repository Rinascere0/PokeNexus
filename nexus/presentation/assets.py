"""素材加载与缓存（设计 06 §7）：条带图按当前格尺寸缩放一次并缓存；小图标整数倍放大保持像素感；
属性特效图与背景图原样加载。``assets/`` 缺失或缺项时返回空 / None，界面照常工作，只是没有图。
"""

import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PyQt5.QtCore import QRect, Qt
from PyQt5.QtGui import QPixmap

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "assets"


class AssetStore(object):
    FRAME_MS = 110          # 精灵每帧停留的毫秒数（条带图里 GIF 的延迟帧只有 30ms，原速太快看不清）

    def __init__(self, folder: Path = ASSETS) -> None:
        self.folder = Path(folder)
        self.manifest = {}  # type: Dict[str, Dict[str, dict]]
        manifest = self.folder / "manifest.json"
        if manifest.is_file():
            try:
                self.manifest = json.loads(manifest.read_text(encoding="utf-8"))
            except ValueError:
                self.manifest = {}
        self._strips = {}  # type: Dict[str, QPixmap]
        self._frames = {}  # type: Dict[Tuple[str, int], List[QPixmap]]
        self._icons = {}  # type: Dict[Tuple[str, int], Optional[QPixmap]]
        self._fx = {}  # type: Dict[Tuple[str, int], Optional[QPixmap]]
        self._empty = QPixmap(1, 1)

    @property
    def available(self) -> bool:
        return bool(self.manifest.get("sprites"))

    def path(self, relative: str) -> Path:
        return self.folder / relative

    def app_icon(self) -> Optional[QPixmap]:
        return self._load(self.manifest.get("ui", {}).get("app_icon", {}).get("file"))

    def background(self) -> Optional[QPixmap]:
        return self._load(self.manifest.get("ui", {}).get("bg", {}).get("file"))

    def frames(self, species_id: str, height: int) -> List[QPixmap]:
        """某个形态的逐帧精灵，统一缩放到 height 像素高。没有素材时返回空列表。"""
        height = max(1, int(height))
        key = (species_id, height)
        cached = self._frames.get(key)
        if cached is not None:
            return cached
        entry = self.manifest.get("sprites", {}).get(species_id)
        cached = []
        if entry is not None:
            strip = self._strips.get(species_id)
            if strip is None:
                strip = self._load(entry["file"]) or self._empty
                self._strips[species_id] = strip
            if not strip.isNull():
                width, source_height = int(entry["frame_w"]), int(entry["frame_h"])
                scaled = strip.scaledToHeight(height, Qt.SmoothTransformation)
                frame_width = max(1, int(round(width * height / float(source_height))))
                for index in range(min(int(entry["frames"]), scaled.width() // frame_width)):
                    cached.append(scaled.copy(QRect(index * frame_width, 0, frame_width, height)))
        self._frames[key] = cached
        return cached

    def icon(self, species_id: str, box: int) -> Optional[QPixmap]:
        """小图标：整数倍放大到不超过 box×box。"""
        box = max(8, int(box))
        key = (species_id, box)
        if key not in self._icons:
            entry = self.manifest.get("icons", {}).get(species_id)
            pixmap = self._load(entry["file"]) if entry else None
            if pixmap is not None and not pixmap.isNull():
                factor = max(1, box // max(pixmap.width(), pixmap.height()))
                pixmap = pixmap.scaled(pixmap.width() * factor, pixmap.height() * factor, Qt.KeepAspectRatio,
                                       Qt.FastTransformation)
            self._icons[key] = pixmap
        return self._icons[key]

    def fx(self, element: Optional[str], box: int) -> Optional[QPixmap]:
        """属性特效图，等比缩放到 box 以内。"""
        box = max(8, int(box))
        key = (element or "normal", box)
        if key not in self._fx:
            entry = self.manifest.get("fx", {}).get(element or "normal")
            pixmap = self._load(entry["file"]) if entry else None
            if pixmap is not None and not pixmap.isNull():
                pixmap = pixmap.scaled(box, box, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self._fx[key] = pixmap
        return self._fx[key]

    def _load(self, relative: Optional[str]) -> Optional[QPixmap]:
        if not relative:
            return None
        path = self.folder / relative
        if not path.is_file():
            return None
        pixmap = QPixmap(str(path))
        return pixmap
