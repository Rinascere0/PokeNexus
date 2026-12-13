/* PokéNexus 网页版的前端：把服务端给的状态画出来，把点击翻译成"合法命令表里的编号"。
   页面不做任何规则判断：合法目标、费用、预览文字全部来自 /api/state（服务端用桌面版同一套
   非 Qt 层算好）。这里仅有的"知识"是绘制用的静态小表（地形标注字、异常与场地的标注、
   高亮配色），与桌面版 theme.py / tile_painter.py 的表一一对应，两边一起改。

   三条规矩（都是 2026-12-13 在真浏览器里走查时立下的）：
   - 屏上不出现内部名字：投影里的英文键（属性、定位、技能、卡牌）一律经服务端给的名字表写成中文；
   - 换了一份视图，上一份里没提交的选择一律作废（与桌面版 set_view 同一条规矩）——热座下它属于上一位玩家；
   - 棋子动图在同一只单位的两次重画之间沿用同一个 <img>，否则每次重画动图都从头放。 */

"use strict";

/* ---------- 静态小表（与桌面版同一套，改动要两边同步） ---------- */
const TERRAIN_LABEL = { grass: "草", high: "台", water: "水", bridge: "桥", relic: "遗", core: "核", wall: "壁" };
const TERRAIN_NAME = { plain: "平地", grass: "草丛", high: "高台", water: "水域", bridge: "桥梁",
                       relic: "遗迹", core: "核心", wall: "岩壁" };
const FIELD_LABEL = { fire: "火", wet: "湿", grass: "草", smoke: "烟", ice: "冰" };
const STATUS_TAG = { burn: "灼", poison: "毒", electrified: "电", bind: "缚", freeze: "冻", sleep: "眠",
                     taunt: "嘲", weaken: "虚", mark: "标", leech: "寄", protect: "守" };
const STATUS_NAME = { burn: "灼烧", poison: "中毒", electrified: "感电", bind: "束缚", freeze: "冰冻",
                      sleep: "睡眠", taunt: "挑衅", weaken: "虚弱", mark: "标记", leech: "寄生", protect: "守住" };
const LIFE_NAME = { ACTIVE: "激活", DORMANT: "休眠", DEFEATED: "已击倒" };
const SIDE_NAME = { 0: "蓝方", 1: "红方" };
const SIDE_CLASS = { 0: "blue", 1: "red" };
const WEATHER_NAME = { none: "无", rain: "雨", sun: "晴" };
const KIND_NAME = { consumable: "道具", weather: "天气卡", tm: "学习机", stone: "进化石", eviolite: "进化辉石" };
const HIGHLIGHT = { MOVE: ["brackets", "cyan", "tint-move"], AWAKEN: ["brackets", "cyan", "tint-move"],
                    EXPLORE: ["brackets", "gold", "tint-range"], MOVE_EXPLORE: ["brackets", "gold", "tint-range"],
                    SCOUT: ["brackets", "gold", "tint-range"], BASIC_ATTACK: ["outline-coral", "tint-target"],
                    SKILL: ["outline-coral", "tint-target"] };

/* ---------- 小工具 ---------- */
const $screen = () => document.getElementById("screen");
const $overlay = () => document.getElementById("overlay");

function h(tag, cls, text) {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (text !== undefined && text !== null) el.textContent = text;
  return el;
}

function img(src) {
  const el = document.createElement("img");
  el.src = src;
  el.alt = "";
  return el;
}

/* fmt("HP %d/%d", 7, 12)：按顺序填 %d / %s */
function fmt(text) {
  const values = Array.prototype.slice.call(arguments, 1);
  let index = 0;
  return String(text).replace(/%[ds]/g, () => String(values[index++]));
}

function toast(text) {
  const el = document.getElementById("toast");
  el.textContent = text;
  el.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { el.hidden = true; }, 3200);
}

async function post(path, body) {
  const resp = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" },
                                   body: JSON.stringify(body || {}) });
  return resp.json();
}

function tileName(tile) {
  return "ABCDEFGHI"[tile % 9] + (Math.floor(tile / 9) + 1);
}

/* 名字表（服务端随状态给）：投影里的英文键 → 给人看的中文名 */
function nameOf(table, key) {
  const names = LAST.names;
  return (names && names[table] && names[table][key]) || key;
}
function typeName(key) { return nameOf("types", key); }
function typesText(types) { return (types || []).map(typeName).join("／"); }
function roleText(key) { return nameOf("roles", key); }
function skillName(id) { return nameOf("skills", id); }
function cardName(id) { return nameOf("cards", id); }
function movementName(key) { return nameOf("movement", key); }

/* ---------- 轮询 ---------- */
let LAST = { key: null, data: null, names: null };

async function ensureNames() {
  if (LAST.names) return true;
  try {
    const resp = await fetch("/api/names");
    if (!resp.ok) return false;
    LAST.names = await resp.json();
    return true;
  } catch (err) {
    return false;
  }
}

async function tick() {
  if (!(await ensureNames())) return;
  let data;
  try {
    const resp = await fetch("/api/state");
    if (!resp.ok) return;
    data = await resp.json();
  } catch (err) {
    return;                                        // 服务暂时不在：保持画面，下一轮再试
  }
  const options = data.options || [];
  const key = [data.state, data.phase, (data.view && data.view.meta.revision) || 0, options.length,
               (data.log || []).length, data.notice, data.await || "", JSON.stringify(data.handoff || null),
               JSON.stringify(data.reveal || null), JSON.stringify(data.choices || null)].join("|");
  if (key === LAST.key) return;
  LAST.key = key;
  LAST.data = data;
  render(data);
}

function refreshSoon() {
  LAST.key = null;
  clearTimeout(refreshSoon.timer);
  refreshSoon.timer = setTimeout(tick, 120);
}

/* ---------- 棋子动图的沿用 ---------- */
const SPRITES = {};   // 单位键 → <img>：重画前先收起来，重画时同一只单位接着用

function collectSprites() {
  document.querySelectorAll(".unit[data-key]").forEach(el => {
    const image = el.querySelector("img");
    if (image) SPRITES[el.dataset.key] = image;
  });
}

/* ---------- 总渲染 ---------- */
function render(data) {
  const screen = $screen();
  const overlay = $overlay();
  collectSprites();
  syncView(data);
  picker = false;
  closeBubble();
  overlay.hidden = true;
  overlay.className = "overlay";
  overlay.innerHTML = "";
  screen.innerHTML = "";
  if (data.state === "IDLE") { renderMenu(screen); return; }
  if (data.state === "FINISHED") { renderResult(screen, data); return; }
  if (data.handoff) renderHandoff(overlay, data.handoff);
  else if (data.await === "present_done" && data.reveal) renderReveal(overlay, data.reveal);
  else if (data.choices && data.candidates) renderChoice(overlay, data);
  if (!data.view) return;                 // 交接期间没有观看者：屏上不留任何一方的数据，只有遮罩
  if (data.phase === "DRAFT") renderDraft(screen, data);
  else if (data.phase === "DEPLOY") renderDeploy(screen, data);
  else renderBattle(screen, data);
  applyHighlights(data);
}

