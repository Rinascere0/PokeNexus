"""素材管线：从素材库抽取本工程需要的图，生成 assets/。

只取需要的东西，不整包拷贝素材库：
- 31 个形态的正面动图 → 每个形态一张横向条带图 assets/sprites/<id>.png
- 对应的小图标                → assets/icons/<id>.png
- 18 个属性特效               → assets/fx/<element>.png
- 背景图、应用图标            → assets/ui/
- 清单                        → assets/manifest.json（帧数、每帧时长、尺寸）

用法：
    python tools/build_assets.py [--src 素材库resource目录] [--out assets目录] [--check]

--check：只校验 assets/ 与 species.json、manifest.json 是否一致，不写文件。
可重复运行，输出逐字节一致。
"""

import argparse
import json
import shutil
import sys
from pathlib import Path

from PIL import Image, ImageSequence

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DEFAULT_SRC = Path(r"D:\PythonProjects\Pokemon_Battle_Env\resource")
ELEMENTS = (
    "Normal Fire Water Electric Grass Ice Fighting Poison Ground Flying Psychic Bug Rock "
    "Ghost Dragon Dark Steel Fairy").split()


def _species_ids():
    raw = json.loads((ROOT / "nexus" / "core" / "data" / "json" / "species.json").read_text(encoding="utf-8"))
    return [item["id"] for item in raw["species"]]


def build_sprite(src: Path, out: Path, species_id: str) -> dict:
    """把一个 GIF 的全部帧拼成条带图，返回清单条目。"""
    frames = []
    durations = []
    with Image.open(str(src / "pkm" / (species_id + ".gif"))) as gif:      # 用完就关：不让文件句柄等到垃圾回收
        canvas = gif.size
        for frame in ImageSequence.Iterator(gif):
            rgba = frame.convert("RGBA")
            if rgba.size != canvas:
                padded = Image.new("RGBA", canvas, (0, 0, 0, 0))
                padded.paste(rgba, ((canvas[0] - rgba.size[0]) // 2, (canvas[1] - rgba.size[1]) // 2))
                rgba = padded
            frames.append(rgba)
            durations.append(int(frame.info.get("duration", 100)))
    width, height = canvas
    strip = Image.new("RGBA", (width * len(frames), height), (0, 0, 0, 0))
    for idx, rgba in enumerate(frames):
        strip.paste(rgba, (idx * width, 0))
    strip.save(str(out), format="PNG", optimize=False)
    return {
        "file": "sprites/%s.png" % species_id,
        "frame_w": width, "frame_h": height, "frames": len(frames),
        "durations_ms": durations, "total_ms": sum(durations),
    }


def build(src: Path, out: Path) -> dict:
    manifest = {"sprites": {}, "icons": {}, "fx": {}, "ui": {}}
    (out / "sprites").mkdir(parents=True, exist_ok=True)
    (out / "icons").mkdir(parents=True, exist_ok=True)
    (out / "fx").mkdir(parents=True, exist_ok=True)
    (out / "ui").mkdir(parents=True, exist_ok=True)
    for species_id in _species_ids():
        manifest["sprites"][species_id] = build_sprite(src, out / "sprites" / (species_id + ".png"), species_id)
        icon_src = src / "icon" / (species_id + ".png")
        icon_dst = out / "icons" / (species_id + ".png")
        shutil.copyfile(str(icon_src), str(icon_dst))
        with Image.open(str(icon_dst)) as icon:
            manifest["icons"][species_id] = {"file": "icons/%s.png" % species_id,
                                             "w": icon.size[0], "h": icon.size[1]}
    for element in ELEMENTS:
        folder = src / "fx" / "fx_assets" / element
        files = sorted(p for p in folder.iterdir() if p.suffix.lower() == ".png")
        if len(files) != 1:
            raise RuntimeError("属性 %s 的特效目录应恰有 1 个 PNG，实际 %d" % (element, len(files)))
        name = element.lower()
        shutil.copyfile(str(files[0]), str(out / "fx" / (name + ".png")))
        with Image.open(str(files[0])) as fx:
            manifest["fx"][name] = {"file": "fx/%s.png" % name, "w": fx.size[0], "h": fx.size[1]}
    shutil.copyfile(str(src / "bg.png"), str(out / "ui" / "bg.png"))
    with Image.open(str(src / "bg.png")) as bg:
        manifest["ui"]["bg"] = {"file": "ui/bg.png", "w": bg.size[0], "h": bg.size[1]}
    with Image.open(str(src / "avatar.png")) as avatar:
        icon = avatar.convert("RGBA").resize((256, 256), Image.LANCZOS)
    icon.save(str(out / "ui" / "app_icon.png"), format="PNG", optimize=False)
    manifest["ui"]["app_icon"] = {"file": "ui/app_icon.png", "w": 256, "h": 256}
    return manifest


def check(out: Path) -> int:
    """校验 assets/ 与 species.json、manifest.json 一致。返回问题数。"""
    problems = 0
    manifest_path = out / "manifest.json"
    if not manifest_path.exists():
        print("缺少 %s：请运行 python tools/build_assets.py" % manifest_path)
        return 1
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    wanted = _species_ids()
    if sorted(manifest["sprites"]) != sorted(wanted):
        problems += 1
        print("sprites 清单与 species.json 不一致")
    for key in ("sprites", "icons", "fx", "ui"):
        for name, entry in sorted(manifest[key].items()):
            path = out / entry["file"]
            if not path.exists():
                problems += 1
                print("缺少文件：%s" % entry["file"])
    for element in ELEMENTS:
        if element.lower() not in manifest["fx"]:
            problems += 1
            print("缺少属性特效：%s" % element)
    total = sum(entry["frames"] for entry in manifest["sprites"].values())
    print("assets ok: %d sprites (%d frames), %d icons, %d fx" % (
        len(manifest["sprites"]), total, len(manifest["icons"]), len(manifest["fx"])) if not problems
        else "assets 有 %d 处问题" % problems)
    return problems


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except Exception:
            pass
    parser = argparse.ArgumentParser(description="PokéNexus 素材管线")
    parser.add_argument("--src", type=Path, default=DEFAULT_SRC, help="素材库 resource 目录")
    parser.add_argument("--out", type=Path, default=ROOT / "assets", help="输出目录")
    parser.add_argument("--check", action="store_true", help="只校验不生成")
    args = parser.parse_args(argv)
    if args.check:
        return 1 if check(args.out) else 0
    if not args.src.is_dir():
        print("素材库不存在：%s" % args.src)
        return 1
    manifest = build(args.src, args.out)
    with open(str(args.out / "manifest.json"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(manifest, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
    return check(args.out)


if __name__ == "__main__":
    raise SystemExit(main())
