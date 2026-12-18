// The visual designer. A design is plain data (see reports/designs.py). The server turns it
// into Jinja2 and CSS, fills it in, and sends back the real result to show on the canvas.

const $ = (id) => document.getElementById(id);
const start = JSON.parse($("design-data").textContent);
const root = $("designer");
const { kind, datasets, snippets, images, pictures, values } = start;
const state = {
  name: start.name, size: start.size, body: start.body,
  use_code: start.use_code, html: start.html, css: start.css,
};
let version = start.version, selected = null, made = { html: "", css: "" }, choices = [], show = "";
const isSnippet = kind === "snippet";
const COLOURS = ["#5d2381", "#23815d", "#2b4563", "#c25700", "#0f6cbd", "#a4262c", "#7a7a7a", "#8a6d00"];
const LABELS = {
  text: "Text", shape: "Shape", image: "Image", chart: "Chart", table: "Table", trend: "Trend arrow", badge: "Rank badge",
  snippet: "Snippet", contents: "Contents list", html: "Code",
};

// Small helpers for building the panels

function make(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else if (name in node && name !== "list") node[name] = value;
    else node.setAttribute(name, value);
  }
  node.append(...children.filter((child) => child !== null));
  return node;
}

let fieldCount = 0;
function field(label, control, all = true, around = control) {
  control.id ||= `f${++fieldCount}`;
  return make("div", { className: `field${all ? " all" : ""}` }, make("label", { htmlFor: control.id }, label), around);
}

function input(object, key, { type = "text", redraw = false, ...more } = {}) {
  return make("input", {
    type, value: object[key] ?? "", ...more,
    oninput: (event) => {
      if (type === "number" && event.target.value === "") return;
      object[key] = type === "number" ? Number(event.target.value) : event.target.value;
      changed(`${key}`);
      if (redraw) place();
    },
  });
}

function select(object, key, options, { after = null, number = false } = {}) {
  const box = make("select", {
    onchange: (event) => {
      object[key] = number ? Number(event.target.value) : event.target.value;
      after?.();
      changed();
    },
  });
  const now = String(object[key] ?? "");
  for (const option of options) {
    const [value, text] = Array.isArray(option) ? option : [option, option];
    box.append(make("option", { value, selected: String(value) === now }, text));
  }
  if (now && !options.some((option) => String(Array.isArray(option) ? option[0] : option) === now)) {
    box.append(make("option", { value: now, selected: true }, `${now} (missing)`));
  }
  return box;
}

function tick(object, key, text, after) {
  const box = make("input", {
    type: "checkbox", checked: Boolean(object[key]),
    onchange: (event) => { object[key] = event.target.checked; after?.(); changed(); },
  });
  return make("label", { className: "tick all" }, box, text);
}

function colour(object, key, label) {
  const clear = make("button", {
    type: "button", className: "subtle", onclick: () => { object[key] = ""; changed(); panel(); },
  }, "None");
  const box = input(object, key, { type: "color" });
  box.value = (object[key] || "#ffffff").slice(0, 7);
  box.style.opacity = object[key] ? 1 : 0.3;
  return field(label, box, false, make("div", { className: "colour" }, box, object[key] ? clear : null));
}

const heading = (text) => make("h2", {}, text);
const grid = (...children) => make("div", { className: "grid" }, ...children);
const button = (text, onclick, className = "") => make("button", { type: "button", onclick, className }, text);

// Columns and data

const columnsOf = (source) => datasets.find((item) => item.name === source)?.columns ?? [];
const sourceFor = (item) => item.data?.source || state.body.sample?.source || "";
const column = (name) => (/^[A-Za-z]\w*$/.test(name) ? `row.${name}` : `row[${JSON.stringify(name)}]`);

function columnOptions(source, { none = null, numbers = false } = {}) {
  const found = columnsOf(source).filter((item) => !numbers || item.number).map((item) => item.name);
  return none === null ? found : [["", none], ...found];
}

