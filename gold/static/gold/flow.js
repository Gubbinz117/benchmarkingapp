// The flow editor: blocks joined by lines, like FME. A flow is plain data (see gold/flow.py).
// Every change is saved straight away, and the server sends back each block's columns and
// problems, so lists of columns are always the ones that reach a block.

const $ = (id) => document.getElementById(id);
const start = JSON.parse($("flow-data").textContent);
const root = $("flow-editor");
const BLOCKS = start.blocks;
const csrf = { "X-CSRFToken": document.querySelector("[name=csrfmiddlewaretoken]").value };
const WIDTH = 190;
const TESTS_WITHOUT_VALUE = new Set(["blank", "filled", "true", "false"]);
const NEXT = {
  read: ["filter", "select", "calculate", "join", "save"],
  report_data: ["save", "filter", "select"],
  join: ["select", "calculate", "filter", "save"],
  group: ["sort", "calculate", "save"],
  save: [],
};
const COMMON = ["filter", "calculate", "select", "group", "join", "sort", "save"];

let flow = start.flow, name = start.name, keepUpdated = start.keep_updated;
let state = start.state, version = state.version;
let selected = null, selectedLine = null, view = "canvas", shown = null;
const history = [], future = [];
let lastSaved = JSON.stringify(flow);

// Small helpers

function make(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "dataset") Object.assign(node.dataset, value);
    else if (key in node && key !== "list") node[key] = value;
    else node.setAttribute(key, value);
  }
  node.append(...children.filter((child) => child !== null && child !== undefined && child !== false));
  return node;
}

let fieldCount = 0;
function field(label, control, help = "") {
  control.id ||= `f${++fieldCount}`;
  return make("div", { className: "field" },
    label ? make("label", { htmlFor: control.id }, label) : null, control, help ? make("small", {}, help) : null);
}

function options(select, choices, now) {
  select.replaceChildren();
  for (const [value, label] of choices) {
    select.append(make("option", { value, selected: String(value) === String(now ?? "") }, label));
  }
  return select;
}

function block(id) { return flow.blocks.find((item) => item.id === id); }
function spec(item) { return BLOCKS[item.kind]; }
function info(id) { return state.blocks[id] || { columns: {}, error: "" }; }
function plural(count, word) { return `${count.toLocaleString()} ${word}${count === 1 ? "" : "s"}`; }

function linesInto(id) {
  return flow.lines.filter((line) => line.to === id).sort((a, b) => a.input - b.input);
}

// The columns reaching a block's input (0 for the first), as [name, type] pairs.
function inputColumns(id, slot = 0) {
  const line = flow.lines.find((item) => item.to === id && item.input === slot);
  if (!line) return null;
  return info(line.from).columns?.[line.port] ?? null;
}

function allInputColumns(id) {
  const found = new Map();
  for (const line of linesInto(id)) {
    for (const [column, type] of info(line.from).columns?.[line.port] ?? []) found.set(column, type);
  }
  return [...found];
}

// Changes, undo and saving

function changed({ quiet = false } = {}) {
  const now = JSON.stringify(flow);
  if (now === lastSaved && !quiet) return;
  history.push(lastSaved);
  if (history.length > 100) history.shift();
  future.length = 0;
  lastSaved = now;
  draw();
  save();
}

function undo() {
  if (!history.length) return;
  future.push(JSON.stringify(flow));
  flow = JSON.parse(history.pop());
  lastSaved = JSON.stringify(flow);
  if (selected && !block(selected)) selected = null;
  draw();
  save();
}

function redo() {
  if (!future.length) return;
  history.push(JSON.stringify(flow));
  flow = JSON.parse(future.pop());
  lastSaved = JSON.stringify(flow);
  draw();
  save();
}

let timer = null, saving = Promise.resolve(), pendingRun = null;
function save(delay = 500, run = null) {
  $("saved").textContent = "Saving…";
  $("saved").classList.remove("problem");
  if (run) pendingRun = run;
  clearTimeout(timer);
  timer = setTimeout(() => { saving = saving.then(send); }, delay);
}