/* 一份视图 = (观看者, 阶段, 修订号)。换了视图：选中的卡、部署三步、选中的行动、确认气泡一律作废。
   选中的单位同一位观看者可以留着（桌面版也是）；换了观看者就清掉。 */
function syncView(data) {
  const view = data.view;
  const key = view ? [data.phase, view.meta.revision].join("|") : null;
  const viewer = view ? data.viewer : null;
  const same = key === UI.viewKey && viewer === UI.viewer;
  UI.viewKey = key;
  UI.viewer = viewer;
  if (same) return;
  UI.draftSel = null;
  UI.chosenGroup = null;
  UI.deployReset();
  closeBubble();
  // 选中的单位：同一位观看者、下一份视图里这只单位还在、且不是新开的一局（选秀 / 部署）才留着
  const units = view && data.phase !== "DRAFT" && data.phase !== "DEPLOY" ? view.own_units : [];
  const kept = UI.selected !== null && UI.selectedFor === viewer && units.some(unit => unit.id === UI.selected);
  if (!kept) UI.selected = null;
  UI.selectedFor = viewer;
}

/* ---------- 主菜单 ---------- */
function renderMenu(screen) {
  const box = h("div", "panel menu");
  const form = h("div", "form");
  form.appendChild(h("div", "title", "PokéNexus"));
  form.appendChild(h("div", "subtitle", "宝可梦超融合战棋 · 网页版"));
  form.appendChild(h("div", "muted small", "9×9 · 每方 6 只 · 12 轮。与桌面版同一套规则引擎：合法目标、费用、预览都由服务端算。"));
  const mode = h("select");
  [["ai", "人机对局（你执一方，AI 执另一方）"], ["hotseat", "本地双人（热座：换人时出交接遮罩）"],
   ["watch", "观战（AI 对 AI，你坐在蓝方的位置上看）"]].forEach(([value, text]) => {
    const item = h("option", "", text);
    item.value = value;
    mode.appendChild(item);
  });
  const side = h("select");
  [["0", "你执 蓝方（先手）"], ["1", "你执 红方（后手）"]].forEach(([value, text]) => {
    const item = h("option", "", text);
    item.value = value;
    side.appendChild(item);
  });
  const intercept = h("input");
  intercept.type = "checkbox";
  intercept.checked = true;
  const seed = h("input");
  seed.placeholder = "留空随机";
  const rows = [["模式", mode], ["执子（人机时）", side], ["自动拦截（双方）", intercept], ["seed（可留空）", seed]];
  rows.forEach(([name, widget]) => {
    const line = h("label");
    line.appendChild(h("span", "muted", name));
    line.appendChild(widget);
    form.appendChild(line);
  });
  const start = h("button", "primary", "开新对局");
  start.onclick = async () => {
    start.disabled = true;
    await post("/api/new", { mode: mode.value, human_side: Number(side.value), intercept: intercept.checked,
                             seed: seed.value ? Number(seed.value) : null });
    refreshSoon();
  };
  form.appendChild(start);
  box.appendChild(form);
  screen.appendChild(box);
}

/* ---------- 离开这一局 ---------- */
function leaveButton() {
  const button = h("button", "leave", "新对局");
  button.title = "离开这一局、回到主菜单（这一局不保存）";
  button.onclick = async () => {
    if (!window.confirm("离开这一局、回到主菜单？这一局不会保存。")) return;
    await post("/api/leave");
    refreshSoon();
  };
  return button;
}

/* ---------- 交接遮罩 / 暗牌揭示 ---------- */
function renderHandoff(overlay, handoff) {
  overlay.hidden = false;
  overlay.appendChild(h("div", "handoff-title", "请把设备交给 " + (SIDE_NAME[handoff.to] || "下一位")));
  const button = h("button", "primary", "我准备好了（继续）");
  button.onclick = () => { post("/api/handoff"); refreshSoon(); };
  overlay.appendChild(button);
  if (handoff.reveal) overlay.appendChild(h("div", "muted small", "确认之后只向你一个人揭示刚选中的暗牌。"));
}

function renderReveal(overlay, reveal) {
  overlay.hidden = false;
  overlay.className = "overlay modal";
  const box = h("div", "box");
  box.appendChild(h("div", "gold", "你选中了 " + reveal.name));
  box.appendChild(h("div", "muted", "只给你一个人看：你点「知道了」之前，对面看不到它是谁。"));
  box.appendChild(h("div", "", fmt("%s · %s · %s", typesText(reveal.types), roleText(reveal.role), movementName(reveal.movement))));
  box.appendChild(h("div", "", fmt("HP %d · ATK %d · ARM %d · MOV %d · 技能：%s", reveal.stats.hp, reveal.stats.atk,
    reveal.stats.arm, reveal.stats.mov, (reveal.skills || []).map(skillName).join("、"))));
  const button = h("button", "primary", "知道了");
  button.onclick = () => { post("/api/present_done"); refreshSoon(); };
  box.appendChild(button);
  overlay.appendChild(box);
}

/* ---------- 运行期的选择（强化三选一 / 裂隙） ---------- */
function choiceGroups(data) {
  const groups = {};
  (data.options || []).forEach(option => {
    if (option.kind !== "CHOOSE") return;
    const head = option.choice_ids[0];
    (groups[head] = groups[head] || []).push(option);
  });
  return groups;
}

function renderChoice(overlay, data) {
  const groups = choiceGroups(data);
  const rift = data.choices === "rift";
  const box = h("div", "box");
  box.appendChild(h("div", "gold", rift ? "发现裂隙：选一个强化，或者放弃"
    : fmt("第 %d 轮强化：三选一", data.view.meta.round)));
  (data.candidates || []).forEach(candidate => {
    const variants = groups[candidate.id] || [];
    const line = h("div", "choice");
    line.appendChild(h("div", "", candidate.name));
    if (candidate.desc) line.appendChild(h("div", "muted small", candidate.desc));
    line.onclick = () => {
      const label = "选择强化「" + candidate.name + "」" + (candidate.desc ? "\n" + candidate.desc : "");
      if (variants.length === 1) askOption(data, variants[0], label);
      else if (variants.length > 1) pickVariant(data, candidate, variants);
    };
    box.appendChild(line);
  });
  if (rift && (groups.skip || []).length) {
    const skip = h("button", "", "放弃这个强化");
    skip.onclick = () => askOption(data, groups.skip[0], "放弃这个裂隙强化");
    box.appendChild(skip);
  }
  overlay.hidden = false;
  overlay.className = "overlay modal";
  overlay.appendChild(box);
}