function dataEditor(holder, key, { optional = "", after = null } = {}) {
  const data = holder[key];
  const redo = () => { changed(); panel(); };
  const picker = make("select", {
    onchange: (event) => {
      const source = event.target.value;
      holder[key] = source ? { filters: [], sort: "", descending: false, limit: 0, ...holder[key], source } : null;
      after?.();
      redo();
    },
  });
  if (optional || !data) picker.append(make("option", { value: "" }, optional || "Choose a dataset"));
  const known = datasets.map((item) => item.name);
  if (data && !known.includes(data.source)) known.push(data.source);
  for (const name of known) {
    picker.append(make("option", { value: name, selected: data?.source === name }, columnsOf(name).length ? name : `${name} (missing)`));
  }
  const parts = [field("Dataset", picker)];
  if (!datasets.length) parts.push(make("small", { className: "all" }, "Make a dataset under My datasets first."));
  if (!data) return grid(...parts);
  for (const [index, filter] of data.filters.entries()) {
    const list = make("datalist", { id: `values${++fieldCount}` });
    const value = input(filter, "value", { placeholder: "Value", list: list.id });
    value.setAttribute("aria-label", "Filter value");
    const fill = async () => {
      const query = new URLSearchParams({ source: data.source, column: filter.column });
      const answer = await fetch(`${root.dataset.values}?${query}`);
      if (answer.ok) list.replaceChildren(...(await answer.json()).values.map((item) => make("option", { value: item })));
    };
    value.addEventListener("focus", fill, { once: true });
    const is = { is: filter.is === false ? "no" : "yes" };
    const test = select(is, "is", [["yes", "is"], ["no", "is not"]], { after: () => { filter.is = is.is === "yes"; } });
    const name = select(filter, "column", columnOptions(data.source), { after: panel });
    name.setAttribute("aria-label", "Filter column");
    test.setAttribute("aria-label", "Filter test");
    parts.push(make("div", { className: "part all" },
      make("div", { className: "line" }, make("span", {}, "Only rows where"), button("Remove", () => { data.filters.splice(index, 1); redo(); }, "subtle")),
      name, test, value, list));
  }
  const first = columnsOf(data.source)[0]?.name ?? "";
  parts.push(make("div", { className: "all" }, button("Add filter", () => { data.filters.push({ column: first, is: true, value: "" }); redo(); })));
  if (data.filters.length) {
    const hint = `Separate several values with ;${state.body.repeat ? " and use {{ each }} for this page's value" : ""}.`;
    parts.push(make("small", { className: "all" }, hint));
  }
  parts.push(field("Sort by", select(data, "sort", columnOptions(data.source, { none: "As it comes" }), { after: panel }), false));
  parts.push(field("Most rows (0 for all)", input(data, "limit", { type: "number", min: 0, step: 1 }), false));
  if (data.sort) parts.push(tick(data, "descending", "Largest first"));
  return grid(...parts);
}

// Adding elements

function newData() {
  if (isSnippet) return null;
  const used = [...state.body.elements].reverse().find((item) => item.data)?.data.source;
  const source = used || state.body.repeat?.data.source || datasets[0]?.name;
  if (!source) return null;
  const by = state.body.repeat?.column;
  const filters = by && columnsOf(source).some((item) => item.name === by) ? [{ column: by, is: true, value: "{{ each }}" }] : [];
  return { source, filters, sort: "", descending: false, limit: 0 };
}

function newElement(type) {
  const [width, height] = state.size;
  const style = {
    size: isSnippet ? 9 : 12, weight: 400, padding: 0, border_width: 0, radius: 0, color: "",
    background: "", border: "", align: "left", valign: "top", shadow: false,
  };
  const item = { type, data: null, css: "", style };
  const shape = {
    text: [0.4, 0.1], shape: [0.3, 0.2], image: [0.2, 0.2], chart: [0.6, 0.5], table: [0.6, 0.5],
    trend: [0.1, 0.1], badge: [0.1, 0.15], snippet: [0.6, 0.4], contents: [0.5, 0.7], html: [0.4, 0.3],
  }[type];
  [item.w, item.h] = [Math.max(5, Math.round(width * shape[0])), Math.max(5, Math.round(height * shape[1]))];
  item.x = Math.round((width - item.w) / 2);
  item.y = Math.round((height - item.h) / 2);
  if (["chart", "table", "trend", "badge", "snippet"].includes(type)) item.data = newData();
  const columns = columnsOf(sourceFor(item));
  const numbers = columns.filter((entry) => entry.number).map((entry) => entry.name);
  const words = columns.filter((entry) => !entry.number).map((entry) => entry.name);
  const likely = (list, ...names) => names.find((name) => list.includes(name)) ?? list[0] ?? "";
  if (type === "shape") {
    item.type = "text";
    item.text = "";
    style.background = COLOURS[0];
  } else if (type === "text") item.text = "Write here";
  else if (type === "html") item.text = "<p>Your own HTML and {{ vars.name }}</p>";
  else if (type === "image") Object.assign(item, { image: images[0]?.id ?? 0, fill: false, picture: images.length ? "" : "scotland", highlight: values.includes("council") ? "{{ vars.council }}" : "", highlight_color: COLOURS[0] });
  else if (type === "badge") Object.assign(item, { value: likely(numbers, "family_rank") });
  else if (type === "contents") Object.assign(item, { columns: 1, stacked: false, header: "#2b4563" });
  else if (type === "trend") Object.assign(item, { change: likely(numbers, "value_change"), better: likely(numbers, "value_better"), caption: true });
  else if (type === "snippet") Object.assign(item, { snippet: snippets[0]?.id ?? 0, by: "", columns: 0, rows: 0, gap: 5 });
  else if (type === "chart") {
    const value = likely(numbers, "value");
    Object.assign(item, {
      kind: "line", across: likely(words, "year"), legend: true, low: "", high: "", format: "#,##0.##", dashed: "",
      ends: false, mark: "", mark_color: COLOURS[0], line: "", rank: "", signs: false,
      series: value ? [{ column: value, label: value, color: COLOURS[0] }] : [],
    });
  } else if (type === "table") {
    Object.assign(item, { heading: "", group: "", split: false, across: 1, gap: 8, below: false, mark: "", mark_color: COLOURS[0], stripes: true, header: "#2b4563", columns: columns.slice(0, 4).map(newColumn) });
  }
  return item;
}

