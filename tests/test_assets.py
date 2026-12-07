"""素材从哪读：宝可梦的图（棋子、小图标）在素材仓 PBE_assets 里，这个游戏自己的图在本工程的 assets/ 下。

素材仓是这个仓库的子模块（``git submodule update --init resource/assets``），也可以用环境变量 ``PBE_ASSETS``
指定。没有素材仓时读它的那一组用例跳过并写明原因；其余的用例在任何检出里都跑。
"""

import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from PyQt5.QtGui import QImage, QImageReader, QPixmap

from nexus.presentation import assets as assets_module
from nexus.presentation.assets import OWN, AssetStore, find_assets
from tests import ui_helpers

ROOT = Path(__file__).resolve().parents[1]
SHARED = find_assets()                     # 素材仓的目录；没有检出时是 None
ELEMENTS = ("normal", "fire", "water", "electric", "grass", "ice", "fighting", "poison", "ground", "flying",
            "psychic", "bug", "rock", "ghost", "dragon", "dark", "steel", "fairy")

#: 一张 3 帧的动图，4×6，每一帧在 (1, 1) 上分别是红、绿、蓝，其余透明
TINY_GIF = (
    b'GIF89a\x04\x00\x06\x00\x81\x00\x00\x00\x00\x00\xff\x00\x00\x00\x00\x00\x00\x00'
    b'\x00!\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00!\xf9\x04\t'
    b'\n\x00\x00\x00,\x00\x00\x00\x00\x04\x00\x06\x00\x00\x08\x0c\x00\x01\x08\x14\x18`\xa0\xc1'
    b'\x83\x08\x03\x02\x00!\xf9\x04\t\n\x00\x00\x00,\x01\x00\x01\x00\x01\x00\x01\x00\x81\x00'
    b'\x00\x00\x00\xff\x00\x00\x00\x00\x00\x00\x00\x08\x04\x00\x03\x04\x04\x00!\xf9\x04\t\n\x00'
    b'\x00\x00,\x01\x00\x01\x00\x01\x00\x01\x00\x81\x00\x00\x00\x00\x00\xff\x00\x00\x00\x00\x00\x00'
    b'\x08\x04\x00\x03\x04\x04\x00;')


def setUpModule():
    ui_helpers.ensure_app()                  # 读图要有一个 QApplication（离屏）


def fake_assets(folder, icons=()):
    """一个长得像素材仓的目录：``pkm/pikachu.gif``（``TINY_GIF``）和 ``icon.zip``（里面的 ``icon/<名字>``）。
    ``icons``：(名字, 内容)。返回这个目录。"""
    shared = Path(folder)
    (shared / "pkm").mkdir(parents=True)
    (shared / "pkm" / "pikachu.gif").write_bytes(TINY_GIF)
    with zipfile.ZipFile(str(shared / "icon.zip"), "w") as archive:
        for name, content in icons:
            archive.writestr("icon/%s" % name, content)
    return shared


def no_assets_repository(test):
    """这一个用例里找不到素材仓（``find_assets`` 说没有）：只有本工程自己的图。"""
    patcher = patch.object(assets_module, "find_assets", return_value=None)
    patcher.start()
    test.addCleanup(patcher.stop)
    return test


class TestTheGamesOwnPictures(unittest.TestCase):
    """本工程 assets/ 下的图：18 张属性图、背景、程序图标。不依赖素材仓。"""

    def setUp(self):
        no_assets_repository(self)
        self.store = AssetStore()

    def test_every_picture_is_here(self):
        names = sorted(str(path.relative_to(OWN)) for path in OWN.rglob("*") if path.is_file())
        self.assertEqual([name for name in names if name.startswith("fx/")], sorted("fx/%s.png" % e for e in ELEMENTS))
        self.assertIn("ui/bg.png", names)
        self.assertIn("ui/app_icon.png", names)
        self.assertEqual(len(names), 20)

    def test_nothing_pokemon_is_kept_in_this_repository(self):
        """棋子和小图标只在素材仓里：这里没有它们的副本，也没有清单文件。"""
        names = [str(path.relative_to(OWN)) for path in OWN.rglob("*") if path.is_file()]
        self.assertFalse([name for name in names if name.startswith(("sprites/", "icons/"))], names)
        self.assertFalse([name for name in names if name.endswith(".json")], names)

    def test_the_type_pictures_load_scaled_and_by_any_case_of_the_name(self):
        fire = self.store.fx("fire", 48)
        self.assertIsNotNone(fire)
        self.assertEqual(max(fire.width(), fire.height()), 48)        # 32×32 的图等比放大到 48 以内
        self.assertIs(self.store.fx("Fire", 48), fire)               # 大小写不敏感；按 (名字, 尺寸) 缓存
        self.assertIsNone(self.store.fx("no-such-type", 48))
        normal = self.store.fx(None, 24)
        self.assertEqual(max(normal.width(), normal.height()), 24)

    def test_background_and_app_icon_load(self):
        self.assertIsNotNone(self.store.background())
        icon = self.store.app_icon()
        self.assertEqual((icon.width(), icon.height()), (256, 256))


