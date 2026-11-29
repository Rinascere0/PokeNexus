"""命令行回放 / 存档校验（无界面）。

用法：
    python tools/replay_cli.py <回放文件>                 重新开局、逐条重放并比对哈希
    python tools/replay_cli.py <回放文件> --step 20       另外打印走到第 20 条命令时的局面摘要
    python tools/replay_cli.py <回放文件> --spectate      另外打印全知视角的终局（只对已结束的对局开放）
    python tools/replay_cli.py --save <存档文件>          校验存档：版本、规则集、不变量、哈希链

退出码：0 = 校验通过；1 = 文件有问题（原因打印在stdout）。
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from nexus.app import replay_service, save_service  # noqa: E402
from nexus.core.constants import tile_name  # noqa: E402
from nexus.core.data.registry import DataRegistry  # noqa: E402


def describe_view(view) -> None:
    print("  第 %d 轮 · 阶段 %s · 先手 %d · 行动方 %d" % (view["meta"]["round"], view["meta"]["phase"],
                                                   view["meta"]["priority_player"], view["meta"]["active_player"]))
    for player in (0, 1):
        if "players" in view:
            you = view["players"][player]
            print("  玩家 %d：AP %d · 手牌 %d · 碎片 %d · CP %d · 强化 %d" % (
                player, you["ap"], len(you["hand"]), you["fragments"], you["cp"], len(you["augments"])))
        else:
            side = view["you"] if player == view["meta"]["viewer"] else view["opponent"]
            print("  玩家 %d：AP %s · CP %s" % (player, side.get("ap", "?"), side["cp"]))
    units = view.get("units")
    if units is None:
        return
    for unit in units:
        if unit["life"] == "ACTIVE":
            print("    [%d] %s %s HP %d/%d 位于 %s" % (unit["owner"], unit["name"], unit["role"], unit["hp"],
                                                  unit["max_hp"], tile_name(unit["position"])))


def check_replay(registry: DataRegistry, path: Path, step, spectate: bool) -> int:
    try:
        player = replay_service.ReplayPlayer.load(registry, path)
    except (replay_service.ReplayError, save_service.SaveError) as exc:
        print("回放不合格：%s" % exc)
        return 1
    meta = player.meta
    print("回放合格：%s" % path.name)
    print("  seed %s · 命令 %d 条 · 对局选项 %s · 导出时间 %s" % (meta.get("seed"), player.length - 1,
                                                   meta.get("options"), meta.get("exported_at", "")))
    result = meta.get("result")
    if player.finished and result:
        print("  已结束：%s · 路线 %s · 第 %d 轮 · %s" % (result["outcome"], result["route"],
                                                 result["finished_round"], result["reason"]))
    else:
        print("  对局尚未结束（停在 %s）" % player.steps[-1].state.phase.name)
    if step is not None:
        try:
            player.seek(step)
        except replay_service.ReplayError as exc:
            print("位置越界：%s" % exc)
            return 1
        print("第 %d 条命令之后：" % step)
        describe_view(player.view_for(0))
    if spectate:
        if not player.finished:
            print("全知回放只在对局结束后允许：这份回放还没有结束")
            return 1
        print("全知视角（终局）：")
        describe_view(player.spectator_view())
    return 0


def check_save(registry: DataRegistry, path: Path) -> int:
    try:
        loaded = save_service.load(registry, path)
    except save_service.SaveError as exc:
        print("存档不合格：%s" % exc)
        return 1
    state = loaded.engine.state
    print("存档合格：%s" % path.name)
    print("  seed %d · 第 %d 轮 · 阶段 %s · 已接受命令 %d 条 · 保存于 %s" % (
        state.seed, state.round, state.phase.name, len(state.history), loaded.meta.get("saved_at", "?")))
    print("  对局选项 %s · 设置 %s" % (loaded.options, loaded.settings))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="回放 / 存档校验")
    parser.add_argument("file", nargs="?", help="回放文件")
    parser.add_argument("--save", help="要校验的存档文件")
    parser.add_argument("--step", type=int, default=None, help="打印走到第几条命令时的局面")
    parser.add_argument("--spectate", action="store_true", help="打印全知视角的终局")
    args = parser.parse_args(argv)
    registry = DataRegistry.load()
    if args.save:
        return check_save(registry, Path(args.save))
    if not args.file:
        parser.error("请给出回放文件，或用 --save 指定存档")
    return check_replay(registry, Path(args.file), args.step, args.spectate)


if __name__ == "__main__":
    sys.exit(main())