function newColumn(entry) {
  const text = entry.number ? `{{ ${column(entry.name)}|number("#,##0.##") }}` : `{{ ${column(entry.name)} }}`;
  return { text, label: entry.name, align: entry.number ? "right" : "left", width: 0, change: "", better: "", spark: "" };
}

function add(item) {
  item.id = Math.max(0, ...state.body.elements.map((entry) => entry.id)) + 1;
  state.body.elements.push(item);
  selected = item.id;
  changed();
  refresh();
}

const current = () => state.body.elements.find((item) => item.id === selected);

function remove() {
  state.body.elements = state.body.elements.filter((item) => item.id !== selected);
  selected = null;
  changed();
  refresh();
}

function duplicate() {
  const copy = structuredClone(current());
  copy.x += 5;
  copy.y += 5;
  add(copy);
}

function reorder(step) {
  const list = state.body.elements, from = list.findIndex((item) => item.id === selected);
  const to = Math.min(Math.max(from + step, 0), list.length - 1);
  list.splice(to, 0, ...list.splice(from, 1));
  changed();
  refresh();
}

// The panel on the right

function insertPicker(box, source) {
  const fields = columnsOf(source).map((item) => [
    item.number ? `{{ ${column(item.name)}|number("#,##0.##") }}` : `{{ ${column(item.name)} }}`, item.name]);
  const others = [
    ...values.map((name) => [`{{ vars.${name} }}`, `Report value: ${name}`]),
    ...(isSnippet ? [] : [["{{ each }}", "What this page is for"]]),
    ["{{ page_title }}", "Page title"], ["{{ page_number }}", "Page number"], ["{{ page_count }}", "Number of pages"],
    ["{{ report.name }}", "Report name"],
  ];
  const picker = make("select", {
    onchange: (event) => {
      box.setRangeText(event.target.value, box.selectionStart, box.selectionEnd, "end");
      box.dispatchEvent(new Event("input"));
      event.target.value = "";
      box.focus();
    },
  }, make("option", { value: "" }, "Choose…"));
  for (const [value, text] of [...fields, ...others]) picker.append(make("option", { value }, text));
  return field("Insert from the data", picker);
}

function textBox(item, label = "Text", className = "") {
  return make("textarea", { value: item.text, className, spellcheck: !className, oninput: (event) => { item.text = event.target.value; changed("text"); layers(); } });
}

function settingBox(item, key, source, label) {
  // A fixed setting, or one that comes from a column (@column).
  const list = make("datalist", { id: `values${++fieldCount}` }, ...columnsOf(source).map((entry) => make("option", { value: `@${entry.name}` })));
  const box = input(item, key, { list: list.id });
  return field(label, box, false, make("div", {}, box, list));
}