/* 一个强化有好几种指定法（要指定单位）：先选指定给谁 */
function pickVariant(data, candidate, variants) {
  const overlay = $overlay();
  const names = {};
  (data.view.own_units || []).forEach(unit => { names[unit.id] = unit.name; });
  const box = h("div", "box");
  box.appendChild(h("div", "gold", candidate.name + "：指定给谁？"));
  variants.forEach(option => {
    const units = option.choice_ids.filter(id => id.indexOf("unit:") === 0).map(id => names[Number(id.slice(5))] || id);
    const line = h("div", "choice");
    line.appendChild(h("div", "", units.length ? "指定给 " + units.join("、") : "不指定单位"));
    const label = "选择强化「" + candidate.name + "」" + (units.length ? "（指定给 " + units.join("、") + "）" : "")
      + (candidate.desc ? "\n" + candidate.desc : "");
    line.onclick = () => askOption(data, option, label);
    box.appendChild(line);
  });
  const back = h("button", "cancel", "返回");
  back.onclick = () => { picker = false; render(LAST.data); };
  box.appendChild(back);
  picker = true;
  overlay.hidden = false;
  overlay.className = "overlay modal";
  overlay.innerHTML = "";
  overlay.appendChild(box);
}

/* ---------- 确认气泡 / 选一种做法 ---------- */
let bubble = null;
let picker = false;        // "选一种做法"的选择框开着

function closeBubble() {
  if (bubble) { bubble.remove(); bubble = null; }
  UI.pendingOption = null;
}

function askOption(data, option, label) {
  if (!option) return;
  picker = false;
  $overlay().hidden = true;              // 气泡在最上层；取消时会按当前状态把选择框重画回来
  closeBubble();
  UI.pendingOption = option;
  bubble = h("div", "bubble");
  bubble.appendChild(h("div", "", label || option.bubble || fmt("%s · %s", option.title, option.cost)));
  const row = h("div", "row");
  const ok = h("button", "primary", "确认（回车）");
  const no = h("button", "", "取消（Esc）");
  ok.onclick = () => commit(data, option);
  no.onclick = () => cancelSelection();
  row.appendChild(ok);
  row.appendChild(no);
  bubble.appendChild(row);
  document.getElementById("app").appendChild(bubble);
}

async function commit(data, option) {
  if (UI.busy || !option) return;
  UI.busy = true;                        // 提交途中不能再提交一次
  UI.chosenGroup = null;
  closeBubble();
  try {
    const result = await post("/api/action", { id: option.id, revision: data.view.meta.revision });
    if (!result || !result.ok) toast((result && result.error) || "这条命令现在不能执行");
  } finally {
    UI.busy = false;
  }
  refreshSoon();
}

function pickOneOf(data, title, group) {
  const overlay = $overlay();
  picker = true;
  overlay.hidden = false;
  overlay.className = "overlay modal";
  overlay.innerHTML = "";
  const box = h("div", "box");
  box.appendChild(h("div", "gold", title));
  group.forEach(option => {
    const line = h("div", "choice");
    line.appendChild(h("div", "", fmt("%s · %s", option.title, option.cost)));
    if (option.detail && option.detail !== option.title) line.appendChild(h("div", "muted small", option.detail));
    line.onclick = () => askOption(data, option);
    box.appendChild(line);
  });
  const cancel = h("button", "cancel", "取消（Esc）");
  cancel.onclick = () => cancelSelection();
  box.appendChild(cancel);
  overlay.appendChild(box);
}

/* ---------- 选秀 ---------- */
function renderDraft(screen, data) {
  const draft = data.view.draft;
  const mine = data.state === "ACTING";          // 轮到我选
  const me = data.viewer;
  const wrap = h("div", "draft");
  wrap.appendChild(rosterSide(me, "你", draft.your_picks, draft.slots));
  const pool = h("div", "poolwrap");
  const orderbar = h("div", "orderbar");
  (draft.order || []).forEach((side, index) => {
    const cell = h("span", SIDE_CLASS[side], side === 0 ? "蓝" : "红");
    if (index === draft.index) cell.classList.add("now");
    else if (index < draft.index) cell.classList.add("done");
    orderbar.appendChild(cell);
  });
  pool.appendChild(orderbar);
  const grid = h("div", "pool");
  draft.slots.forEach(slot => { grid.appendChild(slotCard(slot, mine && slot.owner === null)); });
  pool.appendChild(grid);
  wrap.appendChild(pool);
  wrap.appendChild(rosterSide(1 - me, "对方", draft.opponent_picks, draft.slots));
  screen.appendChild(wrap);

  const bottom = h("div", "panel baseline");
  const status = h("div", "status");
  status.appendChild(h("div", "", draft.current_player === null ? "选秀已结束"
    : fmt("选秀 · 第 %d / 12 手 · 轮到%s", Math.min(draft.index + 1, 12), SIDE_NAME[draft.current_player])));
  status.appendChild(h("div", "muted small", mine ? "单击只选中；点「就选这张」才提交，提交后不可重选"
    : "等待对方选择……"));
  bottom.appendChild(status);
  const spacer = h("span", "spacer");
  bottom.appendChild(spacer);
  bottom.appendChild(leaveButton());
  const confirm = h("button", "primary", "就选这张");
  confirm.disabled = !mine || UI.draftSel === null;
  confirm.onclick = () => {
    const slot = UI.draftSel;
    const option = (data.options || []).find(o => o.kind === "DRAFT_PICK" && Number(o.payload.slot) === slot);
    if (option) commit(data, option);
  };
  bottom.appendChild(confirm);
  screen.appendChild(bottom);
}

function rosterSide(side, label, picks, slots) {
  const panel = h("div", "panel rosterside");
  const byId = {};
  slots.forEach(slot => { byId[slot.unit_id] = slot; });
  panel.appendChild(h("h3", SIDE_CLASS[side], fmt("%s（%s）%d/6", SIDE_NAME[side], label, picks.length)));
  const names = [];
  for (let index = 0; index < 6; index += 1) {
    const slot = h("div", "slot");
    if (index < picks.length) {
      const picked = byId[picks[index]];
      const name = picked.species_id ? picked.name : "暗牌";
      names.push(name);
      slot.appendChild(h("div", "", name));
      slot.appendChild(h("div", "muted small", fmt("%s · %s", typesText(picked.types), roleText(picked.role))));
    } else {
      slot.appendChild(h("div", "muted", "— 待选 —"));
    }
    panel.appendChild(slot);
  }
  panel.appendChild(h("div", "muted small summary", (label === "你" ? "你的选择：" : "对方已选：")
    + (names.length ? names.join("、") : "—")));
  return panel;
}

function slotCard(slot, pickable) {
  const card = h("div", "slotcard" + (pickable ? " pickable" : "") + (UI.draftSel === slot.unit_id ? " selected" : ""));
  const head = h("div", "head");
  const brief = fmt("%s · %s · %s", typesText(slot.types), roleText(slot.role), movementName(slot.movement));
  if (slot.species_id) {
    head.appendChild(img("/img/icon/" + slot.species_id + ".png"));
    const namebox = h("div");
    namebox.appendChild(h("div", "name", slot.name));
    namebox.appendChild(h("div", "muted small", brief));
    head.appendChild(namebox);
  } else {
    head.appendChild(h("div", "name gold", "？ 暗牌"));
    head.appendChild(h("div", "muted small", brief));
  }
  card.appendChild(head);
  if (slot.species_id) {
    card.appendChild(h("div", "stats", fmt("HP %d · ATK %d · ARM %d · MOV %d", slot.stats.hp, slot.stats.atk,
      slot.stats.arm, slot.stats.mov)));
    card.appendChild(h("div", "muted small", "技能：" + (slot.skills || []).map(skillName).join("、")));
  } else {
    card.appendChild(h("div", "muted small", "选中后只有你知道它是谁"));
  }
  if (slot.owner !== null) card.appendChild(h("div", "owner " + SIDE_CLASS[slot.owner], SIDE_NAME[slot.owner] + " 已选"));
  if (pickable) {
    card.onclick = () => { UI.draftSel = UI.draftSel === slot.unit_id ? null : slot.unit_id; render(LAST.data); };
  }
  return card;
}

