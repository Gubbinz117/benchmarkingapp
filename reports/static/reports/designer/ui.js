// Controls for the designer's panels. Each one edits object[key] and calls hooks.changed(),
// which the designer sets: it remembers the change for undo and saves it.

export const $ = (id) => document.getElementById(id);
export const hooks = { changed() {}, redraw() {}, panel() {}, colours: [] };

export function make(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (value === undefined || value === null) continue;
    if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else if (name === "dataset") Object.assign(node.dataset, value);
    else if (name in node && name !== "list" && name !== "form") node[name] = value;
    else node.setAttribute(name, value);
  }
  node.append(...children.flat().filter((child) => child !== null && child !== undefined && child !== false));
  return node;
}

let count = 0;
export const uid = (prefix = "f") => `${prefix}${++count}`;

export function field(label, control, { all = true, around = control, hint = "" } = {}) {
  if (!control.id && ["INPUT", "SELECT", "TEXTAREA"].includes(control.tagName)) control.id = uid();
  const head = control.id ? make("label", { htmlFor: control.id }, label) : make("span", { className: "label" }, label);
  return make("div", { className: `field${all ? " all" : ""}` }, head, around, hint ? make("small", {}, hint) : null);
}

export const heading = (text) => make("h3", {}, text);
export const grid = (...children) => make("div", { className: "grid" }, ...children);
export const hint = (text) => make("small", { className: "all hint" }, text);
export const button = (text, onclick, className = "", more = {}) =>
  make("button", { type: "button", onclick, className, ...more }, text);

export function input(object, key, { type = "text", redraw = false, ...more } = {}) {
  return make("input", {
    type, value: object[key] ?? "", ...more,
    oninput: (event) => {
      if (type === "number" && (event.target.value === "" || Number.isNaN(event.target.valueAsNumber))) return;
      object[key] = type === "number" ? Number(event.target.value) : event.target.value;
      hooks.changed(key);
      if (redraw) hooks.redraw();
    },
  });
}

// A number with its unit beside it, such as mm or pt.
export function amount(object, key, unit, { min, max, step = 0.5, redraw = false } = {}) {
  const box = input(object, key, { type: "number", min, max, step, redraw });
  box.className = "amount";
  return { box, around: make("div", { className: "unit" }, box, make("span", {}, unit)) };
}

export function amountField(label, object, key, unit, options = {}) {
  const { box, around } = amount(object, key, unit, options);
  return field(label, box, { all: false, around });
}

export function select(object, key, options, { after = null, number = false, label = "", quiet = false } = {}) {
  const box = make("select", {
    "aria-label": label || undefined,
    onchange: (event) => {
      object[key] = number ? Number(event.target.value) : event.target.value;
      after?.(object[key]);
      if (!quiet) hooks.changed();
    },
  });
  const now = String(object[key] ?? "");
  const add = (parent, option) => {
    const [value, text] = Array.isArray(option) ? option : [option, option];
    parent.append(make("option", { value, selected: String(value) === now }, text));
  };
  let known = false;
  for (const option of options) {
    if (option && option.group) {
      const group = make("optgroup", { label: option.group });
      for (const inner of option.options) { add(group, inner); known ||= String(Array.isArray(inner) ? inner[0] : inner) === now; }
      if (option.options.length) box.append(group);
    } else {
      add(box, option);
      known ||= String(Array.isArray(option) ? option[0] : option) === now;
    }
  }
  if (now && !known) box.append(make("option", { value: now, selected: true }, `${now} (missing)`));
  return box;
}

export function tick(object, key, text, after) {
  const box = make("input", {
    type: "checkbox", checked: Boolean(object[key]),
    onchange: (event) => { object[key] = event.target.checked; after?.(); hooks.changed(); },
  });
  return make("label", { className: "tick all" }, box, make("span", {}, text));
}

// Buttons side by side, one of them pressed: for alignment and the like.
export function choices(object, key, options, { label = "", after = null } = {}) {
  const group = make("div", { className: "choices", role: "group", "aria-label": label || undefined });
  for (const [value, text, title] of options) {
    const node = button(text, () => {
      object[key] = value;
      for (const other of group.children) other.setAttribute("aria-pressed", String(other === node));
      after?.(value);
      hooks.changed();
    }, "", { "aria-pressed": String(object[key] === value), title: title || undefined, "aria-label": title || undefined });
    group.append(node);
  }
  return group;
}

// A button that is on or off, such as Bold.
export function toggle(object, key, text, title, { on = true, off = false, after = null } = {}) {
  const node = button(text, () => {
    object[key] = object[key] === on ? off : on;
    node.setAttribute("aria-pressed", String(object[key] === on));
    after?.();
    hooks.changed();
  }, "toggle", { "aria-pressed": String(object[key] === on), title, "aria-label": title });
  return node;
}

// Sections that can be folded away. They stay as they were when the panel is drawn again.
const folded = new Map();
export function section(title, children, { open = true, id = title } = {}) {
  const node = make("details", { className: "section", open: folded.has(id) ? folded.get(id) : open },
    make("summary", {}, title), make("div", { className: "body" }, ...children));
  node.addEventListener("toggle", () => folded.set(id, node.open));
  return node;
}