const PANELS = {
  text(item) {
    const box = textBox(item);
    return [heading("Text"), grid(field("Text", box), insertPicker(box, sourceFor(item)))];
  },
  html(item) {
    const box = textBox(item, "Code", "code");
    return [heading("HTML and Jinja2"), grid(field("Code", box), insertPicker(box, sourceFor(item)))];
  },
  image(item) {
    const upload = make("input", {
      type: "file", accept: "image/*",
      onchange: async () => {
        const form = new FormData();
        form.append("file", upload.files[0]);
        form.append("json", "1");
        const answer = await fetch(root.dataset.images, { method: "POST", body: form, headers: csrf });
        const result = await answer.json().catch(() => ({ error: "That didn't work. Try again." }));
        if (result.error) { window.alert(result.error); return; }
        images.push(result);
        Object.assign(item, { image: result.id, picture: "" });
        changed();
        panel();
      },
    });
    // One list for both: your own images by number, and the app's pictures by name.
    const choice = { which: item.picture || item.image };
    const parts = [
      field("Image", select(choice, "which", [[0, "None"], ...Object.entries(pictures), ...images.map((entry) => [entry.id, entry.name])], {
        after: () => {
          item.picture = choice.which in pictures ? choice.which : "";
          item.image = Number(choice.which) || 0;
          panel();
        },
      })),
      field("Add from this device", upload)];
    if (!item.picture) parts.push(tick(item, "fill", "Fill the box, cropping if needed"));
    else parts.push(colour(item.style, "color", "Colour"));
    if (item.picture === "councils") parts.push(colour(item, "highlight_color", "Picked out in"), field("Council to pick out", input(item, "highlight")));
    return [heading("Image"), grid(...parts)];
  },
  trend(item) {
    const source = sourceFor(item), numbers = { numbers: true, none: "None" };
    return [heading("Trend arrow"), grid(
      field("Points up or down by", select(item, "change", columnOptions(source, numbers))),
      field("Green or red by", select(item, "better", columnOptions(source, numbers))),
      tick(item, "caption", "Describe it in words"))];
  },
  badge(item) {
    return [heading("Rank badge"), grid(
      field("Rank", select(item, "value", columnOptions(sourceFor(item), { numbers: true, none: "None" }))),
      colour(item.style, "color", "Colour"))];
  },
  contents(item) {
    return [heading("Contents list"), grid(
      field("Columns", select(item, "columns", [1, 2, 3, 4, 5, 6], { number: true }), false),
      colour(item, "header", "Colour"), tick(item, "stacked", "Page numbers above the names"),
      make("small", { className: "all" }, "Lists the pages after this one. Each page's own settings have the heading it goes under."))];
  },
  snippet(item) {
    const source = sourceFor(item), parts = [
      field("Snippet", select(item, "snippet", [[0, "Choose a snippet"], ...snippets.map((entry) => [entry.id, entry.name])], { number: true })),
      field("Repeat for each", select(item, "by", columnOptions(source, { none: "Don't repeat" }), { after: panel })),
    ];
    if (item.by) {
      parts.push(field("Across", select(item, "columns", [[0, "Automatic"], [-1, "One row"], ...[1, 2, 3, 4, 5, 6].map((n) => [n, String(n)])], { number: true }), false));
      parts.push(field("Leave room for rows", input(item, "rows", { type: "number", min: 0, max: 20, step: 1 }), false));
      parts.push(field("Gap (mm)", input(item, "gap", { type: "number", min: 0, step: 0.5 }), false));
    }
    if (!snippets.length) parts.push(make("small", { className: "all" }, "Make a snippet on the Reports page first."));
    return [heading("Snippet"), grid(...parts)];
  },
  chart(item) {
    const source = sourceFor(item), kind = item.kind, share = kind === "share", one = ["small", "rank", "across"].includes(kind);
    const lines = item.series.slice(0, one ? 1 : undefined).map((line, index) => make("div", { className: "part" },
      make("div", { className: "line" }, make("span", {}, share ? `Part ${index + 1}` : one ? "Shown" : `Series ${index + 1}`), button("Remove", () => { item.series.splice(index, 1); changed(); panel(); }, "subtle")),
      field(share ? "Count rows where" : "Column", select(line, "column", columnOptions(source, { numbers: !share }))),
      one ? null : field(share ? "says" : "Name", input(line, "label")),
      kind === "across" && item.signs ? null : field("Colour", input(line, "color", { type: "color" }))));
    const more = button(share ? "Add part" : "Add series", () => {
      const name = columnOptions(source, { numbers: !share })[0];
      if (!name) return;
      item.series.push({ column: name, label: share ? "" : name, color: COLOURS[item.series.length % COLOURS.length] });
      changed();
      panel();
    });
    const numbers = { numbers: true, none: "None" };
    const kinds = [["line", "Lines"], ["area", "Lines, first one filled"], ["bar", "Bars"], ["columns", "Columns for the first series, marks for the others"], ["across", "Bars across, one for each row"],
      ["rank", "Ranks, with 1 at the top"], ["small", "Small line, no axis"], ["share", "One bar, split by count"]];
    const basics = [field("Kind", select(item, "kind", kinds, { after: panel }))];
    if (kind === "across") basics.push(field("Names from", select(item, "across", columnOptions(source))));
    else if (kind === "small") basics.push(field("First and last label from", select(item, "across", columnOptions(source, { none: "No labels" }))));
    else if (!share) basics.push(field("Along the bottom", select(item, "across", columnOptions(source))));
    const parts = [heading("Chart"), grid(...basics), heading(share ? "Parts" : "Series"), ...lines];
    if (!one || !item.series.length) parts.push(make("div", { className: "actions" }, more));
    const low = settingBox(item, "low", source, "From"), high = settingBox(item, "high", source, kind === "rank" ? "Lowest rank" : "To");
    const format = settingBox(item, "format", source, "Number format");
    const hint = (text) => make("small", { className: "all" }, text);
    if (kind === "across") {
      parts.push(heading("Bars"), grid(format, tick(item, "signs", "Better to the right, worse to the left", panel),
        field("Rank beside the name", select(item, "rank", columnOptions(source, numbers))),
        field("Median line at", select(item, "line", columnOptions(source, numbers))),
        field("Pick out the one called", input(item, "mark", { placeholder: "{{ vars.council }}" })), colour(item, "mark_color", "Picked out in")));
    } else if (kind === "rank") {
      parts.push(heading("Axis"), grid(high, hint("How many were ranked. Type @ to take it from a column, because some can be missing.")));
    } else if (kind === "small") {
      parts.push(heading("Axis"), grid(low, high, hint("Leave From empty to fill the height, or use 0 to show the true size of changes.")));
    } else if (!share) {
      parts.push(heading("Axis"), grid(low, high, format, settingBox(item, "dashed", source, "Dashed years"),
        hint("Leave From and To empty to go from 0 to the highest value. Type @ to take any of these from a column."),
        tick(item, "legend", "Show the legend"), kind === "bar" ? null : tick(item, "ends", "Show the latest values")));
      if (kind !== "bar") parts.push(heading("Range"), grid(field("Grey range between", input(item, "band", { placeholder: "family_low;family_high" })),
        hint("Two columns with a ; between them, such as the lowest and highest in a group. Lines get a band, columns a whisker.")));
    }
    return parts;
  },
  table(item) {
    const source = sourceFor(item), numbers = { numbers: true, none: "No arrow" };
    const lines = item.columns.map((entry, index) => {
      const cell = make("input", { value: entry.text, className: "code", oninput: (event) => { entry.text = event.target.value; changed("cell"); } });
      const move = button("Up", () => { item.columns.splice(index - 1, 0, ...item.columns.splice(index, 1)); changed(); panel(); }, "subtle");
      move.disabled = !index;
      const more = make("details", { open: Boolean(entry.change || entry.spark) }, make("summary", {}, "Arrow, small line, width and alignment"), grid(
        field("Arrow points by", select(entry, "change", columnOptions(source, numbers))),
        field("Green or red by", select(entry, "better", columnOptions(source, { numbers: true, none: "Always grey" }))),
        field("Small line from (1;2;3)", select(entry, "spark", columnOptions(source, { none: "No line" }))),
        field("Width % (0: auto)", input(entry, "width", { type: "number", min: 0, max: 100 }), false),
        field("Align", select(entry, "align", [["left", "Left"], ["center", "Centre"], ["right", "Right"]]), false)));
      return make("div", { className: "part" },
        make("div", { className: "line" }, make("span", {}, `Column ${index + 1}`), move, button("Remove", () => { item.columns.splice(index, 1); changed(); panel(); }, "subtle")),
        field("Heading", input(entry, "label")), field("Cell", cell), insertPicker(cell, source), more);
    });
    const more = button("Add column", () => {
      const entry = columnsOf(source)[item.columns.length] ?? columnsOf(source)[0];
      item.columns.push(entry ? newColumn(entry) : { text: "", label: "Heading", align: "left", width: 0, change: "", better: "", spark: "" });
      changed();
      panel();
    });
    const groups = [field("Group rows by", select(item, "group", columnOptions(source, { none: "Don't group" }), { after: panel }))];
    if (item.group) groups.push(tick(item, "split", "A separate table for each group", panel));
    if (item.group && item.split) groups.push(field("Bigger headings by", select(item, "heading", columnOptions(source, { none: "None" }))));
    groups.push(field("Columns across the page", select(item, "across", [1, 2, 3, 4, 5, 6], { number: true, after: panel })));
    if (item.across > 1) groups.push(field("Gap (mm)", input(item, "gap", { type: "number", min: 0, step: 0.5 }), false));
    const marks = [field("Pick out cells that say", input(item, "mark", { placeholder: "{{ vars.council }}" })), colour(item, "mark_color", "Picked out in")];
    return [heading("Table"), grid(...groups,
      colour(item, "header", "Heading colour"), tick(item, "stripes", "Stripes"), tick(item, "below", "Arrows below the numbers"), ...marks),
    heading("Columns"), ...lines, make("div", { className: "actions" }, more)];
  },
};