/* ---------- 部署 ---------- */
function deployOptions(data) {
  return (data.options || []).filter(o => o.kind === "DEPLOY" && o.payload);
}

function deployWaiting(data) {
  const info = data.view.deploy;
  return !info || info.submitted || data.state !== "ACTING";
}

function renderDeploy(screen, data) {
  const waiting = deployWaiting(data);
  const wrap = h("div", "deploy");
  wrap.appendChild(deploySteps(data, waiting));
  const center = h("div", "col center");
  center.appendChild(boardFrame(data));
  wrap.appendChild(center);
  wrap.appendChild(deployPanel(data, waiting));
  screen.appendChild(wrap);
}

function rosterName(data, unitId) {
  const row = (data.deploy_roster || []).find(item => item.id === unitId);
  return row ? row.name : "—";
}

function deploySteps(data, waiting) {
  const info = data.view.deploy;
  const steps = h("div", "panel steps");
  steps.appendChild(h("h3", "", "秘密部署"));
  const names = ["初始伙伴", "潜伏伙伴", "确认部署"];
  let states;
  if (waiting) states = ["done", "done", "done"];
  else if (UI.dStart === null) states = ["active", "todo", "todo"];
  else if (UI.dUnit === null) states = ["done", "active", "todo"];
  else states = ["done", "done", "active"];
  const details = [fmt("%s · %s", info ? rosterName(data, info.initial_unit_id) : "—",
                       UI.dStart === null ? "起点待选" : tileName(UI.dStart)),
                   UI.dUnit === null ? "待选" : rosterName(data, UI.dUnit),
                   UI.dTile === null ? "位置待选" : tileName(UI.dTile)];
  names.forEach((name, index) => {
    const box = h("div", "stepbox " + states[index]);
    box.appendChild(h("div", "", fmt("0%d　%s", index + 1, name)));
    box.appendChild(h("div", "muted small", details[index]));
    steps.appendChild(box);
  });
  let text;
  if (waiting) text = info && info.submitted ? "你已提交部署，等对方提交后对局开始。" : "等待部署……";
  else if (UI.dStart === null) text = "第 1 步：初始伙伴由系统指定。在己方靠边的两行里点一个起点（蓝色角标的格）。";
  else if (UI.dUnit === null) text = "第 2 步：从右边名单里点一只潜伏伙伴。它开局休眠，位置只有你知道。";
  else text = fmt("第 3 步：点一个离起点不超过 %d 格的格子放潜伏伙伴，然后点「确认部署」。放在起点旁边，唤醒只要 1 AP。",
                  data.view.deploy.ambush_max_distance);
  steps.appendChild(h("div", "steptext muted small", text));
  const foot = h("div", "steps-foot");
  foot.appendChild(leaveButton());
  steps.appendChild(foot);
  return steps;
}

/* 棋盘上能点的格，全部来自引擎给的合法部署命令（页面不自己算距离） */
function deployStarts(data) {
  const tiles = {};
  deployOptions(data).forEach(o => { tiles[o.payload.initial_tile] = true; });
  return Object.keys(tiles).map(Number).sort((a, b) => a - b);
}

function deployTilesFor(data, start, unitId) {
  return deployOptions(data).filter(o => o.payload.initial_tile === start && o.payload.ambush_unit_id === unitId)
    .map(o => o.payload.ambush_tile);
}

function deployHighlights(data) {
  const marks = {};
  if (deployWaiting(data)) return marks;
  if (UI.dStart === null) {
    deployStarts(data).forEach(tile => { marks[tile] = ["brackets", "cyan", "tint-deploy"]; });
    return marks;
  }
  marks[UI.dStart] = ["outline-gold"];
  if (UI.dUnit !== null) {
    deployTilesFor(data, UI.dStart, UI.dUnit).forEach(tile => { marks[tile] = ["brackets", "green", "tint-deploy"]; });
  }
  return marks;
}

function deployPanel(data, waiting) {
  const info = data.view.deploy;
  const panel = h("div", "panel dpanel");
  panel.appendChild(h("h3", "", "己方六只伙伴"));
  const rows = data.deploy_roster || [];
  const initial = info ? info.initial_unit_id : null;
  const initialRow = rows.find(row => row.id === initial);
  if (initialRow) {
    const head = h("div", "initial");
    head.appendChild(h("div", "", "初始伙伴（系统指定）"));
    head.appendChild(h("div", "", initialRow.name));
    head.appendChild(h("div", "muted small", fmt("%s · %s", initialRow.kind, initialRow.line)));
    panel.appendChild(head);
  }
  panel.appendChild(h("div", "muted small", "潜伏伙伴（开局休眠，位置只有你知道）"));
  const list = h("div", "unitlist");
  rows.filter(row => row.id !== initial).forEach(row => {
    const item = h("div", "item" + (UI.dUnit === row.id ? " picked" : ""));
    item.appendChild(h("div", "", row.name));
    item.appendChild(h("div", "muted small", fmt("%s · %s", row.kind, row.line)));
    item.onclick = () => {
      if (deployWaiting(data) || UI.dStart === null) return;
      if (deployTilesFor(data, UI.dStart, row.id).length === 0) { toast("这个起点旁边没有合法的潜伏位，换一个吧"); return; }
      UI.dUnit = row.id;
      UI.dTile = null;
      render(LAST.data);
    };
    list.appendChild(item);
  });
  panel.appendChild(list);
  const rest = rows.filter(row => row.id !== initial && row.id !== UI.dUnit).map(row => row.name);
  panel.appendChild(h("div", "muted small", "其余由系统随机分配：" + (rest.length ? rest.join("、") : "—")
    + "（区域伙伴 ×2 · 失散伙伴 ×2；不预览坐标）"));
  const confirm = h("button", "primary", "确认部署");
  confirm.disabled = waiting || UI.dStart === null || UI.dUnit === null || UI.dTile === null;
  confirm.onclick = () => {
    const option = deployOptions(data).find(o => o.payload.initial_tile === UI.dStart
      && o.payload.ambush_unit_id === UI.dUnit && o.payload.ambush_tile === UI.dTile);
    if (option) commit(data, option);
  };
  panel.appendChild(confirm);
  return panel;
}

