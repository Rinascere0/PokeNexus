/* PokéNexus 网页版的前端：把服务端给的状态画出来，把点击翻译成"合法命令表里的编号"。
   页面不做任何规则判断：合法目标、费用、预览文字全部来自 /api/state（服务端用桌面版同一套
   非 Qt 层算好）。这里仅有的"知识"是绘制用的静态小表（地形标注字、异常与场地的标注、
   高亮配色），与桌面版 theme.py / tile_painter.py 的表一一对应，两边一起改。 */

"use strict";

/* ---------- 静态小表（与桌面版同一套，改动要两边同步） ---------- */
const TERRAIN_LABEL = { grass: "草", high: "台", water: "水", bridge: "桥", relic: "遗", core: "核", wall: "壁" };
const TERRAIN_NAME = { plain: "平地", grass: "草丛", high: "高台", water: "水域", bridge: "桥梁",
                       relic: "遗迹", core: "核心", wall: "岩壁" };
const FIELD_LABEL = { fire: "火", wet: "湿", grass: "草", smoke: "烟", ice: "冰" };
const STATUS_TAG = { burn: "灼", poison: "毒", electrified: "电", bind: "缚", freeze: "冻", sleep: "眠",
                     taunt: "嘲", weaken: "虚", mark: "标", leech: "寄", protect: "守" };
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