async function send() {
  const run = pendingRun;
  pendingRun = null;
  const body = { flow, name, keep_updated: keepUpdated, version, ...(run ? { run: true, upto: run.upto || "" } : {}) };
  try {
    const answer = await fetch(root.dataset.save, {
      method: "POST", headers: { ...csrf, "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    const result = await answer.json();
    if (!answer.ok) throw new Error(result.error || "Not saved.");
    version = result.version;
    state = result;
    if (result.name !== name) { name = result.name; $("flow-name").value = name; }
    $("saved").textContent = "Saved";
    draw();
    if (result.run.active) watch();
  } catch (error) {
    $("saved").textContent = error.message.startsWith("This flow") || error.message.startsWith("The") ? error.message : "Not saved. Check your connection.";
    $("saved").classList.add("problem");
  }
}

let watching = false;
async function watch() {
  if (watching) return;
  watching = true;
  try {
    while (true) {
      await new Promise((resolve) => setTimeout(resolve, 1500));
      const answer = await fetch(root.dataset.status, { headers: { Accept: "application/json" } });
      if (!answer.ok) break;
      const result = await answer.json();
      if (result.version !== version) break; // changed elsewhere; the next save says so
      state = result;
      draw();
      if (!result.run.active) {
        if (shown) inspect(shown.id, shown.port);
        break;
      }
    }
  } finally {
    watching = false;
  }
}

function run(upto = "") {
  clearTimeout(timer);
  save(0, { upto });
}

// Adding, joining and removing blocks

function newId() {
  let number = 1;
  const used = new Set(flow.blocks.map((item) => item.id));
  while (used.has(`b${number}`)) number += 1;
  return `b${number}`;
}

function add(kind, after = selected, port = null) {
  const item = {
    id: newId(), kind, settings: structuredClone(BLOCKS[kind].defaults || {}),
    x: 40, y: 40,
  };
  const before = after && block(after);
  if (before) {
    item.x = before.x + WIDTH + 70;
    item.y = before.y;
    while (flow.blocks.some((other) => Math.abs(other.x - item.x) < 40 && Math.abs(other.y - item.y) < 60)) item.y += 100;
  } else {
    item.y = 40 + Math.max(-100, ...flow.blocks.map((other) => other.y)) + 100;
  }
  if (kind === "save" && !item.settings.name) item.settings.name = freeName(before ? title(before) : "Dataset");
  flow.blocks.push(item);
  const output = port ?? (before ? spec(before).outputs[0] : null);
  if (before && output && spec(item).inputs !== 0) {
    flow.lines.push({ from: before.id, port: output, to: item.id, input: 0 });
  }
  selected = item.id;
  changed();
  panel();
}

function freeName(wanted) {
  const taken = new Set(flow.blocks.filter((item) => item.kind === "save").map((item) => item.settings.name));
  const base = wanted.replace(/[^\w .()&-]/g, "").slice(0, 70) || "Dataset";
  let candidate = base, number = 1;
  while (taken.has(candidate)) candidate = `${base} ${++number}`;
  return candidate;
}

function remove(id) {
  flow.blocks = flow.blocks.filter((item) => item.id !== id);
  flow.lines = flow.lines.filter((line) => line.from !== id && line.to !== id);
  if (selected === id) selected = null;
  changed();
  panel();
}

function connect(from, port, to, slot = null) {
  if (from === to) return;
  const target = block(to);
  const inputs = spec(target).inputs;
  if (inputs === 0) return;
  if (slot === null) {
    const taken = new Set(linesInto(to).map((line) => line.input));
    const limit = inputs === "many" ? 8 : inputs;
    slot = [...Array(limit).keys()].find((number) => !taken.has(number)) ?? 0;
  }
  // A line that would make a loop isn't allowed.
  const reaches = (start, goal) => {
    const waiting = [start], seen = new Set();
    while (waiting.length) {
      const current = waiting.pop();
      if (current === goal) return true;
      if (seen.has(current)) continue;
      seen.add(current);
      waiting.push(...flow.lines.filter((line) => line.from === current).map((line) => line.to));
    }
    return false;
  };
  if (reaches(to, from)) return note("That line would make a loop.", "warning");
  flow.lines = flow.lines.filter((line) => !(line.to === to && line.input === slot));
  flow.lines.push({ from, port, to, input: slot });
  changed();
}

// What a block says about itself on the canvas

function title(item) {
  const settings = item.settings;
  switch (item.kind) {
    case "read": return settings.table === "dataset" ? settings.dataset || "A dataset" : ({ indicator_values: "Indicator values", indicators: "Indicators", averages: "Averages", expenditure: "Expenditure", council_spending: settings.service_area || "Council spending" })[settings.table] || "Read";
    case "save": return settings.name || "Save dataset";
    case "calculate": return settings.name ? `${settings.name} = ${settings.formula || "…"}` : "Calculate";
    case "report_data": return settings.council || "Ready-made report data";
    default: return "";
  }
}

function summary(item) {
  const settings = item.settings;
  const list = (values) => (values || []).join(", ");
  switch (item.kind) {
    case "filter": return (settings.conditions || []).map((line) => `${line.column || "?"} ${BLOCKS.filter.fields[1].choices[line.test] || ""} ${TESTS_WITHOUT_VALUE.has(line.test) ? "" : line.value ?? ""}`).join(settings.match === "any" ? " or " : " and ");
    case "select": return `${settings.mode === "remove" ? "Remove" : "Keep"} ${list(settings.columns)}`;
    case "sort": return (settings.sorts || []).map((line) => `${line.column}${line.descending ? " (down)" : ""}`).join(", ");
    case "group": return `By ${list(settings.by) || "everything"}`;
    case "join": return (settings.pairs || []).map((pair) => `${pair.left} = ${pair.right}`).join(", ");
    case "rank": case "change": case "share": case "group_figure": return settings.name ? `${settings.name} from ${settings.column || "?"}` : "";
    case "top": return `${settings.which === "bottom" ? "Lowest" : "Highest"} ${settings.count} of ${settings.column || "?"}`;
    case "rename": return (settings.renames || []).map((line) => `${line.column} → ${line.name}`).join(", ");
    default: return "";
  }
}

// Drawing

function draw() {
  $("undo").disabled = !history.length;
  $("redo").disabled = !future.length;
  drawNotes();
  if (view === "canvas") drawCanvas(); else drawList();
  drawPalette();
  if (!document.activeElement || !$("right").contains(document.activeElement)) panel();
  else refreshPanelStatus();
}

function drawNotes() {
  const notes = $("notes"), run = state.run;
  notes.replaceChildren();
  if (run.active) {
    const what = run.upto ? `Working out ${BLOCKS[block(run.upto)?.kind]?.label ?? "a block"}` : run.label;
    notes.append(make("div", { className: "message brand" }, `${what}…`,
      make("button", { type: "button", className: "link", onclick: stop }, " Stop")));
  } else if (run.state === "failed" || run.state === "stopped") {
    notes.append(make("div", { className: `message ${run.state === "failed" ? "danger" : ""}` },
      `${run.label}. ${run.error || ""}`, run.saved ? " Your datasets are still the ones from the last run that worked." : ""));
  } else if (run.state === "done" && !run.current) {
    notes.append(make("div", { className: "message" }, "The flow has changed since it last ran. Run it to update your datasets."));
  } else if (run.state === "done" && !run.upto) {
    notes.append(make("div", { className: "message success" }, "Finished. ",
      ...state.datasets.map((item, number) => make("span", {}, number ? ", " : "", make("a", { href: item.url }, item.name), ` (${plural(item.rows, "row")})`))));
  }
}

function note(text, kind = "") {
  $("notes").prepend(make("div", { className: `message ${kind}` }, text));
}

async function stop() {
  await fetch(root.dataset.stop, { method: "POST", headers: { ...csrf, Accept: "application/json" } });
}

function badge(item) {
  const details = info(item.id);
  if (details.error) return make("span", { className: "badge danger", title: details.error }, "Needs fixing");
  if (details.run_error) return make("span", { className: "badge danger", title: details.run_error }, "Failed");
  const counts = Object.values(details.rows || {}).filter((count) => count !== null && count !== undefined);
  if (!counts.length) return null;
  const text = item.kind === "save" ? `${plural(counts[0], "row")} saved` : counts.length > 1 ? counts.map((count) => count.toLocaleString()).join(" · ") : plural(counts[0], "row");
  return make("span", { className: `badge ${details.warning ? "warning" : "success"}`, title: details.warning || "" }, text);
}

let dragging = null, joining = null;

function drawCanvas() {
  const board = $("board");
  for (const old of board.querySelectorAll(".block")) old.remove();
  for (const item of flow.blocks) {
    const description = spec(item);
    const inputs = description.inputs === "many" ? Math.min(8, linesInto(item.id).length + 1) : description.inputs;
    const node = make("div", {
      className: `block${selected === item.id ? " on" : ""}${info(item.id).error ? " problem" : ""}`,
      dataset: { id: item.id, group: description.group },
      style: `left:${item.x}px; top:${item.y}px; width:${WIDTH}px`,
    });
    const face = make("button", {
      type: "button", className: "face", "aria-pressed": String(selected === item.id),
      onclick: () => { selected = item.id; selectedLine = null; drawCanvas(); panel(); },
      onpointerdown: (event) => startDrag(event, item),
    },
    make("span", { className: "kind" }, description.label),
    title(item) ? make("strong", {}, title(item)) : null,
    summary(item) ? make("small", {}, summary(item)) : null,
    badge(item));
    node.append(face);
    for (let slot = 0; slot < inputs; slot++) {
      const label = description.input_names[slot] || (inputs > 1 ? `Input ${slot + 1}` : "Input");
      node.append(make("button", {
        type: "button", className: "port in", title: label, "aria-label": `${label} of ${description.label}`,
        dataset: { slot: String(slot) },
        style: `top:${((slot + 1) / (inputs + 1)) * 100}%`,
        onclick: () => {
          if (joining) { connect(joining.from, joining.port, item.id, slot); joining = null; root.classList.remove("joining"); }
        },
      }));
    }
    description.outputs.forEach((port, number) => {
      const many = description.outputs.length > 1;
      node.append(make("button", {
        type: "button", className: `port out${joining?.from === item.id && joining.port === port ? " on" : ""}`,
        title: many ? port : "Output — click, then click another block's input. Or drag.", "aria-label": `${many ? port : "Output"} of ${description.label}`,
        dataset: { port },
        style: `top:${((number + 1) / (description.outputs.length + 1)) * 100}%`,
        onclick: (event) => { event.stopPropagation(); joining = { from: item.id, port }; root.classList.add("joining"); drawCanvas(); },
        onpointerdown: (event) => startJoin(event, item, port),
      }, many ? make("span", {}, port) : null));
      node.append(make("button", {
        type: "button", className: "next", title: "Add the next block", "aria-label": `Add a block after ${many ? port : description.label}`,
        style: `top:calc(${((number + 1) / (description.outputs.length + 1)) * 100}% - 11px)`,
        onclick: (event) => { event.stopPropagation(); suggest(node, item, port); },
      }, "+"));
    });
    board.append(node);
  }
  const width = Math.max(...flow.blocks.map((item) => item.x + WIDTH + 120), 600);
  const height = Math.max(...flow.blocks.map((item) => item.y + 200), 400);
  board.style.width = `${width}px`;
  board.style.height = `${height}px`;
  drawLines();
}

function portPlace(id, selector) {
  const board = $("board").getBoundingClientRect();
  const port = $("board").querySelector(`.block[data-id="${id}"] ${selector}`);
  if (!port) return null;
  const box = port.getBoundingClientRect();
  return [box.left + box.width / 2 - board.left, box.top + box.height / 2 - board.top];
}

function curve([x1, y1], [x2, y2]) {
  const bend = Math.max(40, Math.abs(x2 - x1) / 2);
  return `M${x1},${y1} C${x1 + bend},${y1} ${x2 - bend},${y2} ${x2},${y2}`;
}

function drawLines(extra = null) {
  const svg = $("lines");
  svg.replaceChildren();
  svg.setAttribute("width", $("board").style.width);
  svg.setAttribute("height", $("board").style.height);
  flow.lines.forEach((line, number) => {
    const from = portPlace(line.from, `.port.out[data-port="${CSS.escape(line.port)}"]`);
    const to = portPlace(line.to, `.port.in[data-slot="${line.input}"]`);
    if (!from || !to) return;
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", curve(from, to));
    path.setAttribute("class", selectedLine === number ? "line on" : "line");
    const hit = document.createElementNS("http://www.w3.org/2000/svg", "path");
    hit.setAttribute("d", curve(from, to));
    hit.setAttribute("class", "hit");
    hit.addEventListener("click", () => { selectedLine = number; selected = null; drawCanvas(); panel(); });
    svg.append(path, hit);
  });
  if (extra) {
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", curve(extra[0], extra[1]));
    path.setAttribute("class", "line on");
    svg.append(path);
  }
}

function boardPoint(event) {
  const board = $("board").getBoundingClientRect();
  return [event.clientX - board.left, event.clientY - board.top];
}

function startDrag(event, item) {
  if (event.button !== 0) return;
  const [x, y] = boardPoint(event);
  dragging = { item, dx: x - item.x, dy: y - item.y, moved: false, before: JSON.stringify(flow) };
  event.currentTarget.setPointerCapture(event.pointerId);
}

function startJoin(event, item, port) {
  if (event.button !== 0 || event.pointerType === "touch") return;
  joining = { from: item.id, port, drag: true, start: portPlace(item.id, `.port.out[data-port="${CSS.escape(port)}"]`) };
  event.currentTarget.setPointerCapture(event.pointerId);
}

document.addEventListener("pointermove", (event) => {
  if (dragging) {
    const [x, y] = boardPoint(event);
    const nx = Math.max(0, Math.round((x - dragging.dx) / 10) * 10), ny = Math.max(0, Math.round((y - dragging.dy) / 10) * 10);
    if (nx !== dragging.item.x || ny !== dragging.item.y) {
      dragging.moved = true;
      dragging.item.x = nx;
      dragging.item.y = ny;
      const node = $("board").querySelector(`.block[data-id="${dragging.item.id}"]`);
      node.style.left = `${nx}px`;
      node.style.top = `${ny}px`;
      drawLines();
    }
  } else if (joining?.drag && joining.start) {
    drawLines([joining.start, boardPoint(event)]);
  }
});

document.addEventListener("pointerup", (event) => {
  if (dragging) {
    const moved = dragging.moved;
    if (moved) {
      history.push(dragging.before);
      future.length = 0;
      lastSaved = JSON.stringify(flow);
      save();
      $("undo").disabled = false;
    }
    dragging = null;
    if (moved) event.preventDefault();
  } else if (joining?.drag) {
    const target = document.elementFromPoint(event.clientX, event.clientY);
    const port = target?.closest(".port.in");
    const node = target?.closest(".block");
    if (node && node.dataset.id !== joining.from) {
      connect(joining.from, joining.port, node.dataset.id, port ? Number(port.dataset.slot) : null);
      joining = null;
      drawCanvas();
    } else if (node) {
      joining = { from: joining.from, port: joining.port }; // a click: wait for an input
      root.classList.add("joining");
      drawCanvas();
    } else {
      joining = null;
      drawLines();
    }
  }
});

function suggest(node, item, port) {
  document.querySelector(".suggest")?.remove();
  const kinds = [...new Set([...(NEXT[item.kind] ?? []), ...COMMON])].filter((kind) => BLOCKS[kind].inputs !== 0);
  const menu = make("div", { className: "suggest", role: "menu" },
    ...kinds.map((kind) => make("button", {
      type: "button", role: "menuitem",
      onclick: () => { menu.remove(); add(kind, item.id, port); },
    }, BLOCKS[kind].label)),
    make("button", { type: "button", role: "menuitem", className: "subtle", onclick: () => menu.remove() }, "Cancel"));
  node.append(menu);
  menu.querySelector("button").focus();
}

function drawList() {
  const list = $("list");
  list.replaceChildren();
  for (const item of order()) {
    const from = linesInto(item.id).map((line) => block(line.from)).filter(Boolean);
    list.append(make("li", {},
      make("button", {
        type: "button", className: `face${info(item.id).error ? " problem" : ""}`, "aria-pressed": String(selected === item.id),
        onclick: () => { selected = item.id; drawList(); panel(); $("right").scrollIntoView({ behavior: "smooth" }); },
      },
      make("span", { className: "kind" }, spec(item).label, from.length ? ` · from ${from.map((other) => spec(other).label + (title(other) ? `: ${title(other)}` : "")).join(" and ")}` : ""),
      title(item) ? make("strong", {}, title(item)) : null,
      summary(item) ? make("small", {}, summary(item)) : null,
      badge(item))));
  }
}

function order() {
  const done = new Set(), result = [];
  while (result.length < flow.blocks.length) {
    const ready = flow.blocks.filter((item) => !done.has(item.id) && linesInto(item.id).every((line) => done.has(line.from)))
      .sort((a, b) => a.y - b.y || a.x - b.x);
    if (!ready.length) return [...result, ...flow.blocks.filter((item) => !done.has(item.id))];
    for (const item of ready) { done.add(item.id); result.push(item); }
  }
  return result;
}

function drawPalette() {
  const palette = $("palette");
  if (palette.childElementCount) return;
  const groups = {};
  for (const [kind, description] of Object.entries(BLOCKS)) (groups[description.group] ??= []).push([kind, description]);
  for (const [group, kinds] of Object.entries(groups)) {
    palette.append(make("h2", {}, group));
    for (const [kind, description] of kinds) {
      palette.append(make("button", { type: "button", title: description.help, onclick: () => add(kind) }, description.label));
    }
  }
}

// The settings of the chosen block, or of the flow when none is chosen

function panel() {
  const pane = $("right");
  pane.replaceChildren();
  if (selectedLine !== null && flow.lines[selectedLine]) {
    const line = flow.lines[selectedLine];
    pane.append(make("h2", {}, "Line"),
      make("p", {}, `From ${spec(block(line.from)).label} to ${spec(block(line.to)).label}.`),
      make("button", { type: "button", onclick: () => { flow.lines.splice(selectedLine, 1); selectedLine = null; changed(); panel(); } }, "Remove line"));
    return;
  }
  const item = selected && block(selected);
  if (!item) return flowPanel(pane);
  const description = spec(item);
  pane.append(make("h2", {}, description.label), make("p", { className: "help" }, description.help));
  pane.append(make("div", { id: "block-status" }));
  inputsPanel(pane, item);
  for (const definition of description.fields) {
    if (definition.when && !definition.when.slice(1).includes(item.settings[definition.when[0]] ?? "")) continue;
    const control = control_for(item, definition);
    if (control) pane.append(control);
  }
  pane.append(make("div", { className: "actions" },
    description.outputs.length ? make("button", { type: "button", onclick: () => inspect(item.id, description.outputs[0]) }, "Show rows") : null,
    make("button", { type: "button", onclick: () => remove(item.id) }, "Delete block")));
  refreshPanelStatus();
}

function refreshPanelStatus() {
  const box = $("block-status");
  if (!box || !selected) return;
  const details = info(selected);
  box.replaceChildren();
  if (details.error) box.append(make("div", { className: "message danger" }, details.error));
  else if (details.run_error) box.append(make("div", { className: "message danger" }, details.run_error));
  if (details.warning) box.append(make("div", { className: "message warning" }, details.warning));
}

function inputsPanel(pane, item) {
  const description = spec(item);
  if (description.inputs === 0) return;
  const count = description.inputs === "many" ? Math.min(8, linesInto(item.id).length + 1) : description.inputs;
  const sources = flow.blocks.filter((other) => other.id !== item.id && spec(other).outputs.length);
  for (let slot = 0; slot < count; slot++) {
    const line = flow.lines.find((other) => other.to === item.id && other.input === slot);
    const choices = [["", "Nothing yet"]];
    for (const other of sources) {
      for (const port of spec(other).outputs) {
        choices.push([`${other.id}|${port}`, `${spec(other).label}${title(other) ? `: ${title(other)}` : ""}${spec(other).outputs.length > 1 ? ` (${port})` : ""}`]);
      }
    }
    const select = options(make("select", {
      onchange: (event) => {
        flow.lines = flow.lines.filter((other) => !(other.to === item.id && other.input === slot));
        if (event.target.value) {
          const [from, port] = event.target.value.split("|");
          connect(from, port, item.id, slot);
        } else changed();
        panel();
      },
    }), choices, line ? `${line.from}|${line.port}` : "");
    const label = description.input_names[slot] ? `${description.input_names[slot]} table` : count > 1 ? `Table ${slot + 1}` : "Rows from";
    pane.append(field(label, select));
  }
}

function columnChoices(columns, kinds = null, now = "") {
  const choices = [["", "Choose…"]];
  for (const [column, type] of columns ?? []) {
    if (!kinds || kinds.includes(type)) choices.push([column, `${column} (${type === "flag" ? "true/false" : type})`]);
  }
  if (now && !choices.some(([value]) => value === now)) choices.push([now, `${now} (doesn't reach this block)`]);
  return choices;
}

function set(item, key, value, { redraw = true } = {}) {
  item.settings[key] = value;
  changed();
  if (redraw) panel();
}

function rowsEditor(item, key, makeRow, blankRow, addLabel) {
  const box = make("div", { className: "rows-editor" });
  const rows = item.settings[key] ?? [];
  rows.forEach((row, number) => {
    box.append(make("div", { className: "row" }, ...makeRow(row, number),
      make("button", { type: "button", className: "subtle", "aria-label": "Remove", onclick: () => { rows.splice(number, 1); set(item, key, rows); } }, "×")));
  });
  box.append(make("button", { type: "button", className: "link", onclick: () => { rows.push(structuredClone(blankRow)); set(item, key, rows); } }, addLabel));
  return box;
}

function control_for(item, definition) {
  const settings = item.settings, key = definition.name;
  const columns = allInputColumns(item.id);
  const update = (value, redraw = false) => set(item, key, value, { redraw });
  const typing = (value) => { settings[key] = value; debouncedChange(); };
  switch (definition.type) {
    case "choice":
      return field(definition.label, options(make("select", { onchange: (event) => update(event.target.value, true) }),
        Object.entries(definition.choices), settings[key]));
    case "dataset":
      return field(definition.label, options(make("select", { onchange: (event) => update(event.target.value, true) }),
        [["", "Choose…"], ...start.datasets.map((value) => [value, value])], settings[key]),
        start.datasets.length ? "" : "You have no datasets from other flows yet.");
    case "council":
      return field(definition.label, options(make("select", { onchange: (event) => update(event.target.value, true) }),
        [["", "Choose…"], ...start.councils.map((value) => [value, value])], settings[key]));
    case "area":
      return field(definition.label, options(make("select", { onchange: (event) => update(event.target.value, true) }),
        [["", "All"], ...start.areas.map((value) => [value, value])], settings[key]));
    case "source":
      return field(definition.label, options(make("select", { onchange: (event) => update(event.target.value, true) }),
        [["", "Choose…"], ...start.sources], settings[key]));
    case "text":
      return field(definition.label, make("input", { value: settings[key] ?? "", maxLength: 200, oninput: (event) => typing(event.target.value) }));
    case "number":
      return field(definition.label, make("input", { type: "number", value: settings[key] ?? "", oninput: (event) => typing(event.target.value === "" ? "" : Number(event.target.value)) }));
    case "column":
      return field(definition.label, options(make("select", { onchange: (event) => update(event.target.value, true) }),
        columnChoices(columns, definition.kinds, settings[key]), settings[key]));
    case "columns": {
      const chosen = settings[key] ?? [];
      const box = make("div", { className: "chips-editor" },
        ...chosen.map((column, number) => make("span", { className: "chip" }, column,
          make("button", { type: "button", className: "subtle", "aria-label": `Remove ${column}`, onclick: () => { chosen.splice(number, 1); update(chosen, true); } }, "×"))));
      const left = columns.filter(([column]) => !chosen.includes(column));
      const adder = options(make("select", {
        onchange: (event) => {
          if (event.target.value === "*") update([...chosen, ...left.map(([column]) => column)], true);
          else if (event.target.value) update([...chosen, event.target.value], true);
        },
      }), [["", "Add a column…"], ...(left.length > 1 ? [["*", "All the others"]] : []), ...left.map(([column]) => [column, column])], "");
      box.append(adder);
      return field(definition.label + (definition.optional ? " (optional)" : ""), box);
    }
    case "formula": {
      const area = make("textarea", { className: "code", value: settings[key] ?? "", spellcheck: false, rows: 3, oninput: (event) => typing(event.target.value) });
      const insert = options(make("select", {
        onchange: (event) => {
          if (!event.target.value) return;
          const text = /^[A-Za-z_]\w*$/.test(event.target.value) ? event.target.value : `[${event.target.value}]`;
          area.setRangeText(text, area.selectionStart, area.selectionEnd, "end");
          typing(area.value);
          event.target.value = "";
          area.focus();
        },
      }), [["", "Insert a column…"], ...columns.map(([column]) => [column, column])], "");
      const help = make("details", {}, make("summary", {}, "Functions"),
        make("p", {}, "Use + - * / ^, = != < > <= >=, and, or, not, & to join text, \"quotes\" for text, [square brackets] for column names with spaces, and blank."),
        make("ul", { className: "functions" }, ...Object.values(start.functions).map((text) => make("li", { className: "code" }, text))));
      return make("div", {}, field(definition.label, area), insert, help);
    }
    case "conditions":
      return field(definition.label, rowsEditor(item, key, (row) => [
        options(make("select", { "aria-label": "Column", onchange: (event) => { row.column = event.target.value; changed(); } }), columnChoices(columns, null, row.column), row.column),
        options(make("select", { "aria-label": "Test", onchange: (event) => { row.test = event.target.value; changed(); panel(); } }), Object.entries(definition.choices), row.test),
        TESTS_WITHOUT_VALUE.has(row.test) ? null : make("input", { "aria-label": "Value", value: row.value ?? "", oninput: (event) => { row.value = event.target.value; debouncedChange(); } }),
      ], { column: "", test: "=", value: "" }, "Add a test"));
    case "sorts":
      return field(definition.label, rowsEditor(item, key, (row) => [
        options(make("select", { "aria-label": "Column", onchange: (event) => { row.column = event.target.value; changed(); } }), columnChoices(columns, null, row.column), row.column),
        options(make("select", { "aria-label": "Direction", onchange: (event) => { row.descending = event.target.value === "down"; changed(); } }), [["up", "Lowest first"], ["down", "Highest first"]], row.descending ? "down" : "up"),
      ], { column: "", descending: false }, "Add a column"));
    case "measures":
      return field(definition.label, rowsEditor(item, key, (row) => [
        options(make("select", { "aria-label": "Figure", onchange: (event) => { row.how = event.target.value; changed(); panel(); } }), Object.entries(definition.choices), row.how),
        row.how === "count" ? null : options(make("select", { "aria-label": "Of", onchange: (event) => { row.column = event.target.value; changed(); } }), columnChoices(columns, null, row.column), row.column),
        make("input", { "aria-label": "Column name", placeholder: "Name", value: row.name ?? "", oninput: (event) => { row.name = event.target.value; debouncedChange(); } }),
      ], { how: "mean", column: "", name: "" }, "Add a figure"));
    case "renames":
      return field(definition.label, rowsEditor(item, key, (row) => [
        options(make("select", { "aria-label": "Column", onchange: (event) => { row.column = event.target.value; if (!row.name) row.name = event.target.value; changed(); panel(); } }), columnChoices(columns, null, row.column), row.column),
        make("input", { "aria-label": "New name", placeholder: "New name", value: row.name ?? "", oninput: (event) => { row.name = event.target.value; debouncedChange(); } }),
      ], { column: "", name: "" }, "Rename another"));
    case "pairs": {
      const left = inputColumns(item.id, 0) ?? [], right = inputColumns(item.id, 1) ?? [];
      return field(definition.label, rowsEditor(item, key, (row) => [
        options(make("select", { "aria-label": "Left column", onchange: (event) => { row.left = event.target.value; if (!row.right && right.some(([column]) => column === row.left)) row.right = row.left; changed(); panel(); } }), columnChoices(left, null, row.left), row.left),
        make("span", {}, "="),
        options(make("select", { "aria-label": "Right column", onchange: (event) => { row.right = event.target.value; changed(); } }), columnChoices(right, null, row.right), row.right),
      ], { left: "", right: "" }, "Match another column"));
    }
    case "descriptions": {
      const descriptions = settings[key] ??= {};
      const box = make("details", {}, make("summary", {}, definition.label),
        ...columns.map(([column]) => field(column, make("input", { value: descriptions[column] ?? "", maxLength: 500, oninput: (event) => { descriptions[column] = event.target.value; debouncedChange(); } }))));
      return box;
    }
    case "notes":
      return field(definition.label, rowsEditor(item, key, (row) => [
        make("input", { "aria-label": "Theme", placeholder: "Theme, such as Education: Primary Schools", value: row.theme ?? "", oninput: (event) => { row.theme = event.target.value; debouncedChange(); } }),
        make("textarea", { "aria-label": "Line", value: row.note ?? "", rows: 2, oninput: (event) => { row.note = event.target.value; debouncedChange(); } }),
      ], { theme: "", note: "" }, "Add a line"));
  }
  return null;
}

let typingTimer = null;
function debouncedChange() {
  clearTimeout(typingTimer);
  typingTimer = setTimeout(() => changed(), 400);
}

function flowPanel(pane) {
  const nameBox = make("input", { value: name, maxLength: 100, oninput: (event) => { name = event.target.value; $("flow-name").value = name; save(); } });
  pane.append(make("h2", {}, "This flow"),
    make("p", { className: "help" }, "Choose a block to change it, or add one from the left. Click a block's + to add the next one after it."),
    field("Name", nameBox),
    make("label", { className: "tick" }, make("input", { type: "checkbox", checked: keepUpdated, onchange: (event) => { keepUpdated = event.target.checked; save(); } }), "Run again when my data changes"));
  if (state.datasets.length) {
    pane.append(make("h2", {}, "Datasets"), ...state.datasets.map((item) => make("div", {}, make("a", { href: item.url }, item.name), make("small", {}, ` ${plural(item.rows, "row")}`))));
  }
  pane.append(make("div", { className: "actions" },
    make("a", { className: "button", href: root.dataset.save.replace(/save$/, "file") }, "Download"),
    make("form", { method: "post", action: root.dataset.save.replace(/save$/, "delete") },
      make("input", { type: "hidden", name: "csrfmiddlewaretoken", value: csrf["X-CSRFToken"] }),
      make("button", { type: "submit", onclick: (event) => { if (!confirm("Delete this flow and its datasets?")) event.preventDefault(); } }, "Delete flow"))));
}

// Rows of a block

async function inspect(id, port) {
  shown = { id, port };
  const box = $("inspect");
  box.hidden = false;
  box.replaceChildren(make("p", {}, "Loading…"));
  const answer = await fetch(root.dataset.block.replace("BLOCK", id), { headers: { Accept: "application/json" } });
  const result = answer.ok ? await answer.json() : { missing: true };
  const item = block(id);
  box.replaceChildren();
  const close = make("button", { type: "button", className: "subtle", onclick: () => { box.hidden = true; shown = null; } }, "Close");
  const outputs = result.outputs ?? {};
  const ports = Object.keys(outputs);
  const heading = make("div", { className: "bar" }, make("strong", {}, `${spec(item).label}${title(item) ? `: ${title(item)}` : ""}`));
  if (ports.length > 1) {
    heading.append(options(make("select", { onchange: (event) => inspect(id, event.target.value) }), ports.map((value) => [value, value]), port));
  }
  heading.append(close);
  box.append(heading);
  const table = outputs[port] ?? outputs[ports[0]];
  if (result.missing || !table) {
    box.append(make("p", {}, result.error || (state.run.active ? "Working it out…" : "The flow has changed since this was worked out.")),
      state.run.active ? null : make("button", { type: "button", className: "primary", onclick: () => run(id) }, "Work out the rows up to here"));
    return;
  }
  const head = make("tr", {}, ...table.columns.map(([column, type]) => make("th", { className: type === "number" ? "number" : "", title: type }, column)));
  const body = table.rows.map((row) => make("tr", {}, ...row.map((value, number) => make("td", { className: table.columns[number]?.[1] === "number" ? "number" : "" },
    value === null ? "" : typeof value === "number" ? value.toLocaleString(undefined, { maximumFractionDigits: 6 }) : String(value)))));
  box.append(make("div", { className: "scroll", tabIndex: 0, role: "region", "aria-label": "Rows" }, make("table", { className: "data" }, make("thead", {}, head), make("tbody", {}, ...body))),
    make("small", {}, `${plural(table.rows_total, "row")} and ${plural(table.columns.length, "column")}. Shows up to 100 rows.`));
}

// Starting up

$("flow-name").value = name;
$("flow-name").addEventListener("input", (event) => { name = event.target.value; save(); });
$("undo").addEventListener("click", undo);
$("redo").addEventListener("click", redo);
$("run").addEventListener("click", () => run());
for (const [button, which] of [[$("view-canvas"), "canvas"], [$("view-list"), "list"]]) {
  button.addEventListener("click", () => setView(which));
}

function setView(which) {
  view = which;
  $("view-canvas").setAttribute("aria-pressed", String(which === "canvas"));
  $("view-list").setAttribute("aria-pressed", String(which === "list"));
  $("stage").hidden = which !== "canvas";
  $("list").hidden = which !== "list";
  draw();
}

document.addEventListener("keydown", (event) => {
  const typingHere = event.target.closest?.("input, textarea, select");
  if ((event.ctrlKey || event.metaKey) && !typingHere) {
    if (event.key === "z" && !event.shiftKey) { event.preventDefault(); undo(); }
    if (event.key === "y" || (event.key === "z" && event.shiftKey)) { event.preventDefault(); redo(); }
  }
  if (event.key === "Escape") {
    joining = null;
    root.classList.remove("joining");
    document.querySelector(".suggest")?.remove();
    drawCanvas();
  }
  if ((event.key === "Delete" || event.key === "Backspace") && !typingHere) {
    if (selectedLine !== null) { flow.lines.splice(selectedLine, 1); selectedLine = null; changed(); panel(); }
    else if (selected) remove(selected);
  }
});
$("stage").addEventListener("click", (event) => {
  if (event.target === $("stage") || event.target === $("board") || event.target === $("lines")) {
    selected = null;
    selectedLine = null;
    joining = null;
    root.classList.remove("joining");
    drawCanvas();
    panel();
  }
});
window.addEventListener("resize", () => drawLines());

setView(matchMedia("(max-width: 50rem)").matches ? "list" : "canvas");
if (state.run.active) watch();