class TestWithoutTheAssetsRepository(unittest.TestCase):
    """素材仓找不到（``find_assets`` 说没有，或者宿主指的目录不对）：没有图，但不出错。"""

    def test_nothing_is_found_and_nothing_crashes(self):
        with patch.object(assets_module, "find_assets", return_value=None):
            store = AssetStore()
        self.assertFalse(store.available)
        self.assertIsNone(store.shared)
        self.assertEqual(store.frames("pikachu", 40), [])
        self.assertIsNone(store.icon("pikachu", 48))
        self.assertEqual(store.frames("pikachu", 40), [])            # 查过一次的结果留着

    def test_a_folder_that_is_not_the_assets_repository_is_not_taken(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertIsNone(AssetStore(shared=folder).shared)
            self.assertIsNone(AssetStore(shared=Path(folder) / "missing").shared)

    def test_the_parent_of_the_assets_folder_is_understood_too(self):
        """宿主给 ``resource/``（素材仓的上一级）也认：里面有 ``assets/pkm``。"""
        with tempfile.TemporaryDirectory() as folder:
            fake_assets(Path(folder) / "resource" / "assets")
            self.assertEqual(AssetStore(shared=Path(folder) / "resource").shared, Path(folder) / "resource" / "assets")


class TestFramesAndIcons(unittest.TestCase):
    """读法本身，用一张很小的动图和一个小压缩包试：不依赖素材仓。"""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.shared = fake_assets(self.folder.name)

    def tearDown(self):
        self.folder.cleanup()

    def test_every_frame_of_the_gif_is_read_on_the_canvas_of_the_first(self):
        store = AssetStore(shared=self.shared)
        frames = store.frames("pikachu", 6)                                   # 原尺寸
        self.assertEqual([(frame.width(), frame.height()) for frame in frames], [(4, 6)] * 3)
        colours = [frame.toImage().pixelColor(1, 1).name() for frame in frames]
        self.assertEqual(colours, ["#ff0000", "#00ff00", "#0000ff"])
        self.assertEqual([(frame.width(), frame.height()) for frame in store.frames("pikachu", 12)], [(8, 12)] * 3)

    def test_frames_are_made_once_per_height(self):
        store = AssetStore(shared=self.shared)
        first = store.frames("pikachu", 12)
        self.assertIs(store.frames("pikachu", 12), first)
        small = store.frames("pikachu", 6)
        self.assertEqual([(frame.width(), frame.height()) for frame in small], [(4, 6)] * 3)
        self.assertIsNot(small, first)

    def test_an_unknown_species_has_no_frames(self):
        self.assertEqual(AssetStore(shared=self.shared).frames("missingno", 12), [])

    def test_an_icon_comes_out_of_the_zip_and_is_enlarged_by_whole_steps(self):
        source = QPixmap(str(OWN / "ui" / "bg.png"))                 # 任意一张真图当图标的内容
        small = self.shared / "one.png"
        source.scaled(9, 7).save(str(small))
        with zipfile.ZipFile(str(self.shared / "icon.zip"), "a") as archive:
            archive.writestr("icon/one.png", small.read_bytes())
        store = AssetStore(shared=self.shared)
        icon = store.icon("one", 48)
        self.assertEqual((icon.width(), icon.height()), (9 * 5, 7 * 5))       # 48 // 9 = 5 倍，还是整数倍
        self.assertIs(store.icon("one", 48), icon)
        self.assertIsNone(store.icon("two", 48))
        self.assertIsNone(AssetStore(shared=Path(self.folder.name) / "elsewhere").icon("one", 48))   # 指错了目录：压缩包也读不到


class TestWhereTheAssetsRepositoryIs(unittest.TestCase):
    """``find_assets``：环境变量说了算；没有它就从本工程（或给定的目录）往上找 ``resource/assets/pkm``。"""

    def test_the_variable_names_it_and_a_wrong_value_is_not_replaced_by_a_search(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ):
            good = fake_assets(Path(folder) / "anywhere")
            os.environ[assets_module.ENV] = str(good)
            self.assertEqual(find_assets(), good)
            os.environ[assets_module.ENV] = str(Path(folder) / "nothere")
            self.assertIsNone(find_assets())

    def test_found_by_walking_up_from_the_project(self):
        """独立运行时是自己挂的子模块；嵌在 Pokemon_Battle_Env 里时是它的那一个（本工程在它下一级目录里）。"""
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ):
            os.environ.pop(assets_module.ENV, None)
            root = Path(folder)
            fake_assets(root / "mine" / "resource" / "assets")                     # 独立运行：自己挂的子模块
            self.assertEqual(find_assets(root / "mine"), root / "mine" / "resource" / "assets")
            fake_assets(root / "env" / "resource" / "assets")                      # 所在的 Pokemon_Battle_Env 的那一个
            self.assertEqual(find_assets(root / "env" / "games" / "mine"), root / "env" / "resource" / "assets")
            self.assertEqual(find_assets(root / "env" / "mine"), root / "env" / "resource" / "assets")
            fake_assets(root / "env" / "games" / "mine" / "resource" / "assets")      # 自己也挂了（--recursive）：近的先用
            self.assertEqual(find_assets(root / "env" / "games" / "mine"),
                             root / "env" / "games" / "mine" / "resource" / "assets")

    def test_not_found_beyond_three_levels(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ):
            os.environ.pop(assets_module.ENV, None)
            root = Path(folder)
            fake_assets(root / "resource" / "assets")
            self.assertIsNone(find_assets(root / "a" / "b" / "c" / "d"))