function img(src, cls) {
  const el = h("img", cls);
  el.src = src;
  el.alt = "";
  return el;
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

function sideSpan(side) {
  const el = h("span", SIDE_CLASS[side], SIDE_NAME[side]);
  return el;
}

/* ---------- 轮询 ---------- */
let LAST = { key: null };

async function tick() {
  let data;
  try {
    const resp = await fetch("/api/state");
    data = await resp.json();
  } catch (err) {
    return;                                        // 服务暂时不在：保持画面，下一轮再试
  }
  const options = data.options || [];
  const key = [data.state, data.phase, (data.view && data.view.meta.revision) || 0, options.length,
               (data.log || []).length, data.notice, data.await || "", JSON.stringify(data.handoff || null),
               JSON.stringify(data.reveal || null)].join("|");
  if (key === LAST.key) return;
  LAST = { key, data };
  render(data);
}

function refreshSoon() {
  LAST = { key: null };
  setTimeout(tick, 120);
}

/* ---------- 总渲染 ---------- */
function render(data) {
  const screen = $screen();
  const overlay = $overlay();
  overlay.hidden = true;
  overlay.className = "overlay";
  overlay.innerHTML = "";
  closeBubble();
  screen.innerHTML = "";
  if (data.state === "IDLE") { renderMenu(screen); return; }
  if (data.state === "FINISHED") { renderResult(screen, data); return; }
  if (data.handoff) { renderHandoff(overlay, data.handoff); }
  else if (data.await === "present_done" && data.reveal) { renderReveal(overlay, data.reveal); }
  else if (data.choices) { renderChoice(overlay, data); }
  if (data.phase === "DRAFT") renderDraft(screen, data);
  else if (data.phase === "DEPLOY") renderDeploy(screen, data);
  else renderBattle(screen, data);
}

/* ---------- 主菜单 ---------- */
function renderMenu(screen) {
  const box = h("div", "panel menu center");
  const form = h("div", "form");
  form.appendChild(h("div", "head", "PokéNexus · 宝可梦超融合战棋"));
  form.appendChild(h("div", "muted small", "9×9 · 每方 6 只 · 12 轮；网页版与人机/热座对局"));
  const mode = h("select");
  [["ai", "人机对局（你执一方，AI 执另一方）"], ["hotseat", "本地双人（热座，换人出交接遮罩）"],
   ["watch", "观战（AI 对 AI，坐在蓝方位置看）"]].forEach(([value, text]) => {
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
  const rows = [["模式", mode], ["执子（人机时）", side], ["自动拦截（双方）", intercept], ["seed（调试）", seed]];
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

/* ---------- 交接遮罩 / 暗牌揭示 ---------- */
function renderHandoff(overlay, handoff) {
  overlay.hidden = false;
  overlay.appendChild(h("div", "", "请把设备交给 " + (SIDE_NAME[handoff.to] || "下一位")));
  const button = h("button", "primary", "我准备好了（继续）");
  button.onclick = async () => { await post("/api/handoff"); refreshSoon(); };
  overlay.appendChild(button);
  if (handoff.reveal) overlay.appendChild(h("div", "muted small", "确认后只向你一个人揭示刚选中的暗牌"));
}

function renderReveal(overlay, reveal) {
  overlay.hidden = false;
  const box = h("div", "box");
  box.appendChild(h("div", "gold", "你选中了 " + reveal.name));
  box.appendChild(h("div", "muted", "这是只给你一个人看的：确认之前，对面看不到它。"));
  box.appendChild(h("div", "", "HP %d · ATK %d · ARM %d · MOV %d".replace("%d", reveal.stats.hp)
    .replace("%d", reveal.stats.atk).replace("%d", reveal.stats.arm).replace("%d", reveal.stats.mov)));
  const button = h("button", "primary", "知道了");
  button.onclick = async () => { await post("/api/present_done"); refreshSoon(); };
  box.appendChild(button);
  overlay.appendChild(box);
}

/* ---------- 选择框（强化三选一 / 裂隙） ---------- */
function unitNameMap(data) {
  const names = {};
  (data.view.own_units || []).forEach(unit => { names[unit.id] = unit.name; });
  return names;
}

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
  const kind = data.choices;
  const groups = choiceGroups(data);
  const augment = data.view.augment;
  let candidates;
  if (kind === "augment") {
    candidates = augment.candidates.map(item => ({ id: item.id, name: item.name, desc: item.desc }));
  } else {
    const rules = (data.view.pending && data.view.pending.context && data.view.pending.context.candidates) || [];
    candidates = rules.map(id => ({ id: id, name: "裂隙强化", desc: "" }));
    candidates.unshift({ id: "skip", name: "放弃裂隙", desc: "不拿这个强化" });
  }
  const box = h("div", "box");
  box.appendChild(h("div", "gold", kind === "augment"
    ? "第 %d 轮强化：三选一（选完等另一方）".replace("%d", data.view.meta.round) : "发现裂隙：选一个强化，或者放弃"));
  const names = unitNameMap(data);
  candidates.forEach(candidate => {
    const variants = groups[candidate.id] || [];
    const line = h("div", "choice");
    line.appendChild(h("div", "", candidate.name));
    if (candidate.desc) line.appendChild(h("div", "muted small", candidate.desc));
    line.onclick = () => {
      if (variants.length <= 1) {
        if (variants.length === 1) askOption(data, variants[0]);
        return;
      }
      pickVariant(data, candidate, variants, names);
    };
    box.appendChild(line);
  });
  overlay.hidden = false;
  overlay.className = "overlay modal";
  overlay.appendChild(box);
}

function pickVariant(data, candidate, variants, names) {
  const overlay = $overlay();
  overlay.hidden = false;
  overlay.className = "overlay modal";
  const box = h("div", "box");
  box.appendChild(h("div", "gold", candidate.name + "：指定给谁？"));
  variants.forEach(option => {
    const units = option.choice_ids.filter(id => id.indexOf("unit:") === 0)
      .map(id => names[Number(id.slice(5))] || id);
    const line = h("div", "choice");
    line.appendChild(h("div", "", units.length ? "指定给 " + units.join("、") : "不用指定单位"));
    line.appendChild(h("div", "muted small", option.cost));
    line.onclick = () => askOption(data, option);
    box.appendChild(line);
  });
  overlay.innerHTML = "";
  overlay.appendChild(box);
}

/* ---------- 确认气泡 / 一格多种做法 ---------- */
let bubble = null;

function closeBubble() {
  if (bubble) { bubble.remove(); bubble = null; }
  UI.pendingOption = null;
}

function askOption(data, option) {
  closeBubble();
  UI.pendingOption = option;
  bubble = h("div", "bubble");
  bubble.appendChild(h("div", "", option.bubble || (option.title + " · " + option.cost)));
  const row = h("div", "row");
  const ok = h("button", "primary", "确认（回车）");
  const no = h("button", "", "取消（Esc）");
  ok.onclick = () => commit(data, option);
  no.onclick = () => { closeBubble(); render(LAST.data); };
  row.appendChild(ok);
  row.appendChild(no);
  bubble.appendChild(row);
  document.getElementById("app").appendChild(bubble);
}

async function commit(data, option) {
  const result = await post("/api/action", { id: option.id, revision: data.view.meta.revision });
  if (!result.ok) toast(result.error || "这条命令现在不能执行");
  UI.chosenGroup = null;
  UI.selected = null;
  closeBubble();
  refreshSoon();
}

/* ---------- 选秀 ---------- */
function renderDraft(screen, data) {
  const view = data.view;
  const draft = view.draft;
  UI.selected = null;
  const wrap = h("div", "draft");
  const mine = rosterSide("blue", "蓝方阵容", draft.your_picks, draft.slots, "你的选择：");
  const pool = h("div", "poolwrap");
  const orderbar = h("div", "orderbar");
  draft.order.forEach((side, index) => {
    const cell = h("span", side === 0 ? "blue" : "red", side === 0 ? "蓝" : "红");
    if (index === draft.index) { cell.classList.add("now"); cell.style.background = side === 0 ? "var(--blue)" : "var(--red)"; cell.style.color = "#10141c"; }
    else if (index < draft.index) cell.classList.add("done");
    orderbar.appendChild(cell);
  });
  pool.appendChild(orderbar);
  const grid = h("div", "pool");
  const pickable = data.state === "ACTING" && draft.current_player === data.viewer;
  draft.slots.forEach(slot => {
    grid.appendChild(slotCard(slot, pickable && slot.owner === null, data));
  });
  pool.appendChild(grid);
  const theirs = rosterSide("red", "红方阵容", draft.opponent_picks, draft.slots, "对方已选：");
  wrap.appendChild(mine);
  wrap.appendChild(pool);
  wrap.appendChild(theirs);
  screen.appendChild(wrap);
  const bottom = h("div", "baseline");
  const confirm = h("button", "primary", "就选这张");
  confirm.disabled = UI.draftSel === null;
  confirm.onclick = () => {
    const option = (data.options || []).find(o => o.kind === "DRAFT_PICK" && o.payload && Number(o.payload.slot) === UI.draftSel);
    if (option) commit(data, option);
  };
  bottom.appendChild(h("span", "muted small",
    "第 %d / 12 手 · 轮到 %s".replace("%d", Math.min(draft.index + 1, 12))
      .replace("%s", SIDE_NAME[draft.current_player] || "—")));
  bottom.appendChild(h("span", "muted small", "单击只选中；确认后不可重选"));
  const spacer = h("span");
  spacer.style.flex = "1";
  bottom.appendChild(spacer);
  bottom.appendChild(confirm);
  screen.appendChild(bottom);
}

function rosterSide(cls, title, picks, slots, prefix) {
  const panel = h("div", "panel rosterside");
  const byId = {};
  slots.forEach(slot => { byId[slot.unit_id] = slot; });
  const head = h("h3", cls, "%s %d/6".replace("%s", title).replace("%d", picks.length));
  panel.appendChild(head);
  for (let index = 0; index < 6; index += 1) {
    const slot = h("div", "slot");
    if (index < picks.length) {
      const picked = byId[picks[index]];
      const name = picked.species_id ? picked.name : "暗牌";
      slot.appendChild(h("div", "", name));
      slot.appendChild(h("div", "muted small", "%s · %s".replace("%s", (picked.types || []).join("／"))
        .replace("%s", picked.role || "")));
    } else {
      slot.appendChild(h("div", "muted", "— 待选 —"));
    }
    panel.appendChild(slot);
  }
  panel.appendChild(h("div", "muted small", prefix + (picks.length ? "" : "—")));
  return panel;
}

function slotCard(slot, pickable, data) {
  const card = h("div", "slotcard" + (pickable ? " pickable" : "") + (UI.draftSel === slot.unit_id ? " selected" : ""));
  const head = h("div", "head");
  if (slot.species_id) {
    head.appendChild(img("/img/icon/" + slot.species_id + ".png"));
    const namebox = h("div");
    namebox.appendChild(h("div", "", slot.name));
    namebox.appendChild(h("div", "muted small", (slot.types || []).join("／") + " · " + (slot.role || "")
      + " · " + movementName(slot.movement)));
    head.appendChild(namebox);
  } else {
    head.appendChild(h("div", "gold", "？ 暗牌"));
    head.appendChild(h("div", "muted small", (slot.types || []).join("／") + " · " + (slot.role || "")
      + " · " + movementName(slot.movement)));
  }
  card.appendChild(head);
  if (slot.species_id) {
    card.appendChild(h("div", "stats", "HP %d · ATK %d · ARM %d · MOV %d"
      .replace("%d", slot.stats.hp).replace("%d", slot.stats.atk).replace("%d", slot.stats.arm)
      .replace("%d", slot.stats.mov)));
    card.appendChild(h("div", "muted small", "技能：" + (slot.skills || []).join("、")));
  } else {
    card.appendChild(h("div", "muted small", "选中后只有你知道它是谁"));
  }
  if (slot.owner !== null) {
    const owner = h("div", sideSpan(slot.owner).className, SIDE_NAME[slot.owner] + " 已选");
    card.appendChild(owner);
  }
  if (pickable) {
    card.onclick = () => { UI.draftSel = UI.draftSel === slot.unit_id ? null : slot.unit_id; render(LAST.data); };
  }
  return card;
}

function movementName(key) {
  return ({ land: "陆地", water_walk: "水行", fly: "飞行", phase: "穿墙" })[key] || key;
}

/* ---------- 部署 ---------- */
function renderDeploy(screen, data) {
  const view = data.view;
  const info = view.deploy;
  const waiting = !info || info.submitted || data.state !== "ACTING";
  if (!waiting && UI.dStart === null) UI.deployReset();
  const wrap = h("div", "deploy");
  wrap.appendChild(deploySteps(info, waiting, data));
  const center = h("div", "col center");
  center.style.flex = "1";
  const boardwrap = h("div", "boardwrap");
  const highlights = deployHighlights(info, waiting, data);
  data.deployBadge = (!waiting && UI.dTile !== null) ? UI.dTile : null;
  boardwrap.appendChild(renderBoard(data, { highlights: highlights }));
  center.appendChild(boardwrap);
  wrap.appendChild(center);
  wrap.appendChild(deployPanel(data, info, waiting));
  screen.appendChild(wrap);
}

function deploySteps(info, waiting, data) {
  const steps = h("div", "panel steps");
  steps.appendChild(h("h3", "", "部署"));
  const names = ["初始伙伴", "潜伏伙伴", "确认部署"];
  const states = [];
  if (waiting) states.push("todo", "todo", "todo");
  else if (UI.dStart === null) states.push("active", "todo", "todo");
  else if (UI.dUnit === null) states.push("done", "active", "todo");
  else states.push("done", "done", "active");
  const details = [info ? "初始：" + deployInitialName(info, data) : "—",
                   UI.dUnit ? deployUnitName(UI.dUnit, data) : "待选",
                   UI.dTile !== null ? tileName(UI.dTile) : "待选"];
  names.forEach((name, index) => {
    const box = h("div", "stepbox " + states[index]);
    box.appendChild(h("div", "", "0" + (index + 1) + "　" + name));
    box.appendChild(h("div", "muted small", details[index]));
    steps.appendChild(box);
  });
  const text = waiting ? (info && info.submitted ? "你已提交部署，等对方提交后对局开始。" : "等待部署……")
    : (UI.dStart === null ? "第 1 步：在己方靠边的两行里点一个起点（蓝色角标的格）。"
      : UI.dUnit === null ? "第 2 步：从右边名单里选一只潜伏伙伴（开局休眠，位置只有你知道）。"
        : "第 3 步：点一个距起点不超过 %d 格的格子，然后点「确认部署」。".replace("%d", info.ambush_max_distance));
  steps.appendChild(h("div", "steptext muted small", text));
  return steps;
}

function deployInitialName(info, data) {
  const unit = (data.deploy_roster || []).find(row => row.id === info.initial_unit_id);
  return unit ? unit.name : "—";
}

function deployUnitName(unitId, data) {
  const unit = (data.deploy_roster || []).find(row => row.id === unitId);
  return unit ? unit.name : "—";
}

function deployHighlights(info, waiting, data) {
  const marks = {};
  if (waiting) return marks;
  const starts = (info.start_tiles || []).map(Number);
  const taken = {};
  ((data.board && data.board.units) || []).forEach(unit => { if (unit.position !== null) taken[unit.position] = true; });
  if (UI.dStart === null) {
    starts.forEach(tile => { marks[tile] = ["brackets", "cyan", "tint-deploy"]; });
  } else {
    marks[UI.dStart] = ["outline-gold"];
    if (UI.dUnit !== null) {
      starts.filter(tile => tile !== UI.dStart
        && Math.abs(tile % 9 - UI.dStart % 9) + Math.abs(Math.floor(tile / 9) - Math.floor(UI.dStart / 9)) <= info.ambush_max_distance
        && !taken[tile]).forEach(tile => { marks[tile] = ["brackets", "cyan", "tint-deploy"]; });
    }
  }
  return marks;
}

function deployPanel(data, info, waiting) {
  const panel = h("div", "panel dpanel");
  panel.appendChild(h("h3", "", "己方六只伙伴"));
  const initial = info ? info.initial_unit_id : null;
  const rows = (data.deploy_roster || []);
  const initialRow = rows.find(row => row.id === initial);
  if (initialRow) {
    panel.appendChild(h("div", "", "初始伙伴　" + initialRow.name));
    panel.appendChild(h("div", "muted small", initialRow.kind + " · " + initialRow.line));
  }
  panel.appendChild(h("div", "muted small", "潜伏伙伴（开局休眠，位置只有你知道）"));
  const list = h("div", "unitlist");
  rows.filter(row => row.id !== initial).forEach(row => {
    const item = h("div", "item" + (UI.dUnit === row.id ? " picked" : ""));
    item.appendChild(h("div", "", row.name));
    item.appendChild(h("div", "muted small", row.kind + " · " + row.line));
    item.onclick = () => { if (!waiting) { UI.dUnit = row.id; render(LAST.data); } };
    list.appendChild(item);
  });
  panel.appendChild(list);
  const rest = rows.filter(row => row.id !== initial && row.id !== UI.dUnit).map(row => row.name);
  panel.appendChild(h("div", "muted small", "待系统分配：" + (rest.length ? rest.join("、") : "—")
    + "（区域 ×2 · 失散 ×2，由系统随机分配，不预览坐标）"));
  panel.appendChild(h("div", "", "起点 %s · 潜伏伙伴 %s · 位置 %s"
    .replace("%s", UI.dStart !== null ? tileName(UI.dStart) : "—")
    .replace("%s", UI.dUnit ? deployUnitName(UI.dUnit) : "—")
    .replace("%s", UI.dTile !== null ? tileName(UI.dTile) : "—")));
  const confirm = h("button", "primary", "确认部署");
  confirm.disabled = waiting || UI.dStart === null || UI.dUnit === null || UI.dTile === null;
  confirm.onclick = () => {
    const option = (data.options || []).find(o => o.kind === "DEPLOY" && o.payload
      && Number(o.payload.initial_tile) === UI.dStart && Number(o.payload.ambush_unit_id) === UI.dUnit
      && Number(o.payload.ambush_tile) === UI.dTile);
    if (option) commit(data, option);
  };
  panel.appendChild(confirm);
  return panel;
}

/* ---------- 对局 ---------- */
function renderBattle(screen, data) {
  const view = data.view;
  if (UI.selected !== null && !view.own_units.some(unit => unit.id === UI.selected)) UI.selected = null;
  screen.appendChild(battleHud(view, data));
  const wrap = h("div", "battle");
  wrap.appendChild(battleRoster(data));
  const center = h("div", "col center");
  const boardwrap = h("div", "boardwrap");
  boardwrap.appendChild(renderBoard(data, battleHighlights(data)));
  center.appendChild(boardwrap);
  center.appendChild(h("div", "legend", boardLegend(view)));
  wrap.appendChild(center);
  wrap.appendChild(battleConsole(data));
  screen.appendChild(wrap);
  screen.appendChild(battleBottom(data));
}

function publicPowers(player) {
  const count = Array.isArray(player.augments) ? player.augments.length : Number(player.augment_count || 0);
  return " · 强化 " + count + (player.fusion || player.link_established ? " · 已链接" : "");
}

function battleHud(view, data) {
  const hud = h("div", "hud");
  const meta = view.meta;
  hud.appendChild(h("span", "title", "第 %d 轮 · 先手 %s · 行动 %s"
    .replace("%d", meta.round).replace("%s", SIDE_NAME[meta.priority_player]).replace("%s", SIDE_NAME[meta.active_player])));
  const weather = view.world.weather;
  hud.appendChild(h("span", "muted", "天气：" + (WEATHER_NAME[weather] || weather)
    + (weather !== "none" ? " (%d)".replace("%d", view.world.weather_remaining) : "")));
  [view.you, view.opponent].sort((a, b) => a.id - b.id).forEach(player => {
    const span = h("span", SIDE_CLASS[player.id], "%s  AP %d · CP %d%s%s"
      .replace("%s", SIDE_NAME[player.id]).replace("%d", player.ap).replace("%d", player.cp)
      .replace("%s", publicPowers(player)).replace("%s", player.ended ? "（已结束）" : ""));
    hud.appendChild(span);
    hud.appendChild(apBar(player));
  });
  const spacer = h("span");
  spacer.className = "spacer";
  hud.appendChild(spacer);
  hud.appendChild(h("span", "muted", data.notice));
  return hud;
}

function apBar(player) {
  const bar = h("span", "apbar");
  for (let index = 0; index < 6; index += 1) {
    const cell = h("i", index < player.ap ? "on " + SIDE_CLASS[player.id] : "");
    bar.appendChild(cell);
  }
  return bar;
}

function battleRoster(data) {
  const view = data.view;
  const panel = h("div", "panel roster col left");
  const active = view.own_units.filter(unit => unit.life === "ACTIVE").length;
  panel.appendChild(h("h3", "", "己方伙伴 %d/6 激活".replace("%d", active)));
  view.own_units.slice(0, 6).forEach(unit => {
    const row = h("div", "row" + (unit.life !== "DEFEATED" && unit.position !== null ? " clickable" : " dead")
      + (UI.selected === unit.id ? " selected" : ""));
    row.appendChild(img("/img/icon/" + unit.species_id + ".png"));
    const box = h("div");
    box.appendChild(h("div", "name", unit.name));
    const place = unit.position !== null ? tileName(unit.position) : "未部署";
    box.appendChild(h("div", "detail", "%s · %s · HP %d/%d"
      .replace("%s", LIFE_NAME[unit.life] || unit.life).replace("%s", place)
      .replace("%d", unit.hp).replace("%d", unit.max_hp)));
    row.appendChild(box);
    if (unit.life !== "DEFEATED" && unit.position !== null) {
      row.onclick = () => { UI.selected = unit.id; UI.chosenGroup = null; closeBubble(); render(LAST.data); };
    }
    panel.appendChild(row);
  });
  const victory = (data.victory && data.victory.sides) || [];
  victory.forEach(side => {
    const line = h("div", "muted small");
    const span = h("span", SIDE_CLASS[side.side], SIDE_NAME[side.side]);
    line.appendChild(span);
    line.appendChild(h("span", "", " 宣言：%s · 遗迹 %d · 击倒 %d · RP %s"
      .replace("%s", side.declaration ? "有" : "—").replace("%d", side.relics)
      .replace("%d", side.defeated).replace("%s", side.rp)));
    panel.appendChild(line);
  });
  return panel;
}

function unitAt(data, tile) {
  return ((data.board && data.board.units) || []).find(unit => unit.position === tile) || null;
}

function battleHighlights(data) {
  const marks = {};
  const momentum = (data.options || []).filter(o => o.kind === "CHOOSE" && o.route === "momentum");
  momentum.forEach(option => {
    const tile = Number(option.choice_ids[0]);
    if (option.choice_ids[0] !== "skip") marks[tile] = ["brackets", "cyan", "tint-move"];
  });
  if (UI.chosenGroup) {
    UI.chosenGroup.forEach(option => {
      (option.footprint || []).forEach(tile => { marks[tile] = ["outline-coral", "tint-target"]; });
    });
    UI.chosenGroup.forEach(option => {
      if (option.tile !== null) marks[option.tile] = HIGHLIGHT[option.kind] || ["brackets", "gold"];
    });
  }
  return marks;
}

function groupKey(option) {
  return option.kind + "|" + (option.skill_id || "");
}

function battleConsole(data) {
  const view = data.view;
  const console_ = h("div", "panel console col right");
  const unit = UI.selected !== null ? view.own_units.find(item => item.id === UI.selected) : null;
  if (unit) {
    const head = h("div", "unit-head");
    head.appendChild(img("/img/icon/" + unit.species_id + ".png"));
    const namebox = h("div");
    namebox.appendChild(h("div", "", unit.name + " · " + (unit.types || []).join("／") + " · " + (unit.role || "")));
    namebox.appendChild(h("div", SIDE_CLASS[data.viewer], SIDE_NAME[data.viewer] + " · " + (LIFE_NAME[unit.life] || unit.life)));
    head.appendChild(namebox);
    console_.appendChild(head);
    const bar = h("div", "hp");
    const fill = h("i");
    const ratio = unit.max_hp ? Math.max(0, Math.min(1, unit.hp / unit.max_hp)) : 0;
    fill.style.width = (ratio * 100) + "%";
    fill.style.background = ratio > 0.6 ? "var(--green)" : ratio > 0.3 ? "#f4d03f" : "var(--coral)";
    bar.appendChild(fill);
    console_.appendChild(bar);
    console_.appendChild(h("div", "muted small", "HP %d/%d · EP %d/%d · XP %d · RP %d · 本轮主动行动 %d 次 · 护盾 %d"
      .replace("%d", unit.hp).replace("%d", unit.max_hp).replace("%d", unit.ep).replace("%d", unit.max_ep)
      .replace("%d", unit.xp).replace("%d", unit.rp).replace("%d", unit.active_actions).replace("%d", unit.shield)));
    if (unit.evolves && !unit.eviolite) {
      console_.appendChild(h("div", "muted small", "可进化：" + unit.evolves.map(e => e.name).join("、")));
    } else if (unit.eviolite) {
      console_.appendChild(h("div", "muted small", "装备着进化辉石：不能进化"));
    }
  } else {
    console_.appendChild(h("div", "", "点击己方单位下令；悬停看情报"));
  }
  const mine = (data.options || []).filter(o => o.unit_id === UI.selected && o.kind !== "CHOOSE");
  const player = (data.options || []).filter(o => o.unit_id === null && o.kind !== "CHOOSE" && o.kind !== "END");
  const end = (data.options || []).find(o => o.kind === "END");
  console_.appendChild(h("div", "muted small", UI.selected === null ? "点棋盘上的己方单位，这里列出它能做的行动" : "点按钮后在棋盘上选目标 · 再点一次目标格确认"));
  const actions = h("div", "actions");
  let groups = [];
  const seen = {};
  mine.concat(player).forEach(option => {
    const key = groupKey(option) + "|" + (option.card_instance_id || "");
    if (seen[key]) return;
    seen[key] = true;
    groups.push(option);
  });
  groups.forEach(option => {
    const active = UI.chosenGroup && groupKey(UI.chosenGroup[0]) === groupKey(option)
      && (UI.chosenGroup[0].card_instance_id || null) === (option.card_instance_id || null);
    const button = h("button", active ? "active" : "");
    button.appendChild(h("span", "", option.title));
    button.appendChild(h("span", "cost", option.cost));
    button.title = option.detail || "";
    button.onclick = () => chooseGroup(data, option);
    actions.appendChild(button);
  });
  if (momentumPending(data)) {
    const skip = (data.options || []).find(o => o.kind === "CHOOSE" && o.route === "momentum" && o.choice_ids[0] === "skip");
    if (skip) {
      const button = h("button", "danger", "跳过免费移动");
      button.onclick = () => askOption(data, skip);
      actions.appendChild(button);
    }
  }
  console_.appendChild(actions);
  console_.appendChild(h("div", "hint", UI.chosenGroup ? "选择目标：点高亮的格；Esc / 右键取消" : ""));
  const baseline = h("div", "baseline");
  if (end) {
    const button = h("button", "danger", "结束轮次");
    button.onclick = () => askOption(data, end);
    baseline.appendChild(button);
  }
  console_.appendChild(baseline);
  return console_;
}

function momentumPending(data) {
  return (data.options || []).some(o => o.kind === "CHOOSE" && o.route === "momentum");
}

function chooseGroup(data, option) {
  const group = (data.options || []).filter(o => o.kind === option.kind && o.unit_id === option.unit_id
    && (o.skill_id || null) === (option.skill_id || null)
    && (o.card_instance_id || null) === (option.card_instance_id || null));
  UI.chosenGroup = group;
  render(LAST.data);
}

function battleBottom(data) {
  const view = data.view;
  const band = h("div", "bottom");
  const hand = h("div", "panel hand");
  const head = h("div");
  head.appendChild(h("span", "", "手牌"));
  head.appendChild(h("span", "muted small", "  手牌 %d/%d · 碎片 ×%d · 牌库 %d · 弃牌 %d"
    .replace("%d", view.you.hand.length).replace("%d", view.meta.hand_limit).replace("%d", view.you.fragments)
    .replace("%d", view.cards.deck_count).replace("%d", view.cards.discard.length)));
  hand.appendChild(head);
  const cards = h("div", "cards");
  (view.you.hand || []).forEach(card => {
    const el = h("div", "card", card.name + "\n" + card.ap + " AP");
    el.title = "种类：" + (KIND_NAME[card.kind] || card.kind) + (card.desc ? "\n" + card.desc : "");
    el.onclick = () => useCard(data, card);
    cards.appendChild(el);
  });
  hand.appendChild(cards);
  hand.appendChild(h("div", "res muted small", view.cards.discard.length
    ? "弃牌堆：" + view.cards.discard.slice(0, 8).join("、") : ""));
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
  if (group.length === 1) { askOption(data, group[0]); return; }
  pickOneOf(data, "用「%s」：选一种用法".replace("%s", card.name), group);
}

function pickOneOf(data, title, group) {
  const overlay = $overlay();
  overlay.hidden = false;
  overlay.className = "overlay modal";
  const box = h("div", "box");
  box.appendChild(h("div", "gold", title));
  group.forEach(option => {
    const line = h("div", "choice");
    line.appendChild(h("div", "", option.title + " · " + option.cost));
    if (option.detail && option.detail !== option.title) line.appendChild(h("div", "muted small", option.detail));
    line.onclick = () => { overlay.hidden = true; askOption(data, option); };
    box.appendChild(line);
  });
  overlay.appendChild(box);
}

/* ---------- 棋盘 ---------- */
function renderBoard(data, marks) {
  const board = (data.board) || { tiles: [], units: [], ghosts: [] };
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
      cell.appendChild(h("div", "flag", tile.owner === 0 ? "蓝" : "红"));
    }
    if (tile.terrain !== "plain") cell.appendChild(h("div", "coord", TERRAIN_LABEL[tile.terrain] || ""));
    if (tile.field && FIELD_LABEL[tile.field.kind]) {
      const mark = h("div", "mark intel-mark", FIELD_LABEL[tile.field.kind]);
      mark.style.left = "3px"; mark.style.right = "auto"; mark.style.top = "2px";
      mark.style.fontSize = "11px"; mark.style.fontWeight = "normal";
      cell.appendChild(mark);
    }
    if (tile.dark) {
      const glyph = h("div", "mark" + (tile.glyph === "?" ? " q" : " intel-mark"), tile.glyph || "?");
      cell.appendChild(glyph);
    }
    const ghost = ghostByTile[tile.id];
    if (ghost && !unitByTile[tile.id]) {
      const el = h("div", "ghost");
      el.appendChild(h("i", "circle"));
      el.appendChild(h("div", "label", ghost[2] + " " + ghost[0]));
      cell.appendChild(el);
    }
    const unit = unitByTile[tile.id];
    if (unit) cell.appendChild(renderUnit(unit, data));
    const mark = marks[tile.id];
    if (mark) {
      const el = h("i", "hl " + mark.join(" "));
      if (mark.indexOf("brackets") >= 0) el.appendChild(h("i"));
      cell.appendChild(el);
    }
    if (data.deployBadge === tile.id) cell.appendChild(h("div", "badge-fu", "伏"));
    cell.title = (data.intel || [])[tile.id] || "";
    cell.onclick = () => boardClick(data, tile.id);
    cell.oncontextmenu = (event) => { event.preventDefault(); cancelSelection(); };
    grid.appendChild(cell);
  });
  return grid;
}

