"use strict";

const $ = id => document.getElementById(id);
const story = $("story");
const intent = $("intent");
let catalog = [];
let game = null;
let busy = false;
let running = false;
let timer;
let composing = false;

function element(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = text;
  return node;
}

function icon(name, cls) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const use = document.createElementNS(svg.namespaceURI, "use");
  use.setAttribute("href", "/web/art.svg#" + name);
  svg.setAttribute("aria-hidden", "true");
  if (cls) svg.setAttribute("class", cls);
  svg.append(use);
  return svg;
}

async function request(path, payload) {
  const response = await fetch("/api/" + path, {
    cache: "no-store",
    signal: AbortSignal.timeout(300000),
    ...(payload && {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  });
  const data = await response.json();
  if (!response.ok) {
    const error = new Error(data.error || "暂时无法完成这一步。");
    error.status = response.status;
    throw error;
  }
  return data;
}

function explain(error) {
  if (error.name === "TimeoutError") return "等候时间过长，请稍后重试。";
  return error.status ? error.message : "无法连接到案卷服务，请检查连接后重试。";
}

// Only opaque session ids are kept between visits. A tab remembers which book is open.
const saved = new Map();
function bookmark(key, value) {
  const storageKey = "baker-world-v3." + key;
  if (value !== undefined) saved.set(key, value);
  try {
    const storage = key === "open" ? sessionStorage : localStorage;
    if (value === undefined) return storage.getItem(storageKey);
    if (value) storage.setItem(storageKey, value);
    else storage.removeItem(storageKey);
  } catch {
    return saved.get(key); // Storage may be unavailable in a private window.
  }
}

let picture = "baker";
function scene(image, time = "") {
  const hour = Number(time.match(/(\d{1,2}):/)?.[1]);
  const night = image !== "baker" && (hour >= 20 || hour < 6);
  const key = image + (night ? "-night" : "");
  if (picture === key) return;
  picture = key;
  const next = new Image();
  next.alt = "";
  next.style.opacity = "0";
  next.classList.toggle("night", night);
  next.onload = () => {
    if (key !== picture) return;
    const old = $("scenery").firstElementChild;
    $("scenery").append(next);
    requestAnimationFrame(() => {
      next.style.opacity = "1";
      setTimeout(() => old?.remove(), 320);
    });
  };
  next.onerror = () => {
    if (key === picture) $("scenery").replaceChildren();
  };
  next.src = "/design/" + (image === "baker" ? "baker-street" : image) + ".png";
}

function displayCases() {
  $("cases").replaceChildren();
  for (const item of catalog) {
    const button = element("button", "case");
    button.id = "case-" + item.id;
    const copy = element("span", "case-copy");
    copy.append(element("strong", "", item.title), element("small", "", item.lead));
    const link = element("span", "open", bookmark(item.id) ? "续读" : "");
    link.append(icon("arrow"));
    button.append(icon(item.id, "cut"), copy, link);
    button.onclick = () => openCase(item.id);
    $("cases").append(button);
  }
}

function home(message = "") {
  const id = game?.case;
  pause();
  game = null;
  bookmark("open", null);
  document.title = "贝克街案卷";
  document.body.classList.remove("playing");
  $("investigation").hidden = true;
  $("desk").hidden = false;
  $("desk-status").textContent = message;
  scene("baker");
  displayCases();
  $("case-" + id)?.focus({ preventScroll: true });
}

async function loadCases() {
  $("retry").hidden = true;
  $("desk-status").textContent = "正在翻开案卷…";
  try {
    catalog = (await request("cases")).cases;
    $("desk-status").textContent = "";
    displayCases();
    const id = bookmark("open");
    if (id && bookmark(id) && catalog.some(item => item.id === id)) await openCase(id);
  } catch (error) {
    $("desk-status").textContent = explain(error);
    $("retry").hidden = false;
  }
}

function setBusy(value) {
  busy = value;
  intent.readOnly = value;
  const buttons = document.querySelectorAll("#cases button, .toolbar button, #manual button, #ending button");
  for (const button of buttons) button.disabled = value;
}

function status(text = "", error = false) {
  const atEnd = !moreToRead();
  $("turn-status").classList.toggle("error", error);
  $("turn-status").textContent = text;
  if (atEnd) story.scrollTop = story.scrollHeight;
}

const recover = id => request("state?id=" + encodeURIComponent(id));
async function openCase(id, { restart = false, replay = false } = {}) {
  if (busy) return;
  const session = restart || replay ? null : bookmark(id);
  setBusy(true);
  status("正在翻开案卷…");
  $("desk-status").textContent = session ? "正在续读…" : "正在开卷…";
  try {
    const view = session ? await recover(session) : await request("start", replay ? { case: id, replay } : { case: id });
    bookmark(id, view.id);
    bookmark("open", id);
    document.body.classList.add("playing");
    document.title = view.title + " · 贝克街案卷";
    $("desk").hidden = true;
    $("investigation").hidden = false;
    $("title").textContent = view.title;
    intent.value = "";
    status();
    render(view, true);
    ($("title").offsetWidth ? $("title") : $("place")).focus({ preventScroll: true });
  } catch (error) {
    if (session && [404, 410].includes(error.status)) {
      bookmark(id, null);
      home("上次的进度已失效，请重新选择委托。");
    } else if (game) status(explain(error), true);
    else $("desk-status").textContent = explain(error);
  } finally {
    setBusy(false);
  }
  if (replay && game?.replay && !game.done) beginContinuous();
}

function passage(item, previous) {
  const entry = element("article", "entry " + item.kind);
  const action = item.kind === "action" || item.kind === "hint";
  const placeChanged = item.place && previous && item.place !== previous.place;
  const timeChanged = previous && item.time !== previous.time;
  if (action || placeChanged || timeChanged || item.kind === "letter") {
    const label = [item.time, placeChanged && item.place, item.kind === "hint" && "提示"];
    const heading = element("time", "", label.filter(Boolean).join(" · "));
    if (action) heading.prepend(icon(item.kind === "action" ? "quill" : "hint"));
    entry.append(heading);
  }
  const paragraphs = element("div");
  for (const line of item.text.split(/\n+/)) {
    if (!previous && line.trim() === "华生手记") {
      const byline = element("div", "byline", line.trim());
      byline.prepend(icon("quill"));
      paragraphs.append(byline);
    } else if (line.trim()) paragraphs.append(element("p", "", line.trim()));
  }
  entry.append(paragraphs);
  return entry;
}

let latestEntry;
function moreToRead() {
  return story.scrollHeight - story.clientHeight - story.scrollTop > 10;
}

function readingHistory() {
  return moreToRead() && latestEntry && latestEntry.offsetTop - story.scrollTop > 55;
}

function updateLatest() {
  $("latest").hidden = !moreToRead();
  $("next-page").textContent = readingHistory() ? "回到最新" : "继续阅读";
}

function render(view, initial = false, follow = true) {
  const start = initial ? 0 : game.story.length;
  game = view;
  if (game.done) pause();
  scene(game.image, game.time);
  $("place").textContent = game.place;
  $("time").textContent = game.time;
  $("left").textContent = game.done ? "" : "余 " + game.timeLeft;
  $("left").classList.toggle("urgent", game.remainingMinutes <= 90);
  const company = game.company?.join("、");
  $("company").hidden = !company || game.done;
  $("company").textContent = company ? "在场　" + company : "";
  $("action-guide").textContent = (company ? "在场有" + company + "。可低声单独询问。" : "眼下只有你一人。") +
    "用“我怀疑……”记下推测。提交结论前会请你确认。";
  $("inbox").hidden = !game.mail.length || game.done;
  $("unread").textContent = game.mail.length;
  $("inbox").setAttribute("aria-label", game.mail.length + " 封未读来信");
  $("manual").hidden = game.done || running;
  $("recording-hint").hidden = !game.replay;
  $("automatic").hidden = !running;
  $("ending").hidden = !game.done;
  if (game.done) $("outcome").textContent = game.outcome || "调查结束";
  else displayChoices();

  if (initial) story.replaceChildren();
  for (let i = start; i < game.story.length; i++) {
    story.append(passage(game.story[i], game.story[i - 1]));
  }
  latestEntry = initial && game.rev > 0 ? story.lastElementChild : story.children[start];
  if (follow) {
    // A long passage starts at its first line. Never jump over text to show its ending.
    story.scrollTop = initial && game.rev > 0 ? story.scrollHeight
      : (latestEntry?.offsetTop ?? story.scrollHeight) - 28;
  }
  updateLatest();
}

const types = {
  inspect: "查看现场", ask: "询问", move: "前往别处", assign: "委托",
  read: "拆信", say: "交谈", wait: "等待", other: "其他行动", solve: "提交结论",
};
function choiceButton(item) {
  const button = element("button", "choice " + item.kind);
  const name = { say: "ask", other: "quill" }[item.kind] || item.kind;
  button.append(icon(name), element("span", "", item.label));
  if (item.duration) button.append(element("small", "cost", item.duration));
  button.onclick = async () => {
    if (item.kind === "solve" && !await confirmAction("提交结论？", item.label, "确认提交")) return;
    document.querySelector("dialog[open]")?.close();
    step({ action: item.id });
  };
  return button;
}

function displayChoices() {
  $("quick").replaceChildren();
  $("choices").replaceChildren();
  const options = game.choices.filter(choice => choice.kind !== "read");
  const suggestions = options.filter(choice => choice.kind !== "solve" && !choice.preview && !choice.label.startsWith("展开可提交"))
    .sort((a, b) => (a.priority ?? 3) - (b.priority ?? 3));
  $("more-label").textContent = options.length > suggestions.length ? "行动与结案" : "全部行动";
  const pool = suggestions.length ? suggestions.slice() : options.slice();
  const review = options.find(item => item.preview);
  if (review && (pool[1]?.priority ?? 8) > 3) {
    pool.splice(pool.length && pool[0].priority < 5 ? 1 : 0, 0, review);
  } else if (game.mail.length && (pool[1]?.priority ?? 8) > 3) {
    pool.splice(1, 0, game.mail[0]);
  }
  const alternative = pool.find(item => item.kind !== pool[0].kind && ["ask", "inspect"].includes(item.kind)
    && (item.priority ?? 3) <= Math.max(3, pool[1]?.priority ?? 3));
  for (const item of [pool[0], alternative || pool[1]]) if (item) $("quick").append(choiceButton(item));
  options.push(...game.mail.map(item => ({ ...item, kind: "read" })));
  const kinds = Object.entries(types).sort(([a], [b]) => Number(b === "solve") - Number(a === "solve"));
  for (const [kind, name] of kinds) {
    const group = options.filter(item => item.kind === kind);
    if (!group.length) continue;
    $("choices").append(element("h4", "", name), ...group.map(choiceButton));
  }
}

function record(item) {
  const row = element("div", "note");
  const label = [item.time, item.place, item.source].filter(Boolean).join(" · ");
  row.append(element("small", "", label), element("p", "", item.text));
  return row;
}

function showPanel(id) {
  const panel = $(id);
  panel.showModal();
  panel.querySelector(".panel-body").scrollTop = 0;
}

function openBook(inbox = false) {
  pause();
  $("case-name").textContent = [game.title, game.chapter].filter(Boolean).join(" · ");
  $("intro").textContent = game.intro;
  $("brief").textContent = game.brief;
  $("remaining").textContent = "已行动 " + game.turn + " 次" + (game.done ? "。" :
    "，还剩 " + game.timeLeft + "。路程和问话各自耗时，记下推测和请求提示不耗时。");
  $("mode").textContent = game.replay ? "Qwen 录制 " + game.turn + " / " + game.tapeLength :
    game.online ? "Qwen 在线" : "离线调查";
  $("field-guide").textContent = (game.replay ? "暂停后可以亲自接手。录制保留了当时模型的原话。" :
    game.online ? "在线模式由模型生成角色回应。" : "离线模式可用日常说法询问和行动，连续调查按预设路线演示。") +
    "每次做一件事。可用“我怀疑……”记下推测，也可低声单独问话。";
  $("watch").hidden = !game.canReplay || game.replay;
  $("step-label").textContent = game.replay ? "观看一步" : "自动一步";
  $("auto-label").textContent = game.replay ? "继续观看" : "连续调查";
  $("field-guide").hidden = game.done;
  $("guidance").hidden = game.done;
  $("letters").replaceChildren();
  if (game.mail.length && !game.done) {
    $("letters").append(element("h4", "", "未读来信"));
    for (const item of game.mail) $("letters").append(choiceButton({ ...item, kind: "read" }));
  }
  $("notes").replaceChildren();
  const headings = { 物证: "亲眼所见", 证词: "他人证词", 推测: "待核实的推测", 委托: "委托", 来信: "已读来信", 提示: "提示", 见闻: "走访见闻" };
  const kinds = new Set([...Object.keys(headings), ...game.notes.map(item => item.kind)]);
  for (const kind of kinds) {
    const items = game.notes.filter(item => item.kind === kind);
    if (items.length) $("notes").append(element("h4", "", headings[kind] ?? kind), ...items.map(record));
  }
  showPanel("notebook");
  if (inbox) $("letters").querySelector("button")?.focus();
}

function confirmAction(title, detail, label) {
  const panel = $("confirm");
  $("question").textContent = title;
  $("detail").textContent = detail;
  $("proceed").textContent = label;
  panel.returnValue = "";
  panel.showModal();
  return new Promise(resolve => {
    panel.addEventListener("close", () => resolve(panel.returnValue === "yes"), { once: true });
  });
}

async function restart() {
  if (!await confirmAction("从头调查？", "重新开始后，这一案的书签会移到新进度。", "重新开始")) return;
  document.querySelector("dialog[open]")?.close();
  await openCase(game.case, { restart: true });
}

function beginContinuous() {
  running = true;
  $("running-label").textContent = game.replay ? "正在播放 Qwen 录制…" : game.online ? "福尔摩斯正在自主调查…" : "正在演示调查路线…";
  $("pause-label").textContent = game.replay ? "暂停观看" : "暂停并接手";
  $("automatic").hidden = false;
  $("manual").hidden = true;
  $("pause").focus();
  step({ action: "auto" });
}

function pause() {
  const atEnd = !moreToRead();
  clearTimeout(timer);
  running = false;
  $("automatic").hidden = true;
  $("manual").hidden = !!game?.done;
  // Switching controls changes the height of the reading area.
  if (atEnd) story.scrollTop = story.scrollHeight;
}

async function step(command) {
  if (busy || !game || game.done) return;
  const follow = !running || !readingHistory();
  const inInput = document.activeElement === intent;
  setBusy(true);
  status();
  const waiting = !running && setTimeout(() => status("正在调查…"), 250);
  try {
    const view = await request("step", { id: game.id, rev: game.rev, ...command });
    if (command.text) intent.value = "";
    const tookOver = game.replay && !view.replay && !view.done;
    if (tookOver) pause();
    status(tookOver ? "你已接手，接下来按离线演示规则调查。" : "");
    const reviewing = !running && !view.done && !game.choices.some(item => item.kind === "solve")
      && view.choices.some(item => item.kind === "solve");
    render(view, false, follow && (!running || !readingHistory()));
    if (reviewing) showPanel("actions");
    if (running) {
      const delay = Math.min(9000, Math.max(3000, (view.story.at(-1)?.text.length || 0) * 65));
      timer = setTimeout(() => step({ action: "auto" }), delay);
    }
  } catch (error) {
    pause();
    if (error.status === 409) {
      try {
        const latest = await recover(game.id);
        status("进度已更新，请核对最新记录后继续。");
        render(latest, true);
        return;
      } catch (failure) { error = failure; }
    }
    if ([404, 410].includes(error.status)) {
      bookmark(game.case, null);
      home("本次进度已失效，请重新选择委托。");
    } else status(explain(error), true);
  } finally {
    clearTimeout(waiting);
    setBusy(false);
    if (game && !running && document.activeElement === document.body) {
      (game.done ? $("review") : inInput ? intent : story).focus({ preventScroll: true });
    }
  }
}

$("retry").onclick = loadCases;
$("back").onclick = () => home();
$("book").onclick = () => openBook();
$("inbox").onclick = () => openBook(true);
$("more").onclick = () => showPanel("actions");
$("restart").onclick = $("replay").onclick = $("again").onclick = restart;
$("watch").onclick = async () => {
  const detail = "从头播放《" + game.title + "》的 Qwen 调查录制，替换当前书签。录制可能停在调查途中。暂停后可亲自接手，按离线规则继续。";
  if (!await confirmAction("观看 Qwen 录制？", detail, "开始观看")) return;
  $("notebook").close();
  await openCase(game.case, { replay: true });
};
$("review").onclick = () => {
  if (!game?.done) return;
  $("result").textContent = game.outcome;
  $("events").replaceChildren(...game.review.map(record));
  if (!game.review.length) $("events").append(record(game.story.at(-1)));
  showPanel("retrospect");
};
for (const panel of document.querySelectorAll("dialog")) {
  panel.querySelector(".close")?.addEventListener("click", () => panel.close());
  panel.addEventListener("click", event => {
    if (event.target !== panel) return;
    const rect = panel.getBoundingClientRect();
    if (event.clientX < rect.left || event.clientX > rect.right ||
        event.clientY < rect.top || event.clientY > rect.bottom) panel.close();
  });
}
for (const id of ["hint", "step", "auto"]) {
  $(id).onclick = () => {
    $("notebook").close();
    if (id === "auto") beginContinuous();
    else step({ action: id === "hint" ? "hint" : "auto" });
  };
}
$("pause").onclick = () => {
  pause();
  if (busy) status(game.replay ? "本步完成后暂停。" : "本步完成后由你接手。");
  (game.replay ? story : intent).focus({ preventScroll: true });
};
document.addEventListener("visibilitychange", () => {
  if (document.hidden && running) pause();
});
story.addEventListener("scroll", updateLatest);
new ResizeObserver(updateLatest).observe(story);
$("latest").onclick = () => {
  story.scrollTop = readingHistory() ? story.scrollHeight : story.scrollTop + story.clientHeight * .85;
  story.focus({ preventScroll: true });
};
intent.addEventListener("compositionstart", () => { composing = true; });
intent.addEventListener("compositionend", () => { composing = false; });
$("command").onsubmit = event => {
  event.preventDefault();
  if (busy || composing || running) return;
  const text = intent.value.trim();
  if (text) step({ text });
  else {
    status("请先写下行动或推测，也可以点选上方的建议。", true);
    intent.focus();
  }
};
loadCases();