@unittest.skipUnless(SHARED is not None,
                     "素材仓不可用：git submodule update --init resource/assets，或用 PBE_ASSETS 指定它的目录")
class TestFromTheAssetsRepository(unittest.TestCase):
    """真的素材仓：规则数据里的每个形态都有棋子和图标；几个形态的帧数钉着，素材换了会在这里报出来。"""

    @classmethod
    def setUpClass(cls):
        cls.store = AssetStore(shared=SHARED)
        raw = (ROOT / "nexus" / "core" / "data" / "json" / "species.json").read_text(encoding="utf-8")
        cls.species = [item["id"] for item in json.loads(raw)["species"]]

    def test_the_store_is_available_and_the_default_store_finds_the_same_place(self):
        self.assertTrue(self.store.available)
        self.assertEqual(AssetStore().shared, SHARED)

    def test_every_species_has_frames_and_an_icon(self):
        self.assertEqual(len(self.species), 31)
        for species in self.species:
            frames = self.store.frames(species, 40)
            self.assertTrue(frames, "%s 没有棋子" % species)
            self.assertTrue(all(frame.height() == 40 for frame in frames), species)
            self.assertIsNotNone(self.store.icon(species, 48), "%s 没有图标" % species)

    def test_known_values(self):
        pikachu = self.store.frames("pikachu", 60)
        self.assertEqual((len(pikachu), pikachu[0].width(), pikachu[0].height()), (33, 60, 60))
        self.assertEqual(len(self.store.frames("charizard", 70)), 47)

    def test_a_piece_is_the_gif_as_qt_decodes_it(self):
        """原尺寸取出来的每一帧就是 ``QImageReader`` 读出来的那一帧：中间没有别的加工。"""
        reader = QImageReader(str(Path(SHARED) / "pkm" / "pikachu.gif"))
        decoded = []
        while True:
            frame = reader.read()
            if frame.isNull():
                break
            decoded.append(frame.convertToFormat(QImage.Format_ARGB32_Premultiplied))
        shown = self.store.frames("pikachu", 60)
        self.assertEqual(len(shown), len(decoded))
        for piece, frame in zip(shown, decoded):
            self.assertEqual(piece.toImage().convertToFormat(QImage.Format_ARGB32_Premultiplied), frame)


if __name__ == "__main__":
    unittest.main()