function elementPanel(item) {
  const mm = { type: "number", step: 0.5, redraw: true }, style = item.style;
  const parts = [
    ...PANELS[item.type](item),
  ];
  if (!["contents", "image"].includes(item.type)) {
    parts.push(heading("Data"), dataEditor(item, "data", { optional: isSnippet ? "What the snippet is given" : "None" }));
  }
  parts.push(
    heading("Position (mm)"),
    grid(field("Left", input(item, "x", mm), false), field("Top", input(item, "y", mm), false),
      field("Width", input(item, "w", { ...mm, min: 1 }), false), field("Height", input(item, "h", { ...mm, min: 0.2 }), false)),
    heading("Style"),
    grid(
      field("Text size (pt)", input(style, "size", { type: "number", min: 0, step: 0.5 }), false),
      field("Weight", select(style, "weight", [[300, "Light"], [400, "Regular"], [600, "Semibold"], [700, "Bold"]], { number: true }), false),
      field("Align", select(style, "align", [["left", "Left"], ["center", "Centre"], ["right", "Right"]]), false),
      field("Vertical", select(style, "valign", [["top", "Top"], ["middle", "Middle"], ["bottom", "Bottom"]]), false),
      colour(style, "color", "Text colour"), colour(style, "background", "Background"),
      colour(style, "border", "Border"), field("Border (mm)", input(style, "border_width", { type: "number", min: 0, step: 0.1 }), false),
      field("Corners (mm)", input(style, "radius", { type: "number", min: 0, step: 0.5 }), false),
      field("Padding (mm)", input(style, "padding", { type: "number", min: 0, step: 0.5 }), false),
      tick(style, "shadow", "Shadow")),
    make("details", { open: Boolean(item.css) }, make("summary", {}, "CSS for this element"),
      make("textarea", { className: "code", value: item.css, spellcheck: false, "aria-label": "CSS", placeholder: "letter-spacing: 1px;", oninput: (event) => { item.css = event.target.value; changed("css"); } })),
    make("div", { className: "actions" }, button("Copy", duplicate), button("Forward", () => reorder(1)), button("Back", () => reorder(-1)), button("Delete", remove)),
  );
  return parts;
}

