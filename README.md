# PokéNexus · 宝可梦超融合战棋

Python + PyQt5 实现的《宝可梦超融合》标准原型（9×9、每方 6 只、12 轮）。

> 开发中。完整说明（启动方式、操作、测试、已知问题）在 M5 交付时补齐。

## 文档

- 玩家规则：`docs/RULEBOOK.md`
- 开发规格：`docs/DEVELOPMENT_SPEC.md`
- 技术设计：`docs/design/00–07`
- 开发计划与进度：`docs/DEVELOPMENT_PLAN.md`、`docs/PROGRESS.md`

## 环境

- Python 3.7（`D:\Anaconda3\envs\py37\python.exe`）
- PyQt5 5.15.6

## 常用命令

```bash
python run.py --selftest                      # 数据校验与自检
python -m unittest discover -s tests -v       # 全量测试
```