function renderUnit(unit, data) {
  const el = h("div", "unit" + (unit.dormant ? " dormant" : ""));
  const base = h("i", "base " + (unit.known ? SIDE_CLASS[unit.owner] : "unknown"));
  el.appendChild(base);
  if (unit.known && unit.species_id) {
    el.appendChild(img("/img/pkm/" + unit.species_id + ".gif"));
  } else {
    el.appendChild(h("i", "silhouette"));
  }
  const label = h("div", "token " + SIDE_CLASS[unit.owner], unit.token || (unit.owner === 0 ? "蓝" : "红"));
  el.appendChild(label);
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
  if (unit.shield) el.appendChild(h("div", "shield", "盾%d".replace("%d", unit.shield)));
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

function boardLegend(view) {
  const terrains = {};
  view.tiles.forEach(tile => { terrains[tile.terrain] = true; });
  const parts = Object.keys(TERRAIN_LABEL).filter(key => terrains[key])
    .map(key => TERRAIN_LABEL[key] + " " + TERRAIN_NAME[key]);
  return "? 未知暗格　线索：生 生命反应 · 能 能量反应 · 电 电磁反应 · 物 物资 · 无 无反应　"
    + "已识别：物 道具 · 片 成长资源 · 隙 裂隙 · 危 危险 · 空 空格　地形：" + parts.join(" · ");
}

/* ---------- 棋盘点击 ---------- */
function cancelSelection() {
  if (UI.pendingOption) { closeBubble(); render(LAST.data); return; }
  if (UI.chosenGroup) { UI.chosenGroup = null; render(LAST.data); return; }
  if (UI.dTile !== null) { UI.dTile = null; render(LAST.data); return; }
  if (UI.dUnit !== null) { UI.dUnit = null; render(LAST.data); return; }
  if (UI.dStart !== null) { UI.dStart = null; render(LAST.data); return; }
  UI.selected = null;
  render(LAST.data);
}

function boardClick(data, tile) {
  if (data.state !== "ACTING") return;
  if (UI.pendingOption) {
    if (UI.pendingOption.tile === tile) commit(data, UI.pendingOption);
    else cancelSelection();
    return;
  }
  if (UI.chosenGroup) {
    const hits = UI.chosenGroup.filter(option => option.tile === tile);
    if (hits.length === 1) { askOption(data, hits[0]); return; }
    if (hits.length > 1) { pickOneOf(data, "这一格有几种做法", hits); return; }
    UI.chosenGroup = null;
    render(LAST.data);
    return;
  }
  if (data.phase === "DEPLOY") { deployClick(data, tile); return; }
  const unit = unitAt(data, tile);
  if (unit && unit.key.indexOf("own:") === 0) {
    UI.selected = Number(unit.key.slice(4));
    UI.chosenGroup = null;
    render(LAST.data);
  }
}

function deployClick(data, tile) {
  const info = data.view.deploy;
  if (!info || info.submitted) return;
  const starts = (info.start_tiles || []).map(Number);
  if (UI.dStart === null) {
    if (starts.indexOf(tile) >= 0) { UI.dStart = tile; render(LAST.data); }
    return;
  }
  if (UI.dUnit !== null && tile !== UI.dStart && starts.indexOf(tile) >= 0
      && Math.abs(tile % 9 - UI.dStart % 9) + Math.abs(Math.floor(tile / 9) - Math.floor(UI.dStart / 9)) <= info.ambush_max_distance
      && !unitAt(data, tile)) {
    UI.dTile = tile;
    render(LAST.data);
  }
}

/* ---------- 结算 ---------- */
function renderResult(screen, data) {
  const result = data.result || {};
  const spec = result.view || {};
  const wrap = h("div", "panel result center");
  wrap.style.flex = "1";
  wrap.appendChild(h("div", "head", result.headline || "对局结束"));
  wrap.appendChild(h("div", "muted small", "seed %s · 全知回放与存档在桌面版里".replace("%s", data.seed !== undefined ? data.seed : "—")));
  ["蓝方", "红方"].forEach((name, side) => {
    const panel = h("div");
    panel.appendChild(h("div", SIDE_CLASS[side], name + "阵容"));
    const table = h("table");
    const head = h("tr");
    ["名字", "定位", "生命", "位置", "XP", "RP"].forEach(name => head.appendChild(h("th", "", name)));
    table.appendChild(head);
    ((result.rosters || [])[side] || []).forEach(row => {
      const line = h("tr");
      row.forEach(value => line.appendChild(h("td", "", String(value))));
      table.appendChild(line);
    });
    panel.appendChild(table);
    wrap.appendChild(panel);
  });
  const again = h("button", "primary", "再来一局");
  again.onclick = async () => {
    await post("/api/new", {});
    UI.deployReset();
    refreshSoon();
  };
  wrap.appendChild(again);
  const boardwrap = h("div", "boardwrap");
  if (result.board) boardwrap.appendChild(renderBoard({ board: result.board, intel: [] }, {}));
  wrap.appendChild(boardwrap);
  screen.appendChild(wrap);
}

/* ---------- 全局交互状态与键盘 ---------- */
const UI = {
  selected: null,            // 选中的己方单位 ID
  chosenGroup: null,         // 选中的行动（一组合法命令）
  pendingOption: null,       // 确认气泡里的命令
  hoverTile: null,
  draftSel: null,            // 选秀选中的槽
  dStart: null, dUnit: null, dTile: null,   // 部署三步
  badgeTile: null,
  deployReset() { this.dStart = null; this.dUnit = null; this.dTile = null; }
};

document.addEventListener("keydown", event => {
  if (event.key === "Escape") cancelSelection();
  if ((event.key === "Enter" || event.key === " ") && UI.pendingOption) {
    commit(LAST.data, UI.pendingOption);
  }
});

setInterval(tick, 400);
tick();