function designPanel() {
  const parts = [heading(isSnippet ? "Snippet" : kind === "base" ? "Every page" : "Page")];
  const basics = [];
  if (kind !== "base") {
    const box = input(state, "name", { maxLength: 100 });
    basics.push(field("Name", box));
    if (kind === "page") {
      basics.push(field("Title, if it isn't the name", input(state.body, "title", { maxLength: 500 })));
      basics.push(field("Heading in the contents", input(state.body, "heading", { maxLength: 500 })));
    }
    box.addEventListener("change", () => {
      const here = document.querySelector("#jump option:checked");
      if (here) here.textContent = here.textContent.replace(/^(\d+\. ).*/s, (_, number) => number + state.name);
      else document.querySelector(".bar h1").textContent = state.name;
    });
  }
  if (isSnippet) {
    for (const [index, label] of ["Width (mm)", "Height (mm)"].entries()) {
      basics.push(field(label, input(state.size, index, { type: "number", min: 5, max: 420, redraw: true }), false));
    }
  }
  if (kind === "base") parts.push(make("p", {}, "Whatever you put here is behind every page of the report."));
  parts.push(grid(...basics));
  if (isSnippet) {
    parts.push(heading("Data to design with"), dataEditor(state.body, "sample", { optional: "None" }),
      make("small", {}, "Only for this screen. On a page, the snippet is given that page's rows."));
  }
  if (kind === "page") {
    if (!state.use_code) parts.push(tick(state.body, "plain", "Leave out what's on every page"));
    parts.push(heading("Make a page for each value"));
    const repeat = { data: state.body.repeat?.data ?? null };
    const after = () => {
      const first = columnsOf(repeat.data?.source).find((item) => !item.number)?.name ?? "";
      state.body.repeat = repeat.data ? { ...state.body.repeat, data: repeat.data, column: state.body.repeat?.column || first } : null;
    };
    parts.push(dataEditor(repeat, "data", { optional: "Just one page", after }));
    if (state.body.repeat) {
      parts.push(grid(field("A page for each", select(state.body.repeat, "column", columnOptions(repeat.data.source)))));
      parts.push(tick(state.body.repeat, "mix", "Mix with the pages before, in the data's order"));
      parts.push(make("small", {}, "Write {{ each }} in the name, texts and filters to use the value, or {{ row.column }} for anything else about it."));
      if (choices.length) {
        const now = { show: show || choices[0] };
        parts.push(grid(field(`Showing (${choices.length} pages)`, select(now, "show", choices, { after: () => { show = now.show; } }))));
      }
    }
  }
  return parts;
}

