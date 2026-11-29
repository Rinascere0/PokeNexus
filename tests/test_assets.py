"""任务 0.6：素材管线。assets/ 已生成并纳入版本管理，这里校验它与数据一致且可复现。"""

import importlib.util
import json
import os
import shutil
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")
TOOL = os.path.join(ROOT, "tools", "build_assets.py")
SPECIES_JSON = os.path.join(ROOT, "nexus", "core", "data", "json", "species.json")


def _read(path, mode="rb"):
    with open(path, mode, **({} if "b" in mode else {"encoding": "utf-8"})) as stream:
        return stream.read()


def _load_tool():
    spec = importlib.util.spec_from_file_location("build_assets", TOOL)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)  # type: ignore[attr-defined]
    return module


class TestAssets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = json.loads(_read(os.path.join(ASSETS, "manifest.json"), "r"))

    def test_manifest_matches_species_data(self):
        wanted = sorted(item["id"] for item in json.loads(_read(SPECIES_JSON, "r"))["species"])
        self.assertEqual(sorted(self.manifest["sprites"]), wanted)
        self.assertEqual(sorted(self.manifest["icons"]), wanted)
        self.assertEqual(len(wanted), 31)

    def test_every_listed_file_exists(self):
        for group in ("sprites", "icons", "fx", "ui"):
            for name, entry in self.manifest[group].items():
                self.assertTrue(os.path.exists(os.path.join(ASSETS, entry["file"])), entry["file"])

    def test_all_18_elements_have_fx(self):
        self.assertEqual(len(self.manifest["fx"]), 18)
        for element in ("normal", "fire", "water", "electric", "grass", "ice", "fighting", "poison",
                        "ground", "flying", "psychic", "bug", "rock", "ghost", "dragon", "dark",
                        "steel", "fairy"):
            self.assertIn(element, self.manifest["fx"])

    def test_sprite_entries_are_sane(self):
        for sid, entry in self.manifest["sprites"].items():
            self.assertEqual(len(entry["durations_ms"]), entry["frames"], sid)
            self.assertGreaterEqual(entry["frames"], 1, sid)
            self.assertGreater(entry["frame_w"], 0)
            self.assertGreater(entry["frame_h"], 0)
            self.assertEqual(entry["total_ms"], sum(entry["durations_ms"]), sid)

    def test_strip_dimensions_match_manifest(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("需要 Pillow")
        for sid in ("pikachu", "snorlax", "charizard", "ralts"):
            entry = self.manifest["sprites"][sid]
            with Image.open(os.path.join(ASSETS, entry["file"])) as im:
                self.assertEqual(im.size, (entry["frame_w"] * entry["frames"], entry["frame_h"]), sid)

    def test_known_sprite_values(self):
        pikachu = self.manifest["sprites"]["pikachu"]
        self.assertEqual((pikachu["frame_w"], pikachu["frame_h"], pikachu["frames"]), (60, 60, 33))
        self.assertEqual(self.manifest["sprites"]["charizard"]["frames"], 47)
        self.assertEqual(self.manifest["ui"]["app_icon"]["w"], 256)

    def test_check_mode_passes(self):
        module = _load_tool()
        self.assertEqual(module.check(module.Path(ASSETS)), 0)

    def test_build_is_reproducible_when_source_available(self):
        module = _load_tool()
        if not module.DEFAULT_SRC.is_dir():
            self.skipTest("素材库不可用：%s" % module.DEFAULT_SRC)
        tmp = tempfile.mkdtemp(prefix="pokenexus_assets_")
        try:
            out = module.Path(tmp) / "assets"
            built = module.build(module.DEFAULT_SRC, out)
            self.assertEqual(built, self.manifest, "重复构建的清单应与已提交的清单一致")
            for sid, entry in built["sprites"].items():
                fresh = _read(str(out / entry["file"]))
                committed = _read(os.path.join(ASSETS, entry["file"]))
                self.assertEqual(fresh, committed, "条带图应逐字节一致：%s" % sid)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
