// The visual designer. A design is plain data (see reports/designs.py). The server turns it
// into Jinja2 and CSS, fills it in, and sends back the real result to show on the canvas.
// The panels are in designer/: ui.js (controls), tokens.js (data in text), panels.js.

import { $, button, closePop, hooks, icon, make, popover } from "./designer/ui.js";
import { ctx as tokenContext } from "./designer/tokens.js";
import { DEFAULT_STYLE, P, applyQuick, columnsOf, elementPanel, manyPanel, pagePanel, showTab, sourceFor } from "./designer/panels.js";

const start = JSON.parse($("design-data").textContent);
const root = $("designer");
const { kind, datasets, snippets, images, pictures, values } = start;
const state = {
  name: start.name, size: start.size, body: start.body,
  use_code: start.use_code, html: start.html, css: start.css,
};
let version = start.version, chosen = [], made = { html: "", css: "" }, choices = [], show = "";
const isSnippet = kind === "snippet";
const csrf = { "X-CSRFToken": document.querySelector("[name=csrfmiddlewaretoken]").value };

const TYPES = {
  text: "Text", image: "Image", chart: "Chart", table: "Table", trend: "Trend arrow", badge: "Rank badge",
  snippet: "Snippet", contents: "Contents list", list: "List", html: "Code",
};

// What can be added, in groups. Some are text boxes made ready for one job.
const PALETTE = [
  ["Text", [["text", "Text"], ["heading", "Heading"], ["number", "Figure"], ["list", "List"]]],
  ["Shapes and pictures", [["box", "Box"], ["line", "Line"], ["image", "Image"]]],
  ["Data", [["table", "Table"], ["chart", "Chart"], ["trend", "Trend arrow"], ["badge", "Rank badge"]]],
  ["Page", [["pages", "Page number"], ["contents", "Contents"]]],
  ["Advanced", [["html", "Code"]]],
];

// The view: zoom and the grid, remembered on this computer.
const view = { grid: false, snap: false, size: 5, ...JSON.parse(localStorage.getItem("designer-view") || "{}") };
const saveView = () => { localStorage.setItem("designer-view", JSON.stringify(view)); place(); };

const current = () => (chosen.length === 1 ? state.body.elements.find((item) => item.id === chosen[0]) : null);
const chosenItems = () => state.body.elements.filter((item) => chosen.includes(item.id));