/* ---------- 对局 ---------- */
function renderBattle(screen, data) {
  screen.appendChild(battleHud(data));
  const wrap = h("div", "battle");
  wrap.appendChild(battleRoster(data));
  const center = h("div", "col center");
  center.appendChild(boardFrame(data));
  center.appendChild(h("div", "legend", boardLegend(data)));
  wrap.appendChild(center);
  wrap.appendChild(battleConsole(data));
  screen.appendChild(wrap);
  screen.appendChild(battleBottom(data));
  const logLines = screen.querySelector(".log .lines");
  if (logLines) logLines.scrollTop = logLines.scrollHeight;
}

function publicPowers(player) {
  const count = Array.isArray(player.augments) ? player.augments.length : Number(player.augment_count || 0);
  return fmt(" · 强化 %d%s", count, (player.fusion || player.link_established) ? " · 已链接" : "");
}

function battleHud(data) {
  const view = data.view;
  const hud = h("div", "hud");
  const meta = view.meta;
  hud.appendChild(h("span", "title", fmt("第 %d 轮 · 先手 %s · 行动 %s", meta.round, SIDE_NAME[meta.priority_player],
    SIDE_NAME[meta.active_player])));
  const weather = view.world.weather;
  hud.appendChild(h("span", "muted", "天气：" + (WEATHER_NAME[weather] || weather)
    + (weather !== "none" ? fmt("（还有 %d 次轮末）", view.world.weather_remaining) : "")));
  [view.you, view.opponent].sort((a, b) => a.id - b.id).forEach(player => {
    hud.appendChild(h("span", SIDE_CLASS[player.id], fmt("%s AP %d · CP %d%s%s", SIDE_NAME[player.id], player.ap,
      player.cp, publicPowers(player), player.ended ? "（已结束）" : "")));
    hud.appendChild(apBar(player));
  });
  hud.appendChild(h("span", "spacer"));
  hud.appendChild(h("span", "notice", data.notice));
  hud.appendChild(leaveButton());
  return hud;
}

function apBar(player) {
  const bar = h("span", "apbar");
  bar.title = "本轮剩余的 AP";
  for (let index = 0; index < Math.max(6, player.ap); index += 1) {
    bar.appendChild(h("i", index < player.ap ? "on " + SIDE_CLASS[player.id] : ""));
  }
  return bar;
}

function battleRoster(data) {
  const view = data.view;
  const panel = h("div", "panel roster");
  const units = view.own_units.slice(0, 6);
  panel.appendChild(h("h3", "", fmt("己方伙伴 %d/6 激活", units.filter(unit => unit.life === "ACTIVE").length)));
  units.forEach(unit => {
    const clickable = unit.life !== "DEFEATED" && unit.position !== null;
    const row = h("div", "row" + (clickable ? " clickable" : "") + (unit.life === "DEFEATED" ? " dead" : "")
      + (UI.selected === unit.id ? " selected" : ""));
    row.appendChild(img("/img/icon/" + unit.species_id + ".png"));
    const box = h("div");
    box.appendChild(h("div", "name", unit.name + (unit.life === "DEFEATED" ? "（击倒）" : "")));
    box.appendChild(h("div", "detail", fmt("%s · %s · HP %d/%d", LIFE_NAME[unit.life] || unit.life,
      unit.position === null ? "位置未知" : tileName(unit.position), unit.hp, unit.max_hp)));
    row.appendChild(box);
    if (clickable) {
      row.onclick = () => { UI.selected = unit.id; UI.chosenGroup = null; closeBubble(); render(LAST.data); };
    }
    panel.appendChild(row);
  });
  const victory = h("div", "victory");
  ((data.victory && data.victory.sides) || []).forEach(side => {
    victory.appendChild(h("div", "muted small", fmt("%s %s · 遗迹 %d · 击倒 %d · RP %s", SIDE_NAME[side.side],
      side.declaration, side.relics, side.defeated, side.rp)));
  });
  panel.appendChild(victory);
  return panel;
}

function unitAt(data, tile) {
  return ((data.board && data.board.units) || []).find(unit => unit.position === tile) || null;
}

/* 不用先点按钮、棋盘上直接点的命令：战斗惯性的免费移动 */
function directOptions(data, tile) {
  return (data.options || []).filter(o => o.kind === "CHOOSE" && o.route === "momentum"
    && o.choice_ids[0] !== "skip" && Number(o.choice_ids[0]) === tile);
}

function hoveredOptions(data) {
  if (UI.hoverTile === null) return [];
  if (UI.chosenGroup) return UI.chosenGroup.filter(o => o.tile === UI.hoverTile);
  return directOptions(data, UI.hoverTile);
}

/* 操作标记：每一格一组类名（角框 / 描边 / 底色），语法与桌面 board_view 一致 */
function marksFor(data) {
  const marks = {};
  if (data.phase === "DEPLOY") return deployHighlights(data);
  if (data.phase === "DRAFT") return marks;
  (data.options || []).forEach(option => {
    if (option.kind === "CHOOSE" && option.route === "momentum" && option.choice_ids[0] !== "skip") {
      marks[Number(option.choice_ids[0])] = ["brackets", "cyan", "tint-move"];
    }
  });
  (UI.chosenGroup || []).forEach(option => {
    if (option.tile !== null) marks[option.tile] = HIGHLIGHT[option.kind] || ["brackets", "gold"];
  });
  // 悬停的那一格：把它对应的命令的作用范围标出来（整条路径 / 技能覆盖 / 侦察的几格）
  const hovered = hoveredOptions(data);
  if (hovered.length) {
    const moving = hovered[0].kind === "MOVE";
    hovered[0].footprint.forEach(tile => {
      if (marks[tile] === undefined) marks[tile] = moving ? ["foot"] : ["outline-coral", "tint-target"];
    });
  }
  return marks;
}

function applyHighlights(data) {
  const grid = document.querySelector("#screen .board");
  if (!grid) return;
  const marks = marksFor(data);
  grid.querySelectorAll(".cell").forEach(cell => {
    cell.querySelectorAll(".hl, .badge-fu").forEach(el => el.remove());
    const tile = Number(cell.dataset.tile);
    const mark = marks[tile];
    if (mark) {
      const el = h("i", "hl " + mark.join(" "));
      if (mark.indexOf("brackets") >= 0) el.appendChild(h("i"));
      cell.appendChild(el);
    }
    if (data.phase === "DEPLOY" && UI.dTile === tile && !deployWaiting(data)) cell.appendChild(h("div", "badge-fu", "伏"));
  });
  drawPaths(data, grid);
}