function panel() {
  const open = $("right").scrollTop;
  const item = state.use_code ? null : current();
  $("right").replaceChildren(...(item ? elementPanel(item) : designPanel()).filter(Boolean));
  $("right").scrollTop = open;
}

// The list on the left

function label(item) {
  if (item.type === "text") return item.text.trim().slice(0, 60) || LABELS.shape;
  if (item.type === "snippet") return snippets.find((entry) => entry.id === item.snippet)?.name ?? LABELS.snippet;
  return LABELS[item.type];
}

function layers() {
  $("layers").replaceChildren(...[...state.body.elements].reverse().map((item) => {
    const line = button("", () => { selected = item.id; refresh(); });
    line.append(make("span", {}, label(item)));
    line.disabled = state.use_code;
    line.setAttribute("aria-pressed", item.id === selected);
    return make("li", {}, line);
  }));
}

// The canvas

const frame = $("frame"), overlay = $("overlay"), canvas = $("canvas"), stage = $("stage");
const PX = 96 / 25.4;
const narrow = window.matchMedia("(max-width: 75rem)");
let scale = 1;

function place() {
  const [width, height] = state.size;
  const room = [stage.clientWidth - 32, stage.clientHeight - 32];
  const fit = Math.min(room[0] / (width * PX), room[1] > 300 && !narrow.matches ? room[1] / (height * PX) : 9, 4);
  scale = Number($("zoom").value) || Math.max(fit, 0.1);
  canvas.style.width = `${width * PX * scale}px`;
  canvas.style.height = `${height * PX * scale}px`;
  Object.assign(frame.style, { width: `${width * PX}px`, height: `${height * PX}px`, transform: `scale(${scale})` });
  overlay.classList.toggle("off", state.use_code);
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
  overlay.replaceChildren(...state.body.elements.map((item) => {
    const node = make("button", { type: "button", className: "handle", "aria-label": label(item) });
    node.dataset.id = item.id;
    if (item.id === selected) {
      node.classList.add("on");
      for (const [name, [x, y]] of Object.entries(GRIPS)) {
        const grip = make("span", { className: "grip" });
        Object.assign(grip.style, { left: `calc(${x * 100}% - 5.5px)`, top: `calc(${y * 100}% - 5.5px)`, cursor: `${name}-resize` });
        grip.dataset.grip = name;
        node.append(grip);
      }
    }
    return node;
  }));
  place();
}

