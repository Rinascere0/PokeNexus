"""数据校验命令行：加载全部规则数据，打印摘要，可选写入数据清单。

用法：
    python tools/validate_data.py                 # 校验并打印摘要
    python tools/validate_data.py --write-manifest  # 同时把 rulesetHash 写入 manifest.json

manifest.json 记录"最后一次被有意修改"的数据哈希；tests/test_data.py 会比对它，
数据变了而清单没更新（即没有走 CHANGELOG 流程）时测试失败。
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from nexus.core.data.registry import FILES, DataRegistry, canonical_json, default_data_dir  # noqa: E402
from nexus.core.data.ruleset import DataError  # noqa: E402

MANIFEST_NAME = "manifest.json"


def read_manifest(data_dir: Path) -> dict:
    path = data_dir / MANIFEST_NAME
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def write_manifest(registry: DataRegistry) -> Path:
    entry = dict((name, hashlib.sha256(canonical_json(  # type: ignore[arg-type]
        json.loads((registry.data_dir / name).read_text(encoding="utf-8")))).hexdigest())
        for name in sorted(FILES))
    payload = {"ruleset_hash": registry.ruleset_hash, "files": entry}
    path = registry.data_dir / MANIFEST_NAME
    with open(str(path), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    return path


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except Exception:
            pass
    parser = argparse.ArgumentParser(description="PokéNexus 规则数据校验")
    parser.add_argument("--write-manifest", action="store_true", help="更新 manifest.json")
    args = parser.parse_args(argv)
    try:
        registry = DataRegistry.load()
    except DataError as exc:
        print("DATA ERROR: %s" % exc)
        return 1
    print("data ok")
    print("  species %d (base %d)  skills %d  cards %d  augments %d  fusions %d" % (
        len(registry.species), len(registry.base_species_ids), len(registry.skills),
        len(registry.cards), len(registry.augments), len(registry.fusions)))
    print("  deck size %d  map items %d  terrain tiles %d" % (
        sum(c.count for c in registry.cards.values()), len(registry.map_items), len(registry.terrain)))
    print("  ruleset hash %s" % registry.ruleset_hash)
    manifest = read_manifest(registry.data_dir)
    if args.write_manifest:
        path = write_manifest(registry)
        print("  manifest written: %s" % path)
    elif manifest.get("ruleset_hash") != registry.ruleset_hash:
        print("  MANIFEST MISMATCH: 数据已变化，请确认改动已记入 CHANGELOG 后运行 --write-manifest")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