/* 悬停的移动命令：把实际路径画成一条线（终点一个圆点）。坐标取格子此刻的真实位置。 */
function drawPaths(data, grid) {
  const frame = grid.parentElement;
  const svg = frame.querySelector("svg.paths");
  if (!svg) return;
  while (svg.firstChild) svg.removeChild(svg.firstChild);
  const hovered = hoveredOptions(data);
  if (!hovered.length || !hovered[0].path || !hovered[0].path.length) return;
  const option = hovered[0];
  const unit = ((data.board && data.board.units) || []).find(item => item.key === "own:" + option.unit_id
    && item.position !== null);
  if (!unit) return;
  const origin = frame.getBoundingClientRect();
  const centers = [unit.position].concat(option.path).map(tile => {
    const cell = grid.querySelector('.cell[data-tile="' + tile + '"]');
    if (!cell) return null;
    const box = cell.getBoundingClientRect();
    return [(box.left + box.width / 2) - origin.left, (box.top + box.height / 2) - origin.top];
  });
  if (centers.some(point => point === null)) return;
  svg.setAttribute("width", String(origin.width));
  svg.setAttribute("height", String(origin.height));
  const line = document.createElementNS("http://www.w3.org/2000/svg", "polyline");
  line.setAttribute("points", centers.map(point => point[0].toFixed(1) + "," + point[1].toFixed(1)).join(" "));
  line.setAttribute("class", "pathline");
  svg.appendChild(line);
  const last = centers[centers.length - 1];
  const dot = document.createElementNS("http://www.w3.org/2000/svg", "circle");
  dot.setAttribute("cx", last[0].toFixed(1));
  dot.setAttribute("cy", last[1].toFixed(1));
  dot.setAttribute("r", "4");
  dot.setAttribute("class", "pathdot");
  svg.appendChild(dot);
}

function hoverTile(data, tile) {
  if (UI.hoverTile === tile) return;
  UI.hoverTile = tile;
  applyHighlights(data);
  const top = document.querySelector("#screen .console-top");
  if (top) { top.innerHTML = ""; fillConsoleTop(top, data); }
}

/* 右栏上半：悬停的目标预览 > 选中的单位 > 悬停格的情报 > 提示（与桌面版单位面板同一个优先级） */
function fillConsoleTop(top, data) {
  const view = data.view;
  const preview = UI.pendingOption ? [] : hoveredOptions(data);
  if (preview.length && UI.chosenGroup) {
    const lines = String(preview[0].bubble || fmt("%s · %s", preview[0].title, preview[0].cost)).split("\n");
    top.appendChild(h("div", "gold", "悬停预览：" + lines[0]));
    lines.slice(1).forEach(line => top.appendChild(h("div", "muted small", line)));
    return;
  }
  const unit = UI.selected !== null ? view.own_units.find(item => item.id === UI.selected) : null;
  if (unit) { unitBlock(top, data, unit); return; }
  if (UI.hoverTile !== null && (data.intel || [])[UI.hoverTile]) {
    top.appendChild(h("div", "muted", data.intel[UI.hoverTile]));
    return;
  }
  top.appendChild(h("div", "", "点击己方单位下令；悬停看情报"));
}

function unitBlock(box, data, unit) {
  const head = h("div", "unit-head");
  head.appendChild(img("/img/icon/" + unit.species_id + ".png"));
  const namebox = h("div");
  namebox.appendChild(h("div", "name", unit.name));
  namebox.appendChild(h("div", "muted small", fmt("%s · %s · %s", typesText(unit.types), roleText(unit.role),
    movementName(unit.movement))));
  namebox.appendChild(h("div", SIDE_CLASS[data.viewer], fmt("%s · %s", SIDE_NAME[data.viewer], LIFE_NAME[unit.life] || unit.life)));
  head.appendChild(namebox);
  box.appendChild(head);
  const row = h("div", "hp-row");
  const bar = h("div", "hp");
  const fill = h("i");
  const ratio = unit.max_hp ? Math.max(0, Math.min(1, unit.hp / unit.max_hp)) : 0;
  fill.style.width = (ratio * 100) + "%";
  fill.style.background = ratio > 0.6 ? "var(--green)" : ratio > 0.3 ? "#f4d03f" : "var(--coral)";
  bar.appendChild(fill);
  row.appendChild(bar);
  row.appendChild(h("span", "small", fmt("HP %d/%d", unit.hp, unit.max_hp)));
  box.appendChild(row);
  box.appendChild(h("div", "muted small", fmt("EP %d/%d · XP %d · RP %d · ATK %d · ARM %d · MOV %d", unit.ep, unit.max_ep,
    unit.xp, unit.rp, unit.atk, unit.arm, unit.mov)));
  const statuses = (unit.statuses || []).map(kind => STATUS_NAME[kind] || kind).join("、");
  box.appendChild(h("div", "muted small", fmt("本轮主动行动 %d 次 · 护盾 %d%s", unit.active_actions, unit.shield,
    statuses ? " · 异常：" + statuses : "")));
  if (unit.evolves && unit.evolves.length && !unit.eviolite) {
    box.appendChild(h("div", "muted small", "可进化：" + unit.evolves.map(item => item.name).join("、")));
  } else if (unit.eviolite) {
    box.appendChild(h("div", "muted small", "装备着进化辉石：不能进化"));
  }
  const skills = h("div", "skills");
  (unit.skills || []).forEach(skill => {
    const info = nameOf("skill_info", skill.id);
    skills.appendChild(h("div", "small", (skill.name || (info && info.name) || skill.id) + (skill.exclusive ? "（专属）" : "")
      + "：" + ((info && info.line) || "")));
  });
  box.appendChild(skills);
}

function sameGroup(data, option) {
  return (data.options || []).filter(o => o.kind === option.kind && o.unit_id === option.unit_id
    && (o.skill_id || null) === (option.skill_id || null));
}

function actionLabel(option, group) {
  if (option.kind === "DISCARD_FOR_ENERGY") return "弃牌充能";
  if (option.kind === "LEARN" && group.length > 1) return "使用学习机";
  return option.title;
}

function battleConsole(data) {
  const console_ = h("div", "panel console");
  const top = h("div", "console-top");
  fillConsoleTop(top, data);
  console_.appendChild(top);
  // END 单独画在底边；CHOOSE 由遮罩 / 棋盘直接点处理；PLAY_CARD 从下方手牌区点，不在行动栏里重复列
  const skipInBar = kind => kind === "CHOOSE" || kind === "END" || kind === "PLAY_CARD";
  const mine = UI.selected === null ? [] : (data.options || []).filter(o => o.unit_id === UI.selected && !skipInBar(o.kind));
  const player = (data.options || []).filter(o => o.unit_id === null && !skipInBar(o.kind));
  const end = (data.options || []).find(o => o.kind === "END");
  console_.appendChild(h("div", "muted small hintline", UI.selected === null ? "点棋盘上的己方单位（或左边名单里的一行），这里列出它能做的行动"
    : UI.chosenGroup ? "选择目标：点高亮的格；Esc / 右键取消" : "点一个行动：要在棋盘上选目标的会高亮合法的格（手牌在下方直接点）"));
  const actions = h("div", "actions");
  const seen = {};
  mine.concat(player).forEach(option => {
    const key = (option.unit_id === null ? "p" : "u") + "|" + option.kind + "|" + (option.skill_id || "");
    if (seen[key]) return;
    seen[key] = true;
    const group = sameGroup(data, option);
    const label = actionLabel(option, group);
    const active = !!UI.chosenGroup && UI.chosenGroup.some(o => o.id === option.id);
    const button = h("button", active ? "active" : "");
    button.appendChild(h("span", "", label));
    button.appendChild(h("span", "cost", option.cost));
    button.title = option.detail || "";
    button.onclick = () => chooseGroup(data, option, label);
    actions.appendChild(button);
  });
  const skip = (data.options || []).find(o => o.kind === "CHOOSE" && o.route === "momentum" && o.choice_ids[0] === "skip");
  if (skip) {
    const button = h("button", "danger", "跳过免费移动");
    button.onclick = () => askOption(data, skip);
    actions.appendChild(button);
  }
  console_.appendChild(actions);
  const baseline = h("div", "baseline");
  if (end) {
    const button = h("button", "danger wide", "结束轮次");
    button.title = "结束后本轮不能再行动，剩下的 AP 不保留";
    button.onclick = () => askOption(data, end);
    baseline.appendChild(button);
  }
  console_.appendChild(baseline);
  return console_;
}