function label(item) {
  if (item.name) return item.name;
  if (item.type === "text" || item.type === "list") {
    const words = item.text.replace(/\{%[\s\S]*?%\}|\{#[\s\S]*?#\}/g, " ").replace(/<[^>]*>/g, "").replace(/\{\{\s*([^}|]*?)(\|[^}]*)?\s*\}\}/g, (_, what) => `[${what.replace(/^(row|vars)\.|^row\["|"\]$/g, "")}]`).trim();
    return words.slice(0, 60) || (item.type === "list" ? "List" : item.h <= 1.5 || item.w <= 1.5 ? "Line" : "Box");
  }
  if (item.type === "snippet") return snippets.find((entry) => entry.id === item.snippet)?.name ?? TYPES.snippet;
  if (item.type === "chart") return `Chart: ${item.series.map((line) => line.column).join(", ") || "empty"}`;
  if (item.type === "image") return item.icon ? `Icon: ${item.icon}` : pictures[item.picture] || images.find((entry) => entry.id === item.image)?.name || "Image";
  return TYPES[item.type];
}
const typeName = (item) => TYPES[item.type];

// Adding elements

function newData() {
  if (isSnippet) return null;
  const used = [...state.body.elements].reverse().find((item) => item.data)?.data.source;
  const source = used || state.body.repeat?.data.source || datasets[0]?.name;
  if (!source) return null;
  const by = state.body.repeat?.column;
  const filters = by && columnsOf(source).some((item) => item.name === by) ? [{ column: by, is: true, op: "is", value: "{{ each }}" }] : [];
  return { source, filters, sort: "", descending: false, limit: 0 };
}

const field = (name) => (/^[A-Za-z]\w*$/.test(name) ? `row.${name}` : `row[${JSON.stringify(name)}]`);

function newElement(type, at = null) {
  if (type.startsWith("snippet:")) {
    // One of the person's own snippets, at the size it was designed.
    const found = snippets.find((entry) => String(entry.id) === type.slice(8));
    const item = newElement("snippet", at);
    if (found) {
      const fit = Math.min(1, state.size[0] / (found.size?.[0] || 1), state.size[1] / (found.size?.[1] || 1));
      Object.assign(item, { snippet: found.id, w: round((found.size?.[0] ?? item.w) * fit), h: round((found.size?.[1] ?? item.h) * fit) });
      item.x = at ? Math.round(at[0] - item.w / 2) : Math.round((state.size[0] - item.w) / 2);
      item.y = at ? Math.round(at[1] - item.h / 2) : Math.round((state.size[1] - item.h) / 2);
    }
    return item;
  }
  const [width, height] = state.size;
  const style = structuredClone({ ...DEFAULT_STYLE, size: isSnippet ? 9 : 12 });
  const item = { type, data: null, css: "", style, name: "", hidden: false, locked: false, show_if: null, rules: [] };
  const shape = {
    text: [0.4, 0.1], heading: [0.5, 0.08], number: [0.15, 0.12], list: [0.3, 0.3], box: [0.3, 0.2], line: [0.4, 0], image: [0.2, 0.2],
    chart: [0.6, 0.5], table: [0.6, 0.5], trend: [0.1, 0.1], badge: [0.1, 0.15], snippet: [0.6, 0.4], contents: [0.5, 0.7],
    pages: [0.15, 0.05], html: [0.4, 0.3],
  }[type];
  [item.w, item.h] = [Math.max(5, Math.round(width * shape[0])), type === "line" ? 0.5 : Math.max(5, Math.round(height * shape[1]))];
  item.x = at ? Math.round(at[0] - item.w / 2) : Math.round((width - item.w) / 2);
  item.y = at ? Math.round(at[1] - item.h / 2) : Math.round((height - item.h) / 2);
  if (["chart", "table", "trend", "badge", "snippet", "list", "number"].includes(type)) item.data = newData();
  const columns = columnsOf(sourceFor(item));
  const numbers = columns.filter((entry) => entry.number).map((entry) => entry.name);
  const words = columns.filter((entry) => !entry.number).map((entry) => entry.name);
  const likely = (list, ...names) => names.find((name) => list.includes(name)) ?? list[0] ?? "";
  if (["text", "heading", "number", "box", "line", "pages"].includes(type)) {
    item.type = "text";
    item.rich = false;
    item.text = { text: "Write here", heading: "A heading", box: "", line: "", pages: "Page {{ page_number }} of {{ page_count }}" }[type] ?? "";
    if (type === "heading") applyQuick([style], "Heading");
    if (type === "box") applyQuick([style], "Card");
    if (type === "line") style.background = "#d3d3d3";
    if (type === "pages") Object.assign(style, { size: 9, align: "right", color: "#616161" });
    if (type === "number") {
      const value = likely(numbers, "value");
      item.text = value ? `{{ ${field(value)}|number("#,##0.##") }}` : "{{ page_number }}";
      applyQuick([style], "Big number");
    }
  } else if (type === "list") Object.assign(item, { rich: false, text: words[0] ? `{{ ${field(likely(words, "council", "name", "label"))} }}` : "", marker: "bullets", empty: "" });
  else if (type === "html") item.text = "<p>Your own HTML and {{ report.name }}</p>";
  else if (type === "image") Object.assign(item, { image: images[0]?.id ?? 0, fill: false, picture: images.length ? "" : "scotland", icon: "", highlight: values.includes("council") ? "{{ vars.council }}" : "", highlight_color: "#5d2381" });
  else if (type === "badge") Object.assign(item, { value: likely(numbers, "family_rank") });
  else if (type === "contents") Object.assign(item, { columns: 1, stacked: false, header: "#2b4563" });
  else if (type === "trend") Object.assign(item, { change: likely(numbers, "value_change"), better: likely(numbers, "value_better"), caption: true });
  else if (type === "snippet") Object.assign(item, { snippet: snippets[0]?.id ?? 0, by: "", columns: 0, rows: 0, gap: 5 });
  else if (type === "chart") {
    const value = likely(numbers, "value");
    Object.assign(item, {
      kind: "line", across: likely(words, "year"), legend: true, low: "", high: "", format: "#,##0.##", dashed: "",
      ends: false, mark: "", mark_color: "#5d2381", line: "", rank: "", signs: false, band: "",
      series: value ? [{ column: value, label: value, color: "#5d2381" }] : [],
    });
  } else if (type === "table") {
    Object.assign(item, {
      heading: "", group: "", split: false, across: 1, gap: 8, below: false, mark: "", mark_color: "#5d2381", stripes: true, header: "#2b4563",
      header_text: "#ffffff", stripe: "#eeeeee", lines: "", line_color: "#cccccc", cell_padding: 0,
      columns: columns.slice(0, 4).map((entry) => ({
        text: entry.number ? `{{ ${field(entry.name)}|number("#,##0.##") }}` : `{{ ${field(entry.name)} }}`, label: entry.name,
        align: entry.number ? "right" : "left", width: 0, change: "", better: "", spark: "", bold: false, rules: [],
      })),
    });
  }
  return item;
}

const nextId = () => Math.max(0, ...state.body.elements.map((entry) => entry.id)) + 1;

function add(...items) {
  for (const item of items) {
    item.id = nextId();
    state.body.elements.push(item);
  }
  chosen = items.map((item) => item.id);
  showTab("content");
  changed();
  refresh();
}

function remove() {
  state.body.elements = state.body.elements.filter((item) => !chosen.includes(item.id));
  chosen = [];
  changed();
  refresh();
}

function duplicate() {
  const copies = chosenItems().map((item) => ({ ...structuredClone(item), x: item.x + 5, y: item.y + 5 }));
  if (copies.length) add(...copies);
}

function reorder(step) {
  const list = state.body.elements;
  const moving = list.filter((item) => chosen.includes(item.id)), rest = list.filter((item) => !chosen.includes(item.id));
  if (!moving.length) return;
  let at;
  if (step === Infinity) at = rest.length;
  else if (step === -Infinity) at = 0;
  else {
    const first = list.indexOf(moving[0]);
    const before = list.slice(0, first).filter((item) => !chosen.includes(item.id)).length;
    at = Math.min(Math.max(before + step, 0), rest.length);
  }
  rest.splice(at, 0, ...moving);
  state.body.elements = rest;
  changed();
  refresh();
}

// Lining things up: to the page, or to each other.
function align(way, toPage) {
  const items = chosenItems().filter((item) => !item.locked);
  if (!items.length) return;
  const [width, height] = state.size;
  const box = toPage || items.length === 1 ? { left: 0, top: 0, right: width, bottom: height }
    : { left: Math.min(...items.map((i) => i.x)), top: Math.min(...items.map((i) => i.y)), right: Math.max(...items.map((i) => i.x + i.w)), bottom: Math.max(...items.map((i) => i.y + i.h)) };
  for (const item of items) {
    if (way === "left") item.x = box.left;
    if (way === "right") item.x = box.right - item.w;
    if (way === "center") item.x = round((box.left + box.right - item.w) / 2);
    if (way === "top") item.y = box.top;
    if (way === "bottom") item.y = box.bottom - item.h;
    if (way === "middle") item.y = round((box.top + box.bottom - item.h) / 2);
  }
  changed();
  place();
  panel();
}

function distribute(axis) {
  const items = chosenItems().filter((item) => !item.locked);
  if (items.length < 3) return;
  const [at, size] = axis === "x" ? ["x", "w"] : ["y", "h"];
  items.sort((a, b) => a[at] - b[at]);
  const first = items[0], last = items.at(-1);
  const room = last[at] + last[size] - first[at] - items.reduce((sum, item) => sum + item[size], 0);
  let next = first[at] + first[size];
  for (const item of items.slice(1, -1)) {
    next += room / (items.length - 1);
    item[at] = round(next);
    next += item[size];
  }
  changed();
  place();
}

function same(size) {
  const items = chosenItems();
  const wanted = (state.body.elements.find((item) => item.id === chosen.at(-1)) ?? items[0])[size];
  for (const item of items) if (!item.locked) item[size] = wanted;
  changed();
  place();
}

// Copy and paste, also between pages and snippets, through this browser's storage.
function copy() {
  if (!chosen.length) return;
  localStorage.setItem("designer-clipboard", JSON.stringify({ from: root.dataset.save, items: chosenItems() }));
  note(`Copied ${chosen.length === 1 ? `“${label(current())}”` : `${chosen.length} things`}. Paste them on any page with Ctrl+V.`);
}

function paste() {
  const found = JSON.parse(localStorage.getItem("designer-clipboard") || "null");
  if (!found?.items?.length || state.use_code) return;
  const here = found.from === root.dataset.save;
  add(...found.items.map((item) => ({ ...item, x: item.x + (here ? 5 : 0), y: item.y + (here ? 5 : 0) })));
}

function copyStyle() {
  const item = current();
  if (!item) return;
  localStorage.setItem("designer-style", JSON.stringify(item.style));
  note("Style copied. Choose other things and paste the style onto them.");
}

function pasteStyle() {
  const style = JSON.parse(localStorage.getItem("designer-style") || "null");
  if (!style) return;
  for (const item of chosenItems()) item.style = { ...structuredClone(style), size: style.size };
  changed();
  panel();
}

let noteTimer = 0;
function note(text) {
  $("toast").textContent = text;
  $("toast").hidden = false;
  clearTimeout(noteTimer);
  noteTimer = setTimeout(() => { $("toast").hidden = true; }, 3500);
}

// The panel on the right

function panel() {
  const pane = $("right"), open = pane.scrollTop;
  const focused = document.activeElement && pane.contains(document.activeElement) ? document.activeElement.id : "";
  let parts;
  if (state.use_code) parts = [make("div", { className: "message" }, "This uses your own code. The Code view has it, and a way back to the design.")];
  else if (chosen.length > 1) parts = manyPanel(chosenItems());
  else if (current()) parts = elementPanel(current());
  else parts = pagePanel();
  pane.replaceChildren(...parts.filter(Boolean));
  pane.scrollTop = open;
  if (focused) $(focused)?.focus({ preventScroll: true });
}

// The list on the left

let dragging = null;
function layers() {
  $("layers").replaceChildren(...[...state.body.elements].reverse().map((item) => {
    const line = make("li", { draggable: !state.use_code, className: item.hidden ? "hidden-item" : "" });
    const pick = button("", (event) => choose(item.id, event.shiftKey || event.ctrlKey || event.metaKey), "name", { "aria-pressed": String(chosen.includes(item.id)), disabled: state.use_code });
    pick.append(make("span", {}, label(item)));
    pick.addEventListener("dblclick", () => {
      const box = make("input", { value: item.name || label(item), "aria-label": "Name", className: "rename" });
      const done = (keep) => { if (keep) { item.name = box.value.trim() === label({ ...item, name: "" }) ? "" : box.value.trim().slice(0, 100); changed(); } refresh(); };
      box.addEventListener("keydown", (event) => { if (event.key === "Enter") done(true); if (event.key === "Escape") done(false); });
      box.addEventListener("blur", () => done(true));
      pick.replaceWith(box);
      box.select();
    });
    const eye = button(icon(item.hidden ? "hidden" : "eye"), () => { item.hidden = !item.hidden; changed(); refresh(); }, "icon", { title: item.hidden ? "Show it in the report" : "Hide it from the report", "aria-label": `${item.hidden ? "Show" : "Hide"} ${label(item)}`, "aria-pressed": String(item.hidden), disabled: state.use_code });
    const lock = button(icon(item.locked ? "lock" : "unlock"), () => { item.locked = !item.locked; changed(); refresh(); }, "icon", { title: item.locked ? "Unlock" : "Lock in place", "aria-label": `${item.locked ? "Unlock" : "Lock"} ${label(item)}`, "aria-pressed": String(item.locked), disabled: state.use_code });
    line.append(pick, eye, lock);
    line.addEventListener("dragstart", (event) => { dragging = item.id; event.dataTransfer.effectAllowed = "move"; });
    line.addEventListener("dragover", (event) => { if (dragging !== null) { event.preventDefault(); line.classList.add("drop"); } });
    line.addEventListener("dragleave", () => line.classList.remove("drop"));
    line.addEventListener("drop", (event) => {
      event.preventDefault();
      const list = state.body.elements, from = list.findIndex((entry) => entry.id === dragging), to = list.findIndex((entry) => entry.id === item.id);
      if (from >= 0 && to >= 0 && from !== to) { list.splice(to, 0, ...list.splice(from, 1)); changed(); refresh(); }
      dragging = null;
    });
    line.addEventListener("dragend", () => { dragging = null; });
    return line;
  }));
  $("layers-empty").hidden = state.body.elements.length > 0;
}

function choose(id, adding = false) {
  if (adding) chosen = chosen.includes(id) ? chosen.filter((other) => other !== id) : [...chosen, id];
  else chosen = id === null ? [] : [id];
  refresh();
}

// The canvas

const frame = $("frame"), overlay = $("overlay"), canvas = $("canvas"), stage = $("stage");
const PX = 96 / 25.4;
const narrow = window.matchMedia("(max-width: 75rem)");
let scale = 1;
const round = (value) => Math.round(value * 2) / 2;

function place() {
  const [width, height] = state.size;
  const room = [stage.clientWidth - 32, stage.clientHeight - 32];
  const fit = Math.min(room[0] / (width * PX), room[1] > 300 && !narrow.matches ? room[1] / (height * PX) : 9, 4);
  scale = Number($("zoom").value) || Math.max(fit, 0.1);
  canvas.style.width = `${width * PX * scale}px`;
  canvas.style.height = `${height * PX * scale}px`;
  Object.assign(frame.style, { width: `${width * PX}px`, height: `${height * PX}px`, transform: `scale(${scale})` });
  overlay.classList.toggle("off", state.use_code);
  overlay.classList.toggle("grid", view.grid);
  overlay.style.backgroundSize = `${view.size * PX * scale}px ${view.size * PX * scale}px`;
  for (const node of overlay.querySelectorAll(".handle")) {
    const item = state.body.elements.find((entry) => String(entry.id) === node.dataset.id);
    if (item) position(node, item);
  }
}

function position(node, item) {
  const [width, height] = state.size;
  const box = { left: item.x / width, top: item.y / height, width: item.w / width, height: item.h / height };
  for (const [name, value] of Object.entries(box)) node.style[name] = `${value * 100}%`;
  // Move the real thing too, so it follows without waiting for the server.
  const name = isSnippet ? `${item.type}-${item.id}` : `${kind}-${item.type}-${item.id}`;
  const real = frame.contentDocument?.querySelector(`.page > .${name}`);
  if (real) for (const [key, value] of Object.entries(box)) real.style[key] = `${value * 100}%`;
}

const GRIPS = { nw: [0, 0], n: [0.5, 0], ne: [1, 0], e: [1, 0.5], se: [1, 1], s: [0.5, 1], sw: [0, 1], w: [0, 0.5] };

function handles() {
  overlay.querySelectorAll(".handle").forEach((node) => node.remove());
  overlay.append(...state.body.elements.map((item) => {
    const node = make("button", { type: "button", className: "handle", "aria-label": label(item) });
    node.dataset.id = item.id;
    node.classList.toggle("hidden-item", item.hidden);
    node.classList.toggle("locked", item.locked);
    if (chosen.includes(item.id)) {
      node.classList.add("on");
      if (chosen.length === 1 && !item.locked) {
        for (const [name, [x, y]] of Object.entries(GRIPS)) {
          const grip = make("span", { className: "grip" });
          Object.assign(grip.style, { left: `calc(${x * 100}% - 5.5px)`, top: `calc(${y * 100}% - 5.5px)`, cursor: `${name}-resize` });
          grip.dataset.grip = name;
          node.append(grip);
        }
      }
    }
    return node;
  }));
  place();
}

function lines(moving) {
  // What edges and middles of the others can line up with.
  const x = [0, state.size[0] / 2, state.size[0]], y = [0, state.size[1] / 2, state.size[1]];
  for (const other of state.body.elements) {
    if (moving.includes(other) || other.hidden) continue;
    x.push(other.x, other.x + other.w / 2, other.x + other.w);
    y.push(other.y, other.y + other.h / 2, other.y + other.h);
  }
  return { x, y };
}

function snap(points, targets) {
  let best = null;
  for (const point of points) {
    for (const target of targets) {
      const by = target - point;
      if (Math.abs(by) < 6 / (PX * scale) && (best === null || Math.abs(by) < Math.abs(best.by))) best = { by, at: target };
    }
  }
  if (!best && view.snap) {
    const by = Math.round(points[0] / view.size) * view.size - points[0];
    return { by, at: null };
  }
  return best;
}

function guides(x, y) {
  for (const old of overlay.querySelectorAll(".guide")) old.remove();
  if (x?.at != null) overlay.append(make("div", { className: "guide", style: `left:${(x.at / state.size[0]) * 100}%;top:0;bottom:0;width:1px` }));
  if (y?.at != null) overlay.append(make("div", { className: "guide", style: `top:${(y.at / state.size[1]) * 100}%;left:0;right:0;height:1px` }));
}

const toMm = (event) => {
  const box = canvas.getBoundingClientRect();
  return [(event.clientX - box.left) / (PX * scale), (event.clientY - box.top) / (PX * scale)];
};

overlay.addEventListener("pointerdown", (event) => {
  if (event.button) return;
  closePop();
  menu?.remove();
  const node = event.target.closest(".handle");
  if (!node) { marquee(event); return; }
  const id = Number(node.dataset.id), grip = event.target.dataset.grip ?? "";
  const adding = event.shiftKey || event.ctrlKey || event.metaKey;
  if (adding) { choose(id, true); return; }
  if (!chosen.includes(id)) choose(id);
  const items = chosenItems().filter((item) => !item.locked);
  if (!items.length) return;
  const from = new Map(items.map((item) => [item, { ...item }])), begin = [event.clientX, event.clientY];
  const lead = items.find((item) => item.id === id) ?? items[0];
  const targets = lines(items);
  overlay.querySelector(`.handle[data-id="${id}"]`)?.focus({ preventScroll: true });
  let moved = false;
  const move = (now) => {
    const by = [(now.clientX - begin[0]) / (PX * scale), (now.clientY - begin[1]) / (PX * scale)];
    if (!moved && Math.hypot(now.clientX - begin[0], now.clientY - begin[1]) < 3) return;
    moved = true;
    let x = null, y = null;
    if (!grip) {
      const start = from.get(lead);
      let dx = round(start.x + by[0]) - start.x, dy = round(start.y + by[1]) - start.y;
      if (!now.altKey) {
        const box = { x: start.x + dx, y: start.y + dy };
        if (items.length > 1) {
          box.x = Math.min(...items.map((item) => from.get(item).x)) + dx;
          box.y = Math.min(...items.map((item) => from.get(item).y)) + dy;
          box.w = Math.max(...items.map((item) => from.get(item).x + item.w)) - box.x + dx;
          box.h = Math.max(...items.map((item) => from.get(item).y + item.h)) - box.y + dy;
        } else Object.assign(box, { w: lead.w, h: lead.h });
        x = snap([box.x, box.x + box.w / 2, box.x + box.w], targets.x);
        y = snap([box.y, box.y + box.h / 2, box.y + box.h], targets.y);
        dx += x?.by ?? 0;
        dy += y?.by ?? 0;
      }
      for (const item of items) {
        item.x = Math.round((from.get(item).x + dx) * 100) / 100;
        item.y = Math.round((from.get(item).y + dy) * 100) / 100;
      }
    } else {
      const item = lead, start = from.get(item);
      const edge = (low, size, delta, atStart, list) => {
        // Moves one edge and leaves the opposite one where it is.
        let point = round((atStart ? low : low + size) + delta);
        const near = now.altKey ? null : snap([point], list);
        point += near?.by ?? 0;
        return [near, atStart ? [Math.min(point, low + size - 1), Math.max(1, low + size - point)] : [low, Math.max(1, point - low)]];
      };
      if (/[ew]/.test(grip)) [x, [item.x, item.w]] = edge(start.x, start.w, by[0], grip.includes("w"), targets.x);
      if (/[ns]/.test(grip)) [y, [item.y, item.h]] = edge(start.y, start.h, by[1], grip.includes("n"), targets.y);
      if (now.shiftKey && grip.length === 2) {
        // Keep the shape: the height follows the width.
        item.h = Math.max(0.2, round(start.h * (item.w / start.w)));
        if (grip.includes("n")) item.y = start.y + start.h - item.h;
      }
    }
    for (const item of items) {
      const handle = overlay.querySelector(`.handle[data-id="${item.id}"]`);
      if (handle) position(handle, item);
    }
    guides(x, y);
    showSize(lead, now);
  };
  const stop = () => {
    window.removeEventListener("pointermove", move);
    window.removeEventListener("pointerup", stop);
    window.removeEventListener("pointercancel", stop);
    guides();
    $("measure").hidden = true;
    if (moved) { changed(); panel(); }
  };
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", stop);
  window.addEventListener("pointercancel", stop);
});

function showSize(item, event) {
  const box = $("measure"), area = stage.getBoundingClientRect();
  box.textContent = `${item.x.toFixed(1)}, ${item.y.toFixed(1)} · ${item.w.toFixed(1)} × ${item.h.toFixed(1)} mm`;
  box.hidden = false;
  box.style.left = `${event.clientX - area.left + 14}px`;
  box.style.top = `${event.clientY - area.top + 14}px`;
}

// Dragging on an empty part of the page chooses everything inside the box.
function marquee(event) {
  const begin = toMm(event), adding = event.shiftKey || event.ctrlKey || event.metaKey, before = adding ? [...chosen] : [];
  const band = make("div", { className: "marquee" });
  let moved = false;
  const move = (now) => {
    const at = toMm(now);
    const box = { x: Math.min(begin[0], at[0]), y: Math.min(begin[1], at[1]), w: Math.abs(at[0] - begin[0]), h: Math.abs(at[1] - begin[1]) };
    if (!moved && box.w * PX * scale < 4 && box.h * PX * scale < 4) return;
    if (!moved) overlay.append(band);
    moved = true;
    Object.assign(band.style, { left: `${(box.x / state.size[0]) * 100}%`, top: `${(box.y / state.size[1]) * 100}%`, width: `${(box.w / state.size[0]) * 100}%`, height: `${(box.h / state.size[1]) * 100}%` });
    const inside = state.body.elements.filter((item) => item.x < box.x + box.w && item.x + item.w > box.x && item.y < box.y + box.h && item.y + item.h > box.y).map((item) => item.id);
    chosen = [...new Set([...before, ...inside])];
    for (const node of overlay.querySelectorAll(".handle")) node.classList.toggle("on", chosen.includes(Number(node.dataset.id)));
  };
  const stop = () => {
    window.removeEventListener("pointermove", move);
    window.removeEventListener("pointerup", stop);
    band.remove();
    if (!moved && !adding) chosen = [];
    refresh();
  };
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", stop);
}

overlay.addEventListener("click", (event) => {
  // From the keyboard: Enter on an element chooses it.
  const node = event.target.closest(".handle");
  if (node && event.detail === 0 && !chosen.includes(Number(node.dataset.id))) { choose(Number(node.dataset.id)); overlay.querySelector(".handle.on")?.focus(); }
});

overlay.addEventListener("dblclick", (event) => {
  const node = event.target.closest(".handle");
  const item = node && state.body.elements.find((entry) => String(entry.id) === node.dataset.id);
  if (!item) return;
  showTab("content");
  choose(item.id);
  $("right").querySelector(".editor-wrap")?.focusEditor?.();
});

// Dropping something from the list of what can be added
overlay.addEventListener("dragover", (event) => { if (event.dataTransfer.types.includes("text/x-element")) event.preventDefault(); });
overlay.addEventListener("drop", (event) => {
  const type = event.dataTransfer.getData("text/x-element");
  if (!type) return;
  event.preventDefault();
  add(newElement(type, toMm(event)));
});

// The right-click menu
let menu = null;
function contextMenu(event) {
  const node = event.target.closest(".handle");
  if (node && !chosen.includes(Number(node.dataset.id))) choose(Number(node.dataset.id));
  if (!node && !event.target.closest("#overlay")) return;
  event.preventDefault();
  menu?.remove();
  const one = chosen.length > 0;
  const action = (text, run, enabled = true, keys = "") => make("button", { type: "button", role: "menuitem", disabled: !enabled, onclick: () => { menu.remove(); run(); } }, make("span", {}, text), keys ? make("kbd", {}, keys) : null);
  const clip = Boolean(localStorage.getItem("designer-clipboard")), style = Boolean(localStorage.getItem("designer-style"));
  menu = make("div", { className: "menu", role: "menu" },
    action("Copy", copy, one, "Ctrl+C"), action("Paste", paste, clip && !state.use_code, "Ctrl+V"), action("Duplicate", duplicate, one, "Ctrl+D"),
    make("hr"),
    action("Copy style", copyStyle, chosen.length === 1), action("Paste style", pasteStyle, one && style),
    make("hr"),
    action("Bring to front", () => reorder(Infinity), one), action("Send to back", () => reorder(-Infinity), one),
    action(current()?.locked ? "Unlock" : "Lock", () => { for (const item of chosenItems()) item.locked = !current()?.locked; changed(); refresh(); }, one),
    action(current()?.hidden ? "Show in the report" : "Hide from the report", () => { const hide = !current()?.hidden; for (const item of chosenItems()) item.hidden = hide; changed(); refresh(); }, one),
    make("hr"),
    action("Choose everything", () => { chosen = state.body.elements.map((item) => item.id); refresh(); }, state.body.elements.length > 0, "Ctrl+A"),
    action("Delete", remove, one, "Delete"));
  document.body.append(menu);
  const room = menu.getBoundingClientRect();
  menu.style.left = `${Math.min(event.clientX, window.innerWidth - room.width - 8)}px`;
  menu.style.top = `${Math.min(event.clientY, window.innerHeight - room.height - 8)}px`;
  menu.querySelector("button:not(:disabled)")?.focus();
}
stage.addEventListener("contextmenu", contextMenu);
document.addEventListener("pointerdown", (event) => { if (menu && !menu.contains(event.target)) menu.remove(); });

window.addEventListener("keydown", (event) => {
  const typing = event.target.closest("input:not([type=checkbox]), textarea, select, [contenteditable=true]");
  const control = event.ctrlKey || event.metaKey;
  const key = event.key.toLowerCase();
  if (event.key === "Escape" && menu?.isConnected) { menu.remove(); return; }
  if (control && !typing && ["z", "y"].includes(key)) {
    event.preventDefault();
    travel(key === "y" || event.shiftKey ? 1 : -1);
    return;
  }
  if (typing || state.use_code || event.target.closest(".pop, .menu")) return;
  if (control && key === "a") { event.preventDefault(); chosen = state.body.elements.map((item) => item.id); refresh(); return; }
  if (control && key === "v") { event.preventDefault(); paste(); return; }
  if (!chosen.length) return;
  const step = event.shiftKey ? 5 : 0.5;
  const way = { ArrowLeft: ["x", -step], ArrowRight: ["x", step], ArrowUp: ["y", -step], ArrowDown: ["y", step] }[event.key];
  if (way && (event.target.closest(".handle") || event.target === document.body)) {
    event.preventDefault();
    for (const item of chosenItems()) if (!item.locked) item[way[0]] = Math.round((item[way[0]] + way[1]) * 100) / 100;
    changed("arrow");
    place();
    panel();
  } else if (event.key === "Delete" || event.key === "Backspace") {
    event.preventDefault();
    remove();
  } else if (event.key === "Escape") {
    chosen = [];
    refresh();
  } else if (control && key === "d") {
    event.preventDefault();
    duplicate();
  } else if (control && key === "c") {
    event.preventDefault();
    copy();
  } else if (control && key === "x") {
    event.preventDefault();
    copy();
    remove();
  }
});

// Undo

let past = [JSON.stringify(state)], at = 0, lastKey = "", lastTime = 0;

function remember(key) {
  const now = Date.now(), same = key && key === `${lastKey}` && now - lastTime < 1000 && at === past.length - 1 && at > 0;
  past.length = at + 1;
  if (same) past[at] = JSON.stringify(state);
  else { past.push(JSON.stringify(state)); at += 1; }
  if (past.length > 200) { past.shift(); at -= 1; }
  [lastKey, lastTime] = [key, now];
  travelButtons();
}

function travelButtons() {
  $("undo").disabled = at === 0;
  $("redo").disabled = at === past.length - 1;
}

function travel(step) {
  if (!past[at + step]) return;
  at += step;
  lastKey = "";
  Object.assign(state, JSON.parse(past[at]));
  P.state = state;
  chosen = chosen.filter((id) => state.body.elements.some((item) => item.id === id));
  travelButtons();
  refresh();
  codeView();
  schedule();
}

// Saving. Every change is saved, and the answer is how the design looks now.

let timer = 0, sending = false, waiting = false, blocked = false;

function saved(text, problem = false) {
  $("saved").textContent = text;
  $("saved").classList.toggle("problem", problem);
}

function changed(key = "") {
  remember(key && `${chosen.join(",")}/${key}`);
  schedule();
  if (!key) layers();
}

function schedule(delay = 300) {
  if (blocked) return;
  waiting = true;
  saved("Saving…");
  clearTimeout(timer);
  timer = setTimeout(send, delay);
}

async function send() {
  if (sending) return;
  [sending, waiting] = [true, false];
  let again = 300;
  try {
    const [width, height] = state.size;
    const answer = await fetch(root.dataset.save, {
      method: "POST", headers: { ...csrf, "Content-Type": "application/json" },
      body: JSON.stringify({ ...state, width, height, version, show }),
    });
    const type = answer.headers.get("Content-Type") ?? "";
    if (!type.includes("json")) throw new Error(String(answer.status));
    const result = await answer.json();
    if (!answer.ok) {
      blocked = true;
      saved(result.error, true);
    } else {
      version = result.version;
      made = result.code;
      draw(result);
      if (!waiting) saved("Saved");
    }
  } catch {
    saved("Not saved. Trying again…", true);
    [waiting, again] = [true, 3000];
  }
  sending = false;
  if (waiting) { clearTimeout(timer); timer = setTimeout(send, again); }
}

function draw(result) {
  const page = frame.contentDocument;
  if (!result.error) {
    for (const old of page.querySelectorAll("style[data-design]")) old.remove();
    for (const css of result.css) {
      const sheet = page.createElement("style");
      sheet.dataset.design = "";
      sheet.textContent = css;
      page.head.append(sheet);
    }
    page.body.innerHTML = result.html;
    place();
  }
  if (JSON.stringify(choices) !== JSON.stringify(result.choices)) {
    choices = result.choices;
    P.choices = choices;
    if (!chosen.length && !$("right").contains(document.activeElement)) panel();
  }
  check(result);
  if (!state.use_code) codeView();
  // Text can change size when its font arrives.
  if (page.fonts.status !== "loaded") page.fonts.ready.then(() => check(result));
}

function check(result) {
  const page = frame.contentDocument, notes = [...result.warnings];
  for (const item of page.querySelectorAll(".page > .item")) {
    const big = [item, ...item.querySelectorAll(".item")].some(
      (node) => node.scrollHeight > node.clientHeight + 3 || node.scrollWidth > node.clientWidth + 3);
    const found = big && state.body.elements.find((entry) => item.classList.contains(`${isSnippet ? "" : `${kind}-`}${entry.type}-${entry.id}`));
    if (found && !state.use_code && found.style.overflow !== "visible") notes.push(`“${label(found)}” doesn't fit its box, so part of it is cut off.`);
  }
  $("notes").replaceChildren(
    ...(result.error ? [make("div", { className: "message danger" }, result.error)] : []),
    ...(notes.length ? [make("div", { className: "message warning" }, ...(notes.length === 1 ? notes : [make("ul", {}, ...notes.slice(0, 8).map((text) => make("li", {}, text)))]))] : []));
}

// The code

let codeShown = state.use_code;

function codeView() {
  $("code").hidden = !codeShown;
  $("view-code").setAttribute("aria-pressed", codeShown);
  $("view-design").setAttribute("aria-pressed", !codeShown);
  for (const part of ["html", "css"]) {
    const box = $(`code-${part}`), text = state.use_code ? state[part] : made[part];
    box.readOnly = !state.use_code;
    if (box.value !== text) box.value = text;
  }
  const message = state.use_code
    ? ["This uses your own code, so the design tools are off. ", button("Go back to the design", () => {
      if (!window.confirm("Go back to the design as it was before you edited the code? Your code will no longer be used.")) return;
      state.use_code = false;
      changed();
      refresh();
      codeView();
    })]
    : ["This is the code the design makes. Everything can be done with the design tools; this is only for anything they can't do. To change one part, add a Code element or use an element's own CSS (Style tab). ", button("Edit all of it by hand", () => {
      if (!window.confirm("Edit the code by hand? The design tools stop working for this page until you go back to the design.")) return;
      Object.assign(state, { use_code: true, html: made.html, css: made.css });
      chosen = [];
      changed();
      refresh();
      codeView();
      $("code-html").focus();
    })];
  $("code-help").replaceChildren(make("div", { className: "message" }, ...message));
}

for (const part of ["html", "css"]) {
  $(`code-${part}`).addEventListener("input", (event) => {
    if (!state.use_code) return;
    state[part] = event.target.value;
    changed(`code-${part}`);
  });
}
for (const [id, value] of [["view-code", true], ["view-design", false]]) {
  $(id).addEventListener("click", () => { codeShown = value; codeView(); place(); });
}

// Starting up

function refresh() {
  for (const node of $("palette").querySelectorAll("button")) node.disabled = state.use_code;
  layers();
  handles();
  panel();
}

Object.assign(hooks, {
  changed: (key) => changed(key),
  redraw: () => place(),
  panel: () => panel(),
  colours: start.colours || [],
});
Object.assign(P, {
  kind, isSnippet, state, datasets, snippets, images, pictures, icons: start.icons || [], fonts: start.fonts || [], root, csrf,
  designUrl: root.dataset.design, choices,
  act: {
    label, typeName, layers, handles, align, distribute, same, reorder, duplicate, remove, view, saveView,
    renamed() {
      const here = document.querySelector("#jump option:checked");
      if (here) here.textContent = here.textContent.replace(/^(\d+\. ).*/s, (_, number) => number + state.name);
      else if (document.querySelector(".bar h1")) document.querySelector(".bar h1").textContent = state.name;
    },
    showPage(value) { show = value; P.show = value; schedule(0); },
  },
});
Object.assign(tokenContext, {
  columnsOf, values, isSnippet, hasRepeat: () => Boolean(state.body.repeat), valuesUrl: root.dataset.values,
});

for (const [group, items] of PALETTE) {
  const buttons = items.filter(([type]) => !(isSnippet && ["contents", "pages"].includes(type))).map(([type, text]) => {
    const node = button(text, () => add(newElement(type)), "", { draggable: true, title: `Add ${text.toLowerCase()}: click, or drag it onto the page` });
    node.addEventListener("dragstart", (event) => { event.dataTransfer.setData("text/x-element", type); event.dataTransfer.effectAllowed = "copy"; });
    return node;
  });
  $("palette").append(make("div", { className: "palette-group" }, make("span", {}, group), make("div", {}, ...buttons)));
}
{
  const list = snippets.map((entry) => {
    const node = button(entry.name, () => add(newElement(`snippet:${entry.id}`)), "", { draggable: true, title: `Add the snippet ${entry.name}: click, or drag it onto the page` });
    node.addEventListener("dragstart", (event) => { event.dataTransfer.setData("text/x-element", `snippet:${entry.id}`); event.dataTransfer.effectAllowed = "copy"; });
    return node;
  });
  $("palette").append(make("div", { className: "palette-group snippets" }, make("span", {}, "Snippets"),
    list.length ? make("div", {}, ...list) : make("p", { className: "hint" }, "None yet. Make them on the Reports page.")));
}
$("undo").addEventListener("click", () => travel(-1));
$("redo").addEventListener("click", () => travel(1));
$("zoom").addEventListener("change", place);
$("jump")?.addEventListener("change", (event) => { location.href = event.target.value; });
$("help-keys")?.addEventListener("click", (event) => popover(event.currentTarget, make("dl", { className: "keys" },
  ...[["Click", "Choose"], ["Shift+click", "Choose several"], ["Drag on the page", "Choose everything in a box"], ["Double-click", "Change the text"],
    ["Right-click", "More actions"], ["Arrows", "Move by 0.5 mm (Shift: 5 mm)"], ["Alt while dragging", "No snapping"], ["Shift while resizing a corner", "Keep the shape"],
    ["Ctrl+C, Ctrl+V", "Copy and paste, also to other pages"], ["Ctrl+D", "Duplicate"], ["Ctrl+Z, Ctrl+Y", "Undo, redo"], ["Delete", "Delete"]]
    .flatMap(([keys, what]) => [make("dt", {}, keys), make("dd", {}, what)]))));
// Let the last change save first, so it's in the PDF.
$("export")?.addEventListener("submit", (event) => {
  if (!waiting && !sending) return;
  event.preventDefault();
  if (!blocked) setTimeout(() => event.target.requestSubmit(), 200);
});
window.addEventListener("beforeunload", (event) => { if (waiting || sending || blocked) event.preventDefault(); });
new ResizeObserver(place).observe(stage);
travelButtons();
frame.addEventListener("load", () => { refresh(); codeView(); send(); }, { once: true });
frame.srcdoc = JSON.parse($("design-shell").textContent);
