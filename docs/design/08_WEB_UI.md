# 08 · 网页版界面

2026-12-13 起，除了桌面版（`06_UI_DESIGN.md`）还有一条网页入口：`python serve.py`，浏览器打开提示的地址。
同一套规则引擎、同一个 `MatchController`；网页版只把"画与点"搬到浏览器里。

## 1. 结构

```
浏览器（static/：index.html + style.css + app.js，无框架、无外部依赖）
   │  每 0.4 s GET /api/state；点击 → POST /api/action {编号, revision}
   ▼
nexus/web/server.py        标准库 ThreadingHTTPServer：静态文件、图、JSON 接口
nexus/web/session.py       GameSession：包着 MatchController 的会话
nexus/web/assets.py        按图鉴白名单把 pkm/<id>.gif 与 icon.zip 的原图递给浏览器
serve.py（工程根）         python serve.py [--port 30100] [--host 127.0.0.1] [--ai-delay 0.35] [--seed N]
```

**规则计算一概不在前端。** 合法目标、费用、预览文字全部来自服务端：`/api/state` 的 `options` 里，
每条合法命令带编号（`id`）、目标格（`tile`）、路径、作用范围（`footprint`，`targeting.py` 算的）、
按钮文字与确认气泡文字（`view_model.option_title / option_detail / cost_text` 与 `battle_text.describe`
算的）——页面把点击翻译成编号提交，**构造不出命令，也就提交不出不合法的命令**。编号附 `revision`，
局面一变旧编号就被会话拒绝（页面重新拉一份状态）。

服务端复用桌面版全部非 Qt 层（`app.match_controller`、`presentation.view_model / targeting /
battle_text / result_text / handbook_text`）；`nexus/web/` 的模块一个都不 import Qt
（`tests.acceptance.test_web_ui` 有检查）。桌面与网页共用的展示文字（`skill_line`、`MOVEMENT_NAMES`）
下沉到了 `view_model`，两边同源。

## 2. 会话（`session.py`）

桌面版的循环在 Qt 定时器里，网页版搬进一个后台线程（`GameSession._loop`）：

- `AI_TURN`：隔 `--ai-delay`（默认 0.35 s）替 AI 走一步；
- `PRESENTING`：事件文字收进当前观看者的战报；**只有"刚选中暗牌、要向本人揭示"的那一批**
  停下来，等页面在"你选中了…"上点"知道了"（`POST /api/present_done`）；
- `HANDOFF`：等页面确认（`POST /api/handoff`）；进入交接时清空战报——上一位玩家的播报一条不留，
  与桌面版 `clear()` 同一条规矩；
- `ACTING` / `FINISHED`：等页面。

同一时刻只有一个会话：`POST /api/new` 换掉旧的（旧线程随 `close()` 停掉），`POST /api/leave` 离开当前对局回到
`IDLE` 主菜单。一把锁护住所有 controller 访问，HTTP 线程与会话线程不踩对方。

规则数据的公开中文名字表（技能与技能说明行、属性、定位、移动方式、卡牌）挂在独立的 `GET /api/names` 上，
页面启动拉一次（不混进每轮的 `/api/state`，既省流量也守住 `/api/state` 里只含当前观看者的对局数据）；
弃牌堆名称与待选强化候选（含裂隙）随快照下发，保证页面上不出现内部英文键。

模式与桌面版对应：`ai`（人机，选执蓝还是执红）、`hotseat`（热座，同一页面出交接遮罩——
两台设备各开一个浏览器也行）、`watch`（观战，AI 对 AI，坐在蓝方位置看）。拦截开关与 seed 在
新对局表单里；`--seed` 启动参数可以把整场服务固定住（调试用）。

## 3. 页面

视觉沿用《战棋 UI 重构方案》的令牌与视觉语法（`style.css` 顶部的变量就是 `theme.py` 的色板）：
低饱和地形色、操作标记用角框与描边（移动青 / 探索金 / 目标珊瑚、部署蓝与绿、起点金）、暗格按情报等级
加角框、被控遗迹/核心加阵营色描边、选中单位阵营色外环加白四角、悬停目标格时右侧上方显示预览文字并在棋盘上画移动路径线。
棋子动图与小图标是素材仓的**原文件**（`/img/pkm/<id>.gif`、`/img/icon/<id>.png`）：GIF 的解码与动画交给浏览器，
重画时沿用同一只单位的 `<img>` 避免动图重头播；服务器不引入图像库。素材仓不在时页面退化为色块与文字，不报错。

页面有三块本地状态（都不是规则）：选秀选中的槽、部署三步的已选（起点与潜伏位全部直接取自引擎给的合法 `DEPLOY` 命令，
前端不算距离）、对局里选中的单位与行动组。换了视图（观看者、阶段或修订号改变）一律清空未提交选择；Esc / 右键逐层退回，
与桌面版一致。

## 4. 边界（这版**没有**的）

- 单会话：没有登录、没有多人房间；两台设备开同一个服务的同一个对局是可以的（热座即此用法），但没有权限模型。
- 保存 / 回放 / 读档只有桌面版有；网页版对局结束只给一句话结论、双方阵容表与全知棋盘。
- 情报手册、跳过动画、日志字号等桌面设置项不涉及；网页版战报即时追加，动画天然"跳过"。
- 全图调试（开发菜单）没有网页入口。