/* 点了一个行动。要在棋盘上选目标的：高亮合法的格；不用点格的（蓄力、警戒、自身技能……）：
   只有一种做法就直接进确认气泡，有几种就先选做法。 */
function chooseGroup(data, option, label) {
  const group = sameGroup(data, option);
  if (!group.some(o => o.tile !== null)) {
    if (group.length === 1) askOption(data, group[0]);
    else pickOneOf(data, (label || option.title) + "：选一种做法", group);
    return;
  }
  UI.chosenGroup = group;
  closeBubble();
  render(LAST.data);
}

function battleBottom(data) {
  const view = data.view;
  const band = h("div", "bottom");
  const hand = h("div", "panel hand");
  const head = h("div", "hand-head");
  head.appendChild(h("span", "", "手牌"));
  head.appendChild(h("span", "muted small", fmt("手牌 %d/%d · 碎片 ×%d · 牌库 %d · 弃牌 %d", view.you.hand.length,
    view.meta.hand_limit, view.you.fragments, view.cards.deck_count, view.cards.discard.length)));
  hand.appendChild(head);
  const cards = h("div", "cards");
  (view.you.hand || []).forEach(card => {
    const el = h("div", "card");
    el.appendChild(h("div", "card-name", card.name));
    el.appendChild(h("div", "muted small", fmt("%d AP · %s", card.ap, KIND_NAME[card.kind] || card.kind)));
    el.title = fmt("种类：%s\n%s", KIND_NAME[card.kind] || card.kind, card.desc || "");
    el.onclick = () => useCard(data, card);
    cards.appendChild(el);
  });
  hand.appendChild(cards);
  hand.appendChild(h("div", "muted small res", (data.discard || []).length ? "弃牌堆：" + data.discard.join("、") : ""));
  band.appendChild(hand);
  const log = h("div", "panel log");
  log.appendChild(h("div", "", "战报"));
  const lines = h("div", "lines");
  (data.log || []).forEach(text => { lines.appendChild(h("div", "", text)); });
  lines.scrollTop = lines.scrollHeight;
  log.appendChild(lines);
  band.appendChild(log);
  return band;
}

function useCard(data, card) {
  const group = (data.options || []).filter(o => o.card_instance_id === card.instance);
  if (!group.length) { toast("这张牌现在没有能用的方式"); return; }
  if (group.length === 1) askOption(data, group[0]);
  else pickOneOf(data, fmt("用「%s」：选一种用法", card.name), group);
}

/* ---------- 棋盘 ---------- */
function boardFrame(data) {
  const frame = h("div", "boardwrap");
  frame.appendChild(renderBoard(data));
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "paths");
  frame.appendChild(svg);
  return frame;
}

function renderBoard(data) {
  const board = data.board || { tiles: [], units: [], ghosts: [] };
  const grid = h("div", "board");
  const unitByTile = {};
  board.units.forEach(unit => { if (unit.position !== null) unitByTile[unit.position] = unit; });
  const ghostByTile = {};
  board.ghosts.forEach(ghost => { ghostByTile[ghost[1]] = ghost; });
  board.tiles.forEach(tile => {
    const cell = h("div", "cell t-" + tile.terrain + (tile.dark ? " dark" : ""));
    cell.dataset.tile = tile.id;
    if (tile.owner !== null && (tile.terrain === "relic" || tile.terrain === "core")) {
      cell.appendChild(h("i", "claimed " + SIDE_CLASS[tile.owner]));
    }
    if (tile.field && FIELD_LABEL[tile.field.kind]) cell.appendChild(h("div", "fieldmark", FIELD_LABEL[tile.field.kind]));
    if (tile.dark) cell.appendChild(h("div", "mark" + (tile.glyph === "?" ? " q" : " intel-mark"), tile.glyph || "?"));
    const ghost = ghostByTile[tile.id];
    if (ghost && !unitByTile[tile.id]) {
      const el = h("div", "ghost");
      el.appendChild(h("i", "circle"));
      el.appendChild(h("div", "label", ghost[2] + " " + ghost[0]));
      cell.appendChild(el);
    }
    const unit = unitByTile[tile.id];
    if (unit) cell.appendChild(renderUnit(unit));
    if (tile.terrain !== "plain") cell.appendChild(h("div", "coord", TERRAIN_LABEL[tile.terrain] || ""));
    const intel = (data.intel || [])[tile.id];
    if (intel) cell.title = intel;
    cell.onclick = () => { UI.hoverTile = tile.id; boardClick(data, tile.id); };
    cell.onmouseenter = () => hoverTile(data, tile.id);
    grid.appendChild(cell);
  });
  grid.onmouseleave = () => hoverTile(data, null);
  return grid;
}

function renderUnit(unit) {
  const el = h("div", "unit" + (unit.dormant ? " dormant" : ""));
  el.dataset.key = unit.key;
  el.appendChild(h("i", "base " + (unit.known ? SIDE_CLASS[unit.owner] : "unknown")));
  if (unit.known && unit.species_id) {
    const src = "/img/pkm/" + unit.species_id + ".gif";
    const sprite = SPRITES[unit.key];
    if (sprite && sprite.getAttribute("src") === src) el.appendChild(sprite);
    else { const fresh = img(src); SPRITES[unit.key] = fresh; el.appendChild(fresh); }
  } else {
    el.appendChild(h("i", "silhouette"));
  }
  el.appendChild(h("div", "token " + SIDE_CLASS[unit.owner], unit.token || (unit.owner === 0 ? "蓝" : "红")));
  if (unit.max_hp > 0) {
    const bar = h("div", "hp");
    const fill = h("i");
    const ratio = Math.max(0, Math.min(1, unit.hp / unit.max_hp));
    fill.style.width = (ratio * 100) + "%";
    fill.style.background = ratio > 0.6 ? "#58d68d" : ratio > 0.3 ? "#f4d03f" : "#ec7063";
    bar.appendChild(fill);
    el.appendChild(bar);
  }
  if (unit.ep || unit.max_ep) {
    el.appendChild(h("div", "ep", "◆".repeat(unit.ep) + "◇".repeat(Math.max(0, unit.max_ep - unit.ep))));
  }
  if (unit.shield) el.appendChild(h("div", "shield", fmt("盾%d", unit.shield)));
  if (unit.dormant) el.appendChild(h("div", "sleep", "休眠"));
  const tags = h("div", "st");
  (unit.statuses || []).slice(0, 4).forEach(kind => {
    if (STATUS_TAG[kind]) tags.appendChild(h("b", "", STATUS_TAG[kind]));
  });
  if (tags.children.length) el.appendChild(tags);
  if (UI.selected !== null && unit.key === "own:" + UI.selected) {
    const ring = h("i", "ring " + SIDE_CLASS[unit.owner]);
    ring.appendChild(h("i"));
    el.appendChild(ring);
  }
  return el;
}