function lines(item) {
  // What edges and middles of the others can line up with.
  const x = [0, state.size[0] / 2, state.size[0]], y = [0, state.size[1] / 2, state.size[1]];
  for (const other of state.body.elements) {
    if (other === item) continue;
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
  return best;
}

function guides(x, y) {
  for (const old of overlay.querySelectorAll(".guide")) old.remove();
  if (x) overlay.append(make("div", { className: "guide", style: `left:${(x.at / state.size[0]) * 100}%;top:0;bottom:0;width:1px` }));
  if (y) overlay.append(make("div", { className: "guide", style: `top:${(y.at / state.size[1]) * 100}%;left:0;right:0;height:1px` }));
}

const round = (value) => Math.round(value * 2) / 2;

overlay.addEventListener("pointerdown", (event) => {
  const node = event.target.closest(".handle");
  if (!node || event.button) {
    if (selected !== null) { selected = null; refresh(); }
    return;
  }
  const id = Number(node.dataset.id), grip = event.target.dataset.grip ?? "";
  if (id !== selected) { selected = id; refresh(); }
  const item = current(), from = { ...item }, begin = [event.clientX, event.clientY];
  const targets = lines(item), live = overlay.querySelector(".handle.on");
  live.focus({ preventScroll: true });
  let moved = false;
  const move = (now) => {
    const by = [(now.clientX - begin[0]) / (PX * scale), (now.clientY - begin[1]) / (PX * scale)];
    if (!moved && Math.hypot(now.clientX - begin[0], now.clientY - begin[1]) < 3) return;
    moved = true;
    let x = null, y = null;
    if (!grip) {
      item.x = round(from.x + by[0]);
      item.y = round(from.y + by[1]);
      if (!now.altKey) {
        x = snap([item.x, item.x + item.w / 2, item.x + item.w], targets.x);
        y = snap([item.y, item.y + item.h / 2, item.y + item.h], targets.y);
        item.x += x?.by ?? 0;
        item.y += y?.by ?? 0;
      }
    } else {
      const edge = (low, size, delta, atStart, list) => {
        // Moves one edge and leaves the opposite one where it is.
        let point = round((atStart ? low : low + size) + delta);
        const near = now.altKey ? null : snap([point], list);
        point += near?.by ?? 0;
        return [near, atStart ? [Math.min(point, low + size - 1), Math.max(1, low + size - point)] : [low, Math.max(1, point - low)]];
      };
      if (/[ew]/.test(grip)) [x, [item.x, item.w]] = edge(from.x, from.w, by[0], grip.includes("w"), targets.x);
      if (/[ns]/.test(grip)) [y, [item.y, item.h]] = edge(from.y, from.h, by[1], grip.includes("n"), targets.y);
    }
    position(live, item);
    guides(x, y);
  };
  const stop = () => {
    window.removeEventListener("pointermove", move);
    window.removeEventListener("pointerup", stop);
    window.removeEventListener("pointercancel", stop);
    guides();
    if (moved) { changed(); panel(); }
  };
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", stop);
  window.addEventListener("pointercancel", stop);
});

overlay.addEventListener("click", (event) => {
  // From the keyboard: Enter on an element selects it.
  const node = event.target.closest(".handle");
  if (node && Number(node.dataset.id) !== selected) { selected = Number(node.dataset.id); refresh(); overlay.querySelector(".handle.on").focus(); }
});

window.addEventListener("keydown", (event) => {
  const typing = event.target.closest("input:not([type=checkbox]), textarea, select");
  const control = event.ctrlKey || event.metaKey;
  if (control && !typing && ["z", "y"].includes(event.key.toLowerCase())) {
    event.preventDefault();
    travel(event.key.toLowerCase() === "y" || event.shiftKey ? 1 : -1);
    return;
  }
  if (typing || state.use_code || !current()) return;
  const step = event.shiftKey ? 5 : 0.5, item = current();
  const way = { ArrowLeft: ["x", -step], ArrowRight: ["x", step], ArrowUp: ["y", -step], ArrowDown: ["y", step] }[event.key];
  if (way && event.target.closest(".handle")) {
    event.preventDefault();
    item[way[0]] += way[1];
    changed("arrow");
    place();
    panel();
  } else if (event.key === "Delete" || event.key === "Backspace") {
    event.preventDefault();
    remove();
  } else if (event.key === "Escape") {
    selected = null;
    refresh();
  } else if (control && event.key.toLowerCase() === "d") {
    event.preventDefault();
    duplicate();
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
  if (!current()) selected = null;
  travelButtons();
  refresh();
  codeView();
  schedule();
}

// Saving. Every change is saved, and the answer is how the design looks now.

const csrf = { "X-CSRFToken": document.querySelector("[name=csrfmiddlewaretoken]").value };
let timer = 0, sending = false, waiting = false, blocked = false;

function saved(text, problem = false) {
  $("saved").textContent = text;
  $("saved").classList.toggle("problem", problem);
}

function changed(key = "") {
  remember(key && `${selected}/${key}`);
  schedule();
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
    if (!current() && !$("right").contains(document.activeElement)) panel();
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
    if (found && !state.use_code) notes.push(`“${label(found)}” doesn't fit its box, so part of it is cut off.`);
  }
  $("notes").replaceChildren(
    ...(result.error ? [make("div", { className: "message danger" }, result.error)] : []),
    ...(notes.length ? [make("div", { className: "message warning" }, ...(notes.length === 1 ? notes : [make("ul", {}, ...notes.slice(0, 8).map((note) => make("li", {}, note)))]))] : []));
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
    : ["The designer writes this code. To change only part of it, add a Code element or use an element's own CSS. ", button("Edit all of it by hand", () => {
      Object.assign(state, { use_code: true, html: made.html, css: made.css });
      selected = null;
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
  for (const node of $("palette").children) node.disabled = state.use_code;
  layers();
  handles();
  panel();
}

for (const type of Object.keys(LABELS)) {
  if (type === "contents" && isSnippet) continue;
  $("palette").append(button(LABELS[type], () => add(newElement(type))));
}
$("undo").addEventListener("click", () => travel(-1));
$("redo").addEventListener("click", () => travel(1));
$("zoom").addEventListener("change", place);
$("jump")?.addEventListener("change", (event) => { location.href = event.target.value; });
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
