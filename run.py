"""PokéNexus 启动入口。

用法：
    python run.py                 启动图形界面
    python run.py --selftest      只跑数据校验与核心自检，不开界面
    python run.py --assets DIR    指定素材仓（PBE_assets）的目录；不给就自动查找，见 nexus/presentation/assets.py
"""

import argparse
import os
import sys

# 保证无论从哪个目录启动都能 import nexus
ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def selftest() -> int:
    """数据校验 + 随机数自检。返回退出码。"""
    from nexus.core.data.registry import DataRegistry
    from nexus.core.rng import Rng

    registry = DataRegistry.load()
    print("data ok: %d species, %d skills, %d cards, %d augments, %d fusions" % (
        len(registry.species), len(registry.skills), len(registry.cards),
        len(registry.augments), len(registry.fusions)))
    print("ruleset hash:", registry.ruleset_hash)
    rng = Rng(42)
    assert rng.next_u32() == 0xA15C02B7, "PCG32 参考向量不匹配"
    print("rng ok")
    return 0


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except Exception:
            pass
    parser = argparse.ArgumentParser(description="PokéNexus 宝可梦超融合战棋")
    parser.add_argument("--selftest", action="store_true", help="只做数据校验与自检")
    parser.add_argument("--assets", default=None, metavar="DIR",
                        help="素材仓（PBE_assets）的目录；不给就自动查找，也可以用环境变量 PBE_ASSETS")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()

    from nexus.presentation.app import run_gui
    return run_gui(args.assets)


if __name__ == "__main__":
    raise SystemExit(main())