function boardLegend(data) {
  const terrains = {};
  (data.view.tiles || []).forEach(tile => { terrains[tile.terrain] = true; });
  const parts = Object.keys(TERRAIN_LABEL).filter(key => terrains[key])
    .map(key => TERRAIN_LABEL[key] + " " + TERRAIN_NAME[key]);
  return "? 未知暗格　线索：生 生命反应 · 能 能量反应 · 电 电磁反应 · 物 物资 · 无 无反应　"
    + "已识别：物 道具 · 片 成长资源 · 隙 裂隙 · 危 危险 · 空 空格　地形：" + parts.join(" · ");
}

/* ---------- 逐层退回（Esc / 右键） ---------- */
function cancelSelection() {
  if (picker) { picker = false; $overlay().hidden = true; render(LAST.data); return; }
  if (UI.pendingOption) { closeBubble(); render(LAST.data); return; }
  if (UI.chosenGroup) { UI.chosenGroup = null; render(LAST.data); return; }
  if (UI.dTile !== null) { UI.dTile = null; render(LAST.data); return; }
  if (UI.dUnit !== null) { UI.dUnit = null; render(LAST.data); return; }
  if (UI.dStart !== null) { UI.dStart = null; render(LAST.data); return; }
  if (UI.selected !== null) { UI.selected = null; render(LAST.data); }
}

function boardClick(data, tile) {
  if (data.state !== "ACTING" || UI.busy) return;
  if (UI.pendingOption) {
    if (UI.pendingOption.tile === tile) commit(data, UI.pendingOption);   // 再点一次同一格 = 确认
    else cancelSelection();
    return;
  }
  if (UI.chosenGroup) {
    const hits = UI.chosenGroup.filter(option => option.tile === tile);
    if (hits.length === 1) { askOption(data, hits[0]); return; }
    if (hits.length > 1) { pickOneOf(data, "这一格有几种做法", hits); return; }
    UI.chosenGroup = null;                 // 点了目标以外的格：取消这个行动
    render(LAST.data);
    return;
  }
  if (data.phase === "DEPLOY") { deployClick(data, tile); return; }
  if (data.phase !== "DRAFT") {
    const direct = directOptions(data, tile);
    if (direct.length === 1) { askOption(data, direct[0]); return; }
    if (direct.length > 1) { pickOneOf(data, "这一格有几种做法", direct); return; }
    const unit = unitAt(data, tile);
    if (unit && unit.key.indexOf("own:") === 0) {
      UI.selected = Number(unit.key.slice(4));
      render(LAST.data);
      return;
    }
  }
  if (UI.selected !== null) { UI.selected = null; render(LAST.data); }
}

function deployClick(data, tile) {
  if (deployWaiting(data)) return;
  if (UI.dStart === null) {
    if (deployStarts(data).indexOf(tile) >= 0) { UI.dStart = tile; render(LAST.data); }
  } else if (UI.dUnit !== null && deployTilesFor(data, UI.dStart, UI.dUnit).indexOf(tile) >= 0) {
    UI.dTile = tile;
    render(LAST.data);
  }
}

/* ---------- 结算 ---------- */
function renderResult(screen, data) {
  const result = data.result || {};
  const wrap = h("div", "panel result");
  const head = h("div", "result-head");
  head.appendChild(h("div", "headline", result.headline || "对局结束"));
  head.appendChild(h("div", "muted small", fmt("seed %d · 这一局的全知最终局面；回放与存档在桌面版里",
    data.seed !== undefined ? data.seed : "—")));
  const buttons = h("div", "row");
  const again = h("button", "primary", "回到主菜单");
  again.onclick = async () => { await post("/api/leave"); refreshSoon(); };
  buttons.appendChild(again);
  head.appendChild(buttons);
  wrap.appendChild(head);
  const body = h("div", "result-body");
  const tables = h("div", "tables");
  ["蓝方", "红方"].forEach((name, side) => {
    const panel = h("div");
    panel.appendChild(h("div", SIDE_CLASS[side], name + "阵容"));
    const table = h("table");
    const row = h("tr");
    ["名字", "定位", "状态", "位置", "XP", "RP"].forEach(label => row.appendChild(h("th", "", label)));
    table.appendChild(row);
    ((result.rosters || [])[side] || []).forEach(line => {
      const tr = h("tr");
      line.forEach(value => tr.appendChild(h("td", "", String(value))));
      table.appendChild(tr);
    });
    panel.appendChild(table);
    tables.appendChild(panel);
  });
  body.appendChild(tables);
  const frame = h("div", "boardwrap result-board");
  frame.appendChild(renderBoard({ board: result.board || { tiles: [], units: [], ghosts: [] } }));
  body.appendChild(frame);
  wrap.appendChild(body);
  screen.appendChild(wrap);
}

/* ---------- 全局交互状态与键盘 ---------- */
const UI = {
  selected: null,            // 选中的己方单位 ID
  selectedFor: undefined,    // 选它时的观看者：换了观看者就清掉
  chosenGroup: null,         // 选中的行动（一组合法命令）
  pendingOption: null,       // 确认气泡里的命令
  busy: false,               // 一条命令提交途中
  hoverTile: null,
  draftSel: null,            // 选秀选中的槽
  dStart: null, dUnit: null, dTile: null,   // 部署三步
  viewKey: null, viewer: null,
  deployReset() { this.dStart = null; this.dUnit = null; this.dTile = null; }
};

function handoffShowing() {
  return !($overlay().hidden) && !!(LAST.data && LAST.data.handoff);
}

document.addEventListener("keydown", event => {
  if (event.repeat) return;
  const tag = (event.target && event.target.tagName) || "";
  const onControl = tag === "BUTTON" || tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA";
  if (event.key === "Escape") { cancelSelection(); return; }
  if (onControl) return;                   // 焦点在按钮 / 输入框上：回车交给它自己
  if (event.key === "Enter") {
    if (UI.pendingOption) commit(LAST.data, UI.pendingOption);
    else if (handoffShowing()) { post("/api/handoff"); refreshSoon(); }
    else if (LAST.data && LAST.data.await === "present_done") { post("/api/present_done"); refreshSoon(); }
  } else if (event.key === " " && handoffShowing()) {
    event.preventDefault();
    post("/api/handoff");
    refreshSoon();
  }
});

document.addEventListener("contextmenu", event => {
  if (picker || UI.pendingOption || UI.chosenGroup || UI.dStart !== null || UI.selected !== null) {
    event.preventDefault();
    cancelSelection();
  }
});

window.addEventListener("resize", () => { if (LAST.data) applyHighlights(LAST.data); });

setInterval(tick, 400);
tick();