// A small window under a control. Only one at a time; Escape or a click elsewhere closes it.
let openPop = null;
export function closePop() {
  openPop?.remove();
  openPop = null;
}
export function popover(anchor, ...children) {
  closePop();
  const pop = make("div", { className: "pop", role: "dialog" }, ...children);
  document.body.append(pop);
  const box = anchor.getBoundingClientRect(), room = pop.getBoundingClientRect();
  const left = Math.max(8, Math.min(box.left, window.innerWidth - room.width - 8));
  const below = box.bottom + 4 + room.height < window.innerHeight;
  pop.style.left = `${left}px`;
  pop.style.top = `${below ? box.bottom + 4 : Math.max(8, box.top - room.height - 4)}px`;
  openPop = pop;
  setTimeout(() => pop.querySelector("input, select, button")?.focus(), 0);
  return pop;
}
document.addEventListener("pointerdown", (event) => {
  if (openPop && !openPop.contains(event.target) && !event.target.closest("[data-keeps-pop]")) closePop();
});
document.addEventListener("keydown", (event) => { if (event.key === "Escape" && openPop) { closePop(); event.stopPropagation(); } }, true);

// Colours: the report's own first, then a standard set, then any colour.
export const STANDARD = ["#5d2381", "#23815d", "#2b4563", "#c25700", "#0f6cbd", "#a4262c", "#7a7a7a", "#8a6d00",
  "#242424", "#616161", "#d3d3d3", "#eeeeee", "#ffffff", "#1d6b3a", "#b10e1c", "#f2c811"];

export function colourChooser(now, choose, { none = true } = {}) {
  const grid = (title, list) => list.length ? [make("span", { className: "label" }, title), make("div", { className: "swatch-grid" },
    ...list.map((colour) => button("", () => { choose(colour); closePop(); }, "swatch", {
      style: `background:${colour}`, title: colour, "aria-label": colour, "aria-pressed": String(colour === now),
    })))] : [];
  const custom = make("input", { type: "color", value: (now || "#5d2381").slice(0, 7), oninput: (event) => choose(event.target.value) });
  return [
    ...grid("Report colours", hooks.colours),
    ...grid("Standard", STANDARD.filter((colour) => !hooks.colours.includes(colour))),
    make("div", { className: "line" }, field("Any colour", custom, { all: false }), none ? button("None", () => { choose(""); closePop(); }, "subtle") : null),
  ];
}

export function colour(object, key, label, { none = true, fallback = "" } = {}) {
  const show = () => {
    const value = object[key] || fallback;
    chip.style.setProperty("--chip", value || "transparent");
    chip.classList.toggle("empty", !value);
    words.textContent = object[key] ? object[key] : none ? "None" : fallback;
  };
  const chip = make("span", { className: "chip" }), words = make("span", {});
  const opener = button("", () => {
    popover(opener, ...colourChooser(object[key], (value) => { object[key] = value; show(); hooks.changed(key); }, { none }));
  }, "colour-button", { "data-keeps-pop": "" });
  opener.append(chip, words);
  opener.id = uid();
  show();
  return field(label, opener, { all: false });
}

export function list(items, render, { add = null, addText = "Add", empty = "" } = {}) {
  const parts = items.map((item, index) => render(item, index));
  if (!parts.length && empty) parts.push(hint(empty));
  if (add) parts.push(make("div", { className: "actions all" }, button(addText, add)));
  return parts;
}

export function move(array, from, to) {
  if (to < 0 || to >= array.length) return;
  array.splice(to, 0, ...array.splice(from, 1));
}

// Small line icons, drawn here so they look the same on every computer.
const ICONS = {
  eye: '<path d="M1.5 8s2.5-4.5 6.5-4.5S14.5 8 14.5 8 12 12.5 8 12.5 1.5 8 1.5 8z"/><circle cx="8" cy="8" r="2"/>',
  hidden: '<path d="M1.5 8s2.5-4.5 6.5-4.5S14.5 8 14.5 8 12 12.5 8 12.5 1.5 8 1.5 8z"/><path d="M2.5 13.5l11-11"/>',
  lock: '<rect x="3" y="7" width="10" height="7" rx="1"/><path d="M5 7V5a3 3 0 0 1 6 0v2"/>',
  unlock: '<rect x="3" y="7" width="10" height="7" rx="1"/><path d="M5 7V5a3 3 0 0 1 5.8-1"/>',
  link: '<path d="M6.5 9.5a3 3 0 0 0 4.2 0l2.1-2.1a3 3 0 0 0-4.2-4.2l-.9.9"/><path d="M9.5 6.5a3 3 0 0 0-4.2 0L3.2 8.6a3 3 0 0 0 4.2 4.2l.9-.9"/>',
  "text-left": '<path d="M2 3.5h12M2 6.5h8M2 9.5h12M2 12.5h8"/>',
  "text-center": '<path d="M2 3.5h12M4 6.5h8M2 9.5h12M4 12.5h8"/>',
  "text-right": '<path d="M2 3.5h12M6 6.5h8M2 9.5h12M6 12.5h8"/>',
  "text-justify": '<path d="M2 3.5h12M2 6.5h12M2 9.5h12M2 12.5h12"/>',
  top: '<path d="M2 2h12"/><rect x="4" y="4" width="3" height="9"/><rect x="9" y="4" width="3" height="5"/>',
  middle: '<path d="M2 8h12"/><rect x="4" y="3" width="3" height="10"/><rect x="9" y="5" width="3" height="6"/>',
  bottom: '<path d="M2 14h12"/><rect x="4" y="3" width="3" height="9"/><rect x="9" y="7" width="3" height="5"/>',
  left: '<path d="M2 2v12"/><rect x="4" y="4" width="9" height="3"/><rect x="4" y="9" width="5" height="3"/>',
  center: '<path d="M8 2v12"/><rect x="3" y="4" width="10" height="3"/><rect x="5" y="9" width="6" height="3"/>',
  right: '<path d="M14 2v12"/><rect x="3" y="4" width="9" height="3"/><rect x="7" y="9" width="5" height="3"/>',
};
export function icon(name) {
  const node = make("span", { className: "svg-icon", "aria-hidden": "true" });
  node.innerHTML = `<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round">${ICONS[name]}</svg>`;
  return node;
}
