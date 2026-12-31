// What the panel on the right shows: an element's tabs, several elements, or the page itself.

import {
  amountField, button, choices, colour, field, grid, heading, hint, hooks, icon, input, list, make, move, section, select, tick, toggle,
} from "./ui.js";
import { conditionEditor, ctx as tokens, formatField, OPS, NO_RIGHT, ref, textEditor, valueEditor } from "./tokens.js";

export const P = {
  kind: "page", isSnippet: false, state: null, datasets: [], snippets: [], images: [], pictures: {}, icons: [], fonts: [],
  root: null, csrf: {}, current: () => null, chosen: () => [], act: {}, choices: [], show: "", designUrl: "",
};

export const columnsOf = (source) => P.datasets.find((item) => item.name === source)?.columns ?? [];
export const sourceFor = (item) => item?.data?.source || P.state.body.sample?.source || P.state.body.repeat?.data?.source || "";
const numbersOf = (source) => columnsOf(source).filter((item) => item.number).map((item) => item.name);
const namesOf = (source) => columnsOf(source).map((item) => item.name);
const withNone = (none, names) => [["", none], ...names];

export const DEFAULT_STYLE = {
  size: 12, weight: 400, padding: 0, border_width: 0, radius: 0, color: "", background: "", border: "",
  align: "left", valign: "top", shadow: false, italic: false, font: "", decoration: "", transform: "", letter: 0, line: 0,
  wrap: "", text_columns: 1, column_gap: 5, opacity: 100, rotate: 0, shadow_x: 0.2, shadow_y: 0.5, shadow_blur: 0,
  shadow_color: "", background2: "", angle: 180, border_style: "solid", border_sides: "trbl", overflow: "", pad: null,
};

const TEXT_RESET = { weight: 400, color: "", transform: "", letter: 0, italic: false, decoration: "" };
export const QUICK = [
  ["Title", { ...TEXT_RESET, size: 24, weight: 300 }],
  ["Heading", { ...TEXT_RESET, size: 16, weight: 600 }],
  ["Subheading", { ...TEXT_RESET, size: 12, weight: 600, color: "#5d2381" }],
  ["Body text", { ...TEXT_RESET, size: 11 }],
  ["Caption", { ...TEXT_RESET, size: 8, color: "#616161" }],
  ["Label", { ...TEXT_RESET, size: 8, weight: 600, transform: "uppercase", letter: 1 }],
  ["Big number", { ...TEXT_RESET, size: 28, weight: 700, align: "center", valign: "middle" }],
  ["Card", { background: "#ffffff", border: "#d3d3d3", border_width: 0.3, radius: 1.3, shadow: true, padding: 2 }],
  ["Banner", { background: "#5d2381", color: "#ffffff", padding: 2, valign: "middle", weight: 600 }],
  ["Plain", { ...DEFAULT_STYLE, size: undefined }],
];

export function applyQuick(styles, name) {
  const found = QUICK.find(([label]) => label === name)?.[1];
  if (!found) return;
  for (const style of styles) for (const [key, value] of Object.entries(found)) if (value !== undefined) style[key] = structuredClone(value);
}

// The data an element shows

export function dataEditor(holder, key, { optional = "", after = null } = {}) {
  const data = holder[key];
  const redo = () => { hooks.changed(); hooks.panel(); };
  const picker = make("select", {
    onchange: (event) => {
      const source = event.target.value;
      holder[key] = source ? { filters: [], sort: "", descending: false, limit: 0, ...holder[key], source } : null;
      after?.();
      redo();
    },
  });
  if (optional || !data) picker.append(make("option", { value: "" }, optional || "Choose a dataset"));
  const known = P.datasets.map((item) => item.name);
  if (data && !known.includes(data.source)) known.push(data.source);
  for (const name of known) picker.append(make("option", { value: name, selected: data?.source === name }, columnsOf(name).length ? name : `${name} (missing)`));
  const parts = [field("Dataset", picker)];
  if (!P.datasets.length) parts.push(hint("Make a dataset under My datasets first."));
  if (!data) return grid(...parts);
  const source = () => data.source;
  for (const [index, filter] of data.filters.entries()) {
    filter.op ||= filter.is === false ? "is not" : "is";
    const right = NO_RIGHT.includes(filter.op) ? null
      : valueEditor(filter, "value", source, { column: filter.column, label: "Value", several: ["is", "is not"].includes(filter.op) });
    parts.push(make("div", { className: "part all" },
      make("div", { className: "line" }, make("span", {}, index ? "And where" : "Only rows where"), button("Remove", () => { data.filters.splice(index, 1); redo(); }, "subtle")),
      grid(field("Column", select(filter, "column", namesOf(data.source), { after: hooks.panel }), { all: false }),
        field("Test", select(filter, "op", OPS, { after: (op) => { filter.is = op !== "is not"; hooks.panel(); } }), { all: false }),
        right)));
  }
  parts.push(make("div", { className: "actions all" }, button(data.filters.length ? "Add another filter" : "Add a filter", () => {
    const by = P.state.body.repeat?.column;
    const column = by && namesOf(data.source).includes(by) && !data.filters.length ? by : namesOf(data.source)[0] ?? "";
    data.filters.push({ column, is: true, op: "is", value: column === by && !P.isSnippet ? "{{ each }}" : "" });
    redo();
  })));
  parts.push(field("Sort by", select(data, "sort", withNone("As it comes", namesOf(data.source)), { after: hooks.panel }), { all: false }));
  if (data.sort) parts.push(field("Order", select(data, "descending", [[false, "Smallest first"], [true, "Largest first"]].map(([v, t]) => [String(v), t]), { after: (value) => { data.descending = value === "true"; } }), { all: false }));
  parts.push(field("Most rows", input(data, "limit", { type: "number", min: 0, step: 1 }), { all: false, hint: "0 for all of them" }));
  return grid(...parts);
}

// Content: what each kind of element shows

function textContent(item) {
  return [grid(textEditor(item, "text", () => sourceFor(item), { formatting: true, label: "Text", placeholder: "Write here" }),
    hint("Select words to format them. + Data puts in a value from the data, which changes with each page."))];
}

function listContent(item) {
  return [grid(
    textEditor(item, "text", () => sourceFor(item), { formatting: true, label: "Each line says" }),
    field("Shown as", select(item, "marker", [["lines", "Lines"], ["bullets", "Bullet points"], ["numbers", "Numbered"], ["commas", "One line, with commas"]]), { all: false }),
    field("With no rows, show", input(item, "empty", { placeholder: "Nothing" }), { all: false }),
    hint("One line for each row of the data chosen on the Data tab."))];
}

function codeContent(item) {
  const box = make("textarea", { className: "code", value: item.text, spellcheck: false, oninput: (event) => { item.text = event.target.value; hooks.changed("text"); } });
  const insert = make("select", {
    onchange: (event) => {
      box.setRangeText(event.target.value, box.selectionStart, box.selectionEnd, "end");
      box.dispatchEvent(new Event("input"));
      event.target.value = "";
      box.focus();
    },
  }, make("option", { value: "" }, "Choose…"),
  ...columnsOf(sourceFor(item)).map((entry) => make("option", { value: `{{ ${ref(entry.name)} }}` }, entry.name)),
  ...tokens.values.map((name) => make("option", { value: `{{ ${ref(name, "vars")} }}` }, `Report value: ${name}`)),
  make("option", { value: "{% for row in rows %}\n  \n{% endfor %}" }, "A loop over the rows"),
  make("option", { value: "{% if row.value > 0 %}\n  \n{% endif %}" }, "Something shown only when…"));
  return [hint("Advanced: your own HTML and Jinja2. The Code view lists what you can use."), grid(field("HTML and Jinja2", box), field("Insert", insert))];
}

function imageContent(item) {
  const upload = make("input", {
    type: "file", accept: "image/*",
    onchange: async () => {
      const form = new FormData();
      form.append("file", upload.files[0]);
      form.append("json", "1");
      const answer = await fetch(P.root.dataset.images, { method: "POST", body: form, headers: P.csrf });
      const result = await answer.json().catch(() => ({ error: "That didn't work. Try again." }));
      if (result.error) { window.alert(result.error); return; }
      P.images.push(result);
      Object.assign(item, { image: result.id, picture: "", icon: "" });
      hooks.changed();
      hooks.panel();
    },
  });
  const choice = { which: item.icon ? `icon:${item.icon}` : item.picture || String(item.image || 0) };
  const parts = [
    field("Image", select(choice, "which", [["0", "None"],
      { group: "Your images", options: P.images.map((entry) => [String(entry.id), entry.name]) },
      { group: "Pictures", options: Object.entries(P.pictures) },
      { group: "Icons", options: P.icons.map((name) => [`icon:${name}`, name]) }], {
      after: (which) => {
        item.icon = which.startsWith("icon:") ? which.slice(5) : "";
        item.picture = which in P.pictures ? which : "";
        item.image = Number(which) || 0;
        hooks.panel();
      },
    })),
    field("Add an image from this computer", upload)];
  if (item.picture || item.icon) parts.push(colour(item.style, "color", "Colour"));
  else if (item.image) parts.push(field("Fit", select(item, "fill", [["false", "Whole image, in the box"], ["true", "Fill the box, cropping"]].map(([v, t]) => [v, t]), { after: (value) => { item.fill = value === "true"; } }), { all: false }));
  if (item.picture === "councils") {
    parts.push(valueEditor(item, "highlight", () => sourceFor(item), { label: "Council to pick out", column: "" }), colour(item, "highlight_color", "Picked out in"));
  }
  return [grid(...parts)];
}

function snippetContent(item) {
  const source = sourceFor(item), parts = [
    field("Snippet", select(item, "snippet", [[0, "Choose a snippet"], ...P.snippets.map((entry) => [entry.id, entry.name])], { number: true, after: hooks.panel })),
  ];
  if (item.snippet) parts.push(make("a", { className: "all", href: P.designUrl.replace("/0/", `/${item.snippet}/`) }, "Edit this snippet"));
  parts.push(field("Repeat it for each", select(item, "by", withNone("Don't repeat", namesOf(source)), { after: hooks.panel })));
  if (item.by) {
    parts.push(field("Across", select(item, "columns", [[0, "Automatic"], [-1, "All in one row"], ...[1, 2, 3, 4, 5, 6].map((n) => [n, String(n)])], { number: true }), { all: false }));
    parts.push(field("Leave room for rows", input(item, "rows", { type: "number", min: 0, max: 20, step: 1 }), { all: false, hint: "0: as many as needed" }));
    parts.push(amountField("Gap", item, "gap", "mm", { min: 0 }));
  }
  if (!P.snippets.length) parts.push(hint("Make a snippet on the Reports page first."));
  else parts.push(hint("The snippet is given this element's data (Data tab), or each value's rows when it repeats."));
  return [grid(...parts)];
}

const KINDS = [["line", "Lines"], ["area", "Lines, the first one filled"], ["bar", "Bars"], ["columns", "Columns, with marks for the others"],
  ["scatter", "Points only"], ["pie", "Pie, a slice for each row"], ["donut", "Ring, a slice for each row, with the total"],
  ["across", "Bars across, one for each row"], ["rank", "Rank over time, 1 at the top"], ["small", "Small line, no axis"], ["share", "One bar, split by count"]];
const LOOK = {
  title: "", x_title: "", y_title: "", text_size: 0, text_color: "", grid: "y", grid_color: "", axis_line: false, background: "",
  legend_at: "top", curve: "smooth", point_labels: false, stack: false, bar_width: 75, ticks: 0, x_angle: 0, colors: [],
};
const AXES = ["area", "line", "bar", "columns", "scatter"], PIES = ["pie", "donut"];
const DASH = [["solid", "Solid"], ["dash", "Dashes"], ["dot", "Dots"], ["dashdot", "Dash and dot"], ["long", "Long dashes"]];
const MARKER = [["", "Automatic"], ["none", "None"], ["circle", "Circles"], ["square", "Squares"], ["diamond", "Diamonds"], ["triangle", "Triangles"], ["cross", "Crosses"]];
const SLICES = ["#5d2381", "#23815d", "#2b4563", "#c25700", "#0f6cbd", "#a4262c", "#7a7a7a", "#8a6d00"];

// How one series is drawn: only the settings that differ from the default are kept.
function seriesLook(line, kind) {
  line.style ||= {};
  const style = line.style;
  const view = new Proxy(style, {
    get: (target, key) => target[key] ?? { width: 0.9, dash: "solid", marker: "", marker_size: kind === "scatter" ? 1.2 : 1, opacity: 100, fill: false }[key],
    set: (target, key, value) => {
      const plain = { width: 0.9, dash: "solid", marker: "", marker_size: kind === "scatter" ? 1.2 : 1, opacity: 100, fill: false }[key];
      if (value === plain || value === "" || Number.isNaN(value)) delete target[key]; else target[key] = value;
      return true;
    },
  });
  const parts = [amountField("Opacity", view, "opacity", "%", { min: 5, max: 100, step: 5 })];
  if (kind !== "bar") {
    if (kind !== "scatter") {
      parts.unshift(amountField("Line width", view, "width", "pt", { min: 0.1, max: 5, step: 0.1 }),
        field("Line", select(view, "dash", DASH), { all: false }));
      parts.push(tick(view, "fill", "Fill below the line"));
    }
    parts.push(field("Points", select(view, "marker", MARKER), { all: false }),
      amountField("Point size", view, "marker_size", "mm", { min: 0.3, max: 5, step: 0.1 }));
  }
  return section("How it's drawn", [grid(...parts)], { open: false, id: "series-look" });
}

function chartLook(item) {
  const kind = item.kind, pie = PIES.includes(kind), source = sourceFor(item);
  if (!AXES.includes(kind) && !pie) return [hint("This kind of chart has a fixed look, apart from its colours and size.")];
  item.look = { ...LOOK, ...(item.look || {}) };
  const look = item.look;
  if (item.legend === false) { look.legend_at = "none"; item.legend = true; } // the older switch
  const sections = [
    section("Titles", [
      textEditor(look, "title", () => source, { single: true, label: "Title above the chart", placeholder: "None" }),
      pie ? null : textEditor(look, "x_title", () => source, { single: true, label: "Title along the bottom", placeholder: "None" }),
      pie ? null : textEditor(look, "y_title", () => source, { single: true, label: "Title up the side", placeholder: "None" }),
    ], { id: "chart-titles" }),
    section("Text", [grid(
      amountField("Size", look, "text_size", "pt", { min: 0, max: 24, step: 0.5 }),
      colour(look, "text_color", "Colour"),
      hint("Size 0 is the usual size, a little over 8 pt."))], { open: false, id: "chart-text" }),
    section("Legend", [grid(
      field("Where", choices(look, "legend_at", [["top", "Top"], ["bottom", "Bottom"], ["right", "Right"], ["none", "None"]], { label: "Legend" })),
      tick(look, "point_labels", pie ? "Each slice's share on it" : "A value on each point or bar"))], { open: false, id: "chart-legend" }),
  ];
  if (pie) {
    look.colors = look.colors.length ? look.colors : [...SLICES];
    const swatches = look.colors.map((_, index) => {
      const holder = { get value() { return look.colors[index]; }, set value(colour) { look.colors[index] = colour; } };
      return colour(holder, "value", `Slice ${index + 1}`, { none: false });
    });
    sections.push(section("Slice colours", [grid(...swatches),
      make("div", { className: "actions all" },
        look.colors.length < 12 ? button("Add a colour", () => { look.colors.push(SLICES[look.colors.length % SLICES.length]); hooks.changed(); hooks.panel(); }) : null,
        look.colors.length > 1 ? button("Remove the last", () => { look.colors.pop(); hooks.changed(); hooks.panel(); }, "subtle") : null),
      hint("Used in turn, one for each row. With more rows than colours they start again.")], { open: false, id: "chart-slices" }));
    return sections;
  }
  sections.push(
    section("Axes and grid", [grid(
      field("Gridlines", choices(look, "grid", [["y", "Across"], ["x", "Up"], ["both", "Both"], ["none", "None"]], { label: "Gridlines" })),
      colour(look, "grid_color", "Gridline colour"),
      tick(look, "axis_line", "Draw the axis lines"),
      amountField("About this many steps", look, "ticks", "", { min: 0, max: 20, step: 1 }),
      amountField("Turn the labels along the bottom", look, "x_angle", "°", { min: 0, max: 90, step: 15 }),
      colour(look, "background", "Plot background"),
      hint("0 steps chooses for the size of the chart."))], { open: false, id: "chart-axes" }),
    section(kind === "bar" ? "Bars" : "Lines", [grid(
      kind === "bar" ? amountField("Bar width", look, "bar_width", "% of the space", { min: 10, max: 100, step: 5 })
        : kind === "scatter" || kind === "columns" ? null
          : field("Shape", choices(look, "curve", [["smooth", "Smooth"], ["straight", "Straight"], ["steps", "Steps"]], { label: "Line shape" })),
      ["bar", "area", "line"].includes(kind) ? tick(look, "stack", kind === "bar" ? "Stack the bars" : "Stack the lines, each on the one before") : null)],
    { open: false, id: "chart-lines" }));
  return sections;
}


// A chart setting: automatic, a number, or taken from a column (stored as @column).
function settingField(item, key, label, source, { auto = "Automatic", numbers = true } = {}) {
  const now = item[key] ?? "";
  const mode = { pick: now === "" ? "" : now.startsWith("@") ? now : "number" };
  const number = make("input", { type: "number", value: mode.pick === "number" ? now : "", "aria-label": `${label}: number`, oninput: (event) => { item[key] = event.target.value; hooks.changed(key); } });
  number.hidden = mode.pick !== "number";
  const columns = (numbers ? numbersOf(source) : namesOf(source)).map((name) => [`@${name}`, `From ${name}`]);
  const box = select(mode, "pick", [["", auto], ["number", "A number…"], { group: "From the data", options: columns }], {
    after: (pick) => { number.hidden = pick !== "number"; item[key] = pick === "number" ? number.value || "0" : pick; if (pick === "number") { number.value = item[key]; number.focus(); } },
  });
  return field(label, box, { all: false, around: make("div", { className: "stack" }, box, number) });
}

function chartContent(item) {
  const source = sourceFor(item), kind = item.kind, share = kind === "share", one = ["small", "rank", "across"].includes(kind);
  const parts = [grid(field("Kind of chart", select(item, "kind", KINDS, { after: hooks.panel })),
    kind === "across" || PIES.includes(kind) ? field("Names from", select(item, "across", namesOf(source)))
      : kind === "small" ? field("First and last label from", select(item, "across", withNone("No labels", namesOf(source))))
        : share ? null : field("Along the bottom", select(item, "across", namesOf(source))))];
  const pie = PIES.includes(kind);
  const series = item.series.slice(0, one || pie ? 1 : undefined);
  parts.push(heading(share ? "Parts" : one || PIES.includes(kind) ? "Shown" : "Lines and bars"));
  parts.push(...list(series, (line, index) => make("div", { className: "part" },
    make("div", { className: "line" }, make("span", {}, share ? `Part ${index + 1}` : one ? "Values" : `Series ${index + 1}`),
      index ? button("Up", () => { move(item.series, index, index - 1); hooks.changed(); hooks.panel(); }, "subtle") : null,
      button("Remove", () => { item.series.splice(index, 1); hooks.changed(); hooks.panel(); }, "subtle")),
    grid(field(share ? "Count rows where this column" : "Column", select(line, "column", share ? namesOf(source) : numbersOf(source)), { all: !share && one }),
      one ? null : share ? field("says", input(line, "label"), { all: false }) : textEditor(line, "label", () => source, { single: true, label: "Name in the legend", placeholder: line.column }),
      kind === "across" && item.signs || pie ? null : colour(line, "color", "Colour", { none: false })),
    AXES.includes(kind) && kind !== "columns" ? seriesLook(line, kind) : null), {
    add: (one || pie) && item.series.length ? null : () => {
      const name = (share ? namesOf(source) : numbersOf(source))[item.series.length] ?? (share ? namesOf(source) : numbersOf(source))[0];
      if (!name) return;
      const palette = ["#5d2381", "#23815d", "#2b4563", "#c25700", "#0f6cbd", "#a4262c", "#7a7a7a", "#8a6d00"];
      item.series.push({ column: name, label: share ? "" : name, color: palette[item.series.length % palette.length] });
      hooks.changed();
      hooks.panel();
    },
    addText: share ? "Add a part" : "Add a series",
    empty: numbersOf(source).length || share ? "" : "This dataset has no number columns.",
  }));
  if (kind === "across") {
    parts.push(heading("Bars"), grid(formatField(item, "format", source),
      tick(item, "signs", "Better to the right, worse to the left (green and red)", hooks.panel),
      field("Rank beside the name", select(item, "rank", withNone("None", numbersOf(source))), { all: false }),
      field("Median line at", select(item, "line", withNone("None", numbersOf(source))), { all: false }),
      valueEditor(item, "mark", () => source, { label: "Pick out the bar for", column: item.across }),
      colour(item, "mark_color", "Picked out in", { none: false })));
  } else if (kind === "rank") {
    parts.push(heading("Axis"), grid(settingField(item, "high", "How many were ranked", source, { auto: "As many as the data shows" }),
      hint("Taking it from a column allows for years when some councils are missing.")));
  } else if (kind === "small") {
    parts.push(heading("Axis"), grid(settingField(item, "low", "From", source, { auto: "Fill the height" }), settingField(item, "high", "To", source)));
  } else if (PIES.includes(kind)) {
    parts.push(heading("Numbers"), grid(formatField(item, "format", source)));
  } else if (!share) {
    parts.push(heading("Axis"), grid(settingField(item, "low", "From", source, { auto: "0" }), settingField(item, "high", "To", source, { auto: "The highest value" }),
      formatField(item, "format", source),
      valueEditor(item, "dashed", () => source, { label: "Dashed periods", column: item.across, several: true }),
      kind === "bar" || kind === "scatter" ? null : tick(item, "ends", "Show the latest values at the ends")));
    if (kind !== "bar" && kind !== "scatter") {
      const [low, high] = (item.band || ";").split(";");
      const band = { low, high };
      const set = () => { item.band = band.low && band.high ? `${band.low};${band.high}` : ""; };
      parts.push(heading("Range"), grid(
        field("Grey range from", select(band, "low", withNone("None", numbersOf(source)), { after: set }), { all: false }),
        field("to", select(band, "high", withNone("None", numbersOf(source)), { after: set }), { all: false }),
        hint("Such as the lowest and highest in the family group. Lines get a band, columns a whisker.")));
    }
  }
  parts.push(heading("Look"), ...chartLook(item));
  return parts;
}

function newColumn(entry) {
  const text = entry ? (entry.number ? `{{ ${ref(entry.name)}|number("#,##0.##") }}` : `{{ ${ref(entry.name)} }}`) : "";
  return { text, label: entry?.name ?? "Heading", align: entry?.number ? "right" : "left", width: 0, change: "", better: "", spark: "", bold: false, rules: [] };
}

function rulesEditor(holder, source, { title = "Change the style when", subject = "" } = {}) {
  holder.rules ||= [];
  const parts = holder.rules.map((rule, index) => make("div", { className: "part all rule" },
    make("div", { className: "line" }, make("span", {}, `Rule ${index + 1}`), button("Remove", () => { holder.rules.splice(index, 1); hooks.changed(); hooks.panel(); }, "subtle")),
    grid(...conditionEditor(rule, "when", source, { title: "When" }),
      colour(rule, "color", "Text colour"), colour(rule, "background", "Fill"),
      field("Weight", select(rule, "weight", [[0, "Unchanged"], [400, "Regular"], [600, "Semibold"], [700, "Bold"]], { number: true }), { all: false }),
      tick(rule, "italic", "Italic"))));
  parts.push(make("div", { className: "actions all" }, button(holder.rules.length ? "Add another rule" : `Add a rule`, () => {
    const first = subject || (columnsOf(source())[0] ? `{{ ${ref(columnsOf(source())[0].name)} }}` : "{{ page_number }}");
    holder.rules.push({ when: { all: true, tests: [{ left: first, op: ">", right: "" }] }, color: "#a4262c", background: "", weight: 0, italic: false });
    hooks.changed();
    hooks.panel();
  })));
  return [heading(title), ...parts];
}

function tableContent(item) {
  const source = sourceFor(item), arrows = withNone("No arrow", numbersOf(source));
  const columns = item.columns.map((entry, index) => {
    const cell = textEditor(entry, "text", () => source, { single: true, label: "Each cell shows" });
    const quick = make("select", {
      "aria-label": "Show a column in the cells",
      onchange: (event) => {
        const found = columnsOf(source).find((column) => column.name === event.target.value);
        if (!found) return;
        Object.assign(entry, { text: newColumn(found).text, label: entry.label === "Heading" || !entry.label ? found.name : entry.label, align: found.number ? "right" : "left" });
        hooks.changed();
        hooks.panel();
      },
    }, make("option", { value: "" }, "Show a column…"), ...namesOf(source).map((name) => make("option", { value: name }, name)));
    const body = grid(
      textEditor(entry, "label", () => source, { single: true, label: "Heading" }),
      cell, field("Quick choice", quick, { all: false }),
      field("Align", choices(entry, "align", [["left", icon("text-left"), "Left"], ["center", icon("text-center"), "Centre"], ["right", icon("text-right"), "Right"]], { label: "Align" }), { all: false }),
      field("Width", input(entry, "width", { type: "number", min: 0, max: 100 }), { all: false, hint: "% of the table; 0 for automatic" }),
      tick(entry, "bold", "Bold"),
      field("Arrow points up or down by", select(entry, "change", arrows), { all: false }),
      field("Green or red by", select(entry, "better", withNone("Always grey", numbersOf(source))), { all: false }),
      field("Small line from", select(entry, "spark", withNone("No line", namesOf(source))), { all: false, hint: "A column holding numbers such as 1;3;2" }),
      ...rulesEditor(entry, () => source, { title: "Change the cell's style when", subject: (entry.text.match(/^\{\{[^}]*\}\}/) || [""])[0].replace(/\|[^}]*/, " ").replace(/\s+\}\}$/, " }}") }));
    return make("details", { className: "part column-part", open: item.columns.length < 3 },
      make("summary", {}, make("span", {}, entry.label || `Column ${index + 1}`),
        button("↑", () => { move(item.columns, index, index - 1); hooks.changed(); hooks.panel(); }, "subtle", { title: "Move left", "aria-label": `Move ${entry.label} left`, disabled: !index }),
        button("↓", () => { move(item.columns, index, index + 1); hooks.changed(); hooks.panel(); }, "subtle", { title: "Move right", "aria-label": `Move ${entry.label} right`, disabled: index === item.columns.length - 1 }),
        button("Remove", () => { item.columns.splice(index, 1); hooks.changed(); hooks.panel(); }, "subtle", { "aria-label": `Remove ${entry.label}` })),
      body);
  });
  const add = make("select", {
    "aria-label": "Add a column",
    onchange: (event) => {
      const found = columnsOf(source).find((column) => column.name === event.target.value);
      item.columns.push(newColumn(found));
      hooks.changed();
      hooks.panel();
    },
  }, make("option", { value: "", selected: true, disabled: true }, "Add a column…"), make("option", { value: "-" }, "An empty column"),
  ...namesOf(source).map((name) => make("option", { value: name }, name)));
  const groups = [field("Group rows by", select(item, "group", withNone("Don't group", namesOf(source)), { after: hooks.panel }))];
  if (item.group) groups.push(tick(item, "split", "A separate table for each group", hooks.panel));
  if (item.group && item.split) groups.push(field("Bigger headings by", select(item, "heading", withNone("None", namesOf(source)))));
  groups.push(field("Tables across", select(item, "across", [1, 2, 3, 4, 5, 6], { number: true, after: hooks.panel }), { all: false }));
  if (item.across > 1 || item.split) groups.push(amountField("Gap", item, "gap", "mm", { min: 0 }));
  return [heading("Columns"), ...columns, make("div", { className: "actions" }, add),
    heading("Rows"), grid(...groups, valueEditor(item, "mark", () => source, { label: "Pick out cells that say", column: "" }),
      colour(item, "mark_color", "Picked out in", { none: false }))];
}

const CONTENT = {
  text: textContent,
  list: listContent,
  html: codeContent,
  image: imageContent,
  snippet: snippetContent,
  chart: chartContent,
  table: tableContent,
  trend(item) {
    const source = sourceFor(item);
    return [grid(
      field("Points up or down by", select(item, "change", withNone("None", numbersOf(source)))),
      field("Green or red by", select(item, "better", withNone("Always grey", numbersOf(source)))),
      tick(item, "caption", "Say it in words underneath"))];
  },
  badge(item) {
    return [grid(field("Rank", select(item, "value", withNone("None", numbersOf(sourceFor(item))))), colour(item.style, "color", "Colour"))];
  },
  contents(item) {
    return [grid(
      field("Columns", select(item, "columns", [1, 2, 3, 4, 5, 6], { number: true }), { all: false }),
      colour(item, "header", "Colour", { none: false }), tick(item, "stacked", "Page numbers above the names"),
      hint("Lists the pages after this one. Each page's own settings say which heading it goes under."))];
  },
};

// Style

const WEIGHT = [[300, "Light"], [400, "Regular"], [600, "Semibold"], [700, "Bold"]];
const ANGLES = [[180, "Top to bottom"], [90, "Left to right"], [135, "Diagonal, down"], [45, "Diagonal, up"], [0, "Bottom to top"], [270, "Right to left"]];
const LINES = [[0, "Usual"], [1, "Tight (1)"], [1.15, "1.15"], [1.3, "1.3"], [1.5, "1.5"], [2, "Double (2)"]];

export function styleTab(styles, item = null) {
  // Several elements at once: a change goes to all of them.
  const style = styles.length === 1 ? styles[0] : new Proxy({ ...styles[0] }, {
    set(target, key, value) { target[key] = value; for (const each of styles) each[key] = structuredClone(value); return true; },
  });
  const quick = { name: "" };
  const parts = [grid(field("Apply a ready-made style", select(quick, "name", [["", "Choose…"], ...QUICK.map(([name]) => [name, name])], {
    after: (name) => { applyQuick(styles, name); hooks.panel(); hooks.redraw(); },
  })))];
  const sides = { t: "Top", r: "Right", b: "Bottom", l: "Left" };
  const sideButtons = make("div", { className: "choices", role: "group", "aria-label": "Sides with a border" },
    ...Object.entries(sides).map(([side, name]) => {
      const node = button(name[0], () => {
        const now = new Set(style.border_sides);
        now.has(side) ? now.delete(side) : now.add(side);
        style.border_sides = "trbl".split("").filter((each) => now.has(each)).join("") || "trbl";
        hooks.changed();
        hooks.panel();
      }, "", { "aria-pressed": String(style.border_sides.includes(side)), title: name, "aria-label": name });
      return node;
    }));
  const each = { on: Array.isArray(style.pad) };
  parts.push(
    section("Text", [grid(
      field("Font", select(style, "font", P.fonts), { all: false }),
      amountField("Size", style, "size", "pt", { min: 0, step: 0.5 }),
      field("Weight", select(style, "weight", WEIGHT, { number: true }), { all: false }),
      field("Look", make("div", { className: "choices" },
        toggle(style, "italic", make("i", {}, "I"), "Italic"),
        toggle(style, "decoration", make("u", {}, "U"), "Underline", { on: "underline", off: "" }),
        toggle(style, "decoration", make("s", {}, "S"), "Crossed out", { on: "line-through", off: "" })), { all: false }),
      colour(style, "color", "Colour", { fallback: "" }),
      field("Letters", select(style, "transform", [["", "As typed"], ["uppercase", "CAPITALS"], ["lowercase", "lower case"], ["capitalize", "First Letters"]]), { all: false }),
      field("Align", choices(style, "align", [["left", icon("text-left"), "Left"], ["center", icon("text-center"), "Centre"], ["right", icon("text-right"), "Right"], ["justify", icon("text-justify"), "Justified"]], { label: "Align" }), { all: false }),
      field("Up and down", choices(style, "valign", [["top", icon("top"), "Top"], ["middle", icon("middle"), "Middle"], ["bottom", icon("bottom"), "Bottom"]], { label: "Up and down" }), { all: false }),
      amountField("Letter spacing", style, "letter", "pt", { min: -5, max: 20, step: 0.1 }),
      field("Line spacing", select(style, "line", LINES, { number: true }), { all: false }),
      field("Long text", select(style, "wrap", [["", "Wraps onto more lines"], ["nowrap", "Stays on one line"], ["ellipsis", "One line, cut off with …"]]), { all: false }),
      field("Text columns", select(style, "text_columns", [1, 2, 3, 4, 5, 6], { number: true, after: hooks.panel }), { all: false }),
      style.text_columns > 1 ? amountField("Gap between", style, "column_gap", "mm", { min: 0 }) : null)], { id: "text" }),
    section("Fill", [grid(
      colour(style, "background", "Colour"),
      colour(style, "background2", "Fade to"),
      style.background2 ? field("Fade", select(style, "angle", ANGLES, { number: true }), { all: false }) : null,
      amountField("Opacity", style, "opacity", "%", { min: 0, max: 100, step: 5 }))], { id: "fill" }),
    section("Border", [grid(
      colour(style, "border", "Colour"),
      amountField("Thickness", style, "border_width", "mm", { min: 0, step: 0.1 }),
      field("Line", select(style, "border_style", [["solid", "Solid"], ["dashed", "Dashed"], ["dotted", "Dotted"], ["double", "Double"]]), { all: false }),
      field("Sides", sideButtons, { all: false }),
      amountField("Round corners", style, "radius", "mm", { min: 0 }),
      style.border && !style.border_width ? hint("Give the border a thickness to see it.") : null)], { id: "border", open: false }),
    section("Space inside", [grid(
      tick(each, "on", "Different on each side", () => { style.pad = each.on ? [style.padding, style.padding, style.padding, style.padding] : null; hooks.panel(); }),
      ...(each.on ? ["Top", "Right", "Bottom", "Left"].map((name, index) => {
        const sidesNow = { value: style.pad[index] };
        const box = make("input", { type: "number", min: 0, step: 0.5, value: sidesNow.value, className: "amount", oninput: (event) => {
          if (event.target.value === "") return;
          const pad = [...style.pad];
          pad[index] = Number(event.target.value);
          style.pad = pad;
          hooks.changed(`pad${index}`);
        } });
        return field(name, box, { all: false, around: make("div", { className: "unit" }, box, make("span", {}, "mm")) });
      }) : [amountField("Every side", style, "padding", "mm", { min: 0 })]))], { id: "space", open: false }),
    section("Shadow", [grid(
      tick(style, "shadow", "Shadow", hooks.panel),
      ...(style.shadow ? [amountField("Right", style, "shadow_x", "mm", { step: 0.1 }), amountField("Down", style, "shadow_y", "mm", { step: 0.1 }),
        amountField("Blur", style, "shadow_blur", "mm", { min: 0, step: 0.1 }), colour(style, "shadow_color", "Colour", { fallback: "#dcdcdc", none: false })] : []))], { id: "shadow", open: false }),
  );
  if (item?.type === "table") {
    parts.push(section("Table", [grid(
      colour(item, "header", "Heading row", { none: false }), colour(item, "header_text", "Heading text", { none: false }),
      tick(item, "stripes", "Stripes", hooks.panel), item.stripes ? colour(item, "stripe", "Stripe colour", { none: false }) : null,
      field("Lines", select(item, "lines", [["", "None"], ["rows", "Between rows"], ["grid", "Around every cell"]], { after: hooks.panel }), { all: false }),
      item.lines ? colour(item, "line_color", "Line colour", { none: false }) : null,
      amountField("Space in cells", item, "cell_padding", "mm", { min: 0, step: 0.1 }),
      tick(item, "below", "Arrows under the numbers"))], { id: "table" }));
  }
  if (item) {
    parts.push(section("Advanced: your own CSS", [make("textarea", {
      className: "code", value: item.css, spellcheck: false, "aria-label": "CSS for this element", placeholder: "text-shadow: 0 0 2px #000;",
      oninput: (event) => { item.css = event.target.value; hooks.changed("css"); },
    }), hint("Any CSS, added after the settings above.")], { id: "css", open: Boolean(item.css) }));
  }
  return parts;
}

// Position, order and the like

const ALIGNS = [["left", "Left edges"], ["center", "Centres"], ["right", "Right edges"], ["top", "Tops"], ["middle", "Middles"], ["bottom", "Bottoms"]];

function layoutTab(item) {
  const mm = { step: 0.5, redraw: true };
  const name = input(item, "name", { placeholder: P.act.label(item), maxLength: 100 });
  name.addEventListener("change", () => P.act.layers());
  return [
    grid(amountField("Left", item, "x", "mm", mm), amountField("Top", item, "y", "mm", mm),
      amountField("Width", item, "w", "mm", { ...mm, min: 1 }), amountField("Height", item, "h", "mm", { ...mm, min: 0.2 }),
      amountField("Turn", item.style, "rotate", "°", { min: -360, max: 360, step: 1 })),
    heading("Line it up on the page"),
    make("div", { className: "choices wide", role: "group", "aria-label": "Line it up on the page" },
      ...ALIGNS.map(([way, title]) => button(icon(way), () => P.act.align(way, true), "", { title: `${title}: to the page`, "aria-label": `${title} to the page` }))),
    heading("Order"),
    make("div", { className: "actions" }, button("To the front", () => P.act.reorder(Infinity)), button("Forward", () => P.act.reorder(1)),
      button("Backward", () => P.act.reorder(-1)), button("To the back", () => P.act.reorder(-Infinity))),
    heading("Name and use"),
    grid(field("Name in the list", name),
      tick(item, "hidden", "Hidden: kept here, but left out of the report", () => { P.act.layers(); P.act.handles(); }),
      tick(item, "locked", "Locked: can't be moved by mistake", () => { P.act.layers(); P.act.handles(); })),
    make("div", { className: "actions" }, button("Copy", P.act.duplicate), button("Delete", P.act.remove, "danger-text")),
  ];
}

function rulesTab(item) {
  const source = () => sourceFor(item);
  return [heading("Show it only when"), grid(...conditionEditor(item, "show_if", source, { title: "Show when", empty: "Shown on every page. Add a condition to show it only for some values, such as when a figure is missing." })),
    ...rulesEditor(item, source)];
}

export const TABS = [["content", "Content"], ["data", "Data"], ["style", "Style"], ["rules", "Rules"], ["layout", "Layout"]];
const NO_DATA = ["contents", "image"];
let tab = "content";

export function elementPanel(item) {
  const tabs = TABS.filter(([name]) => !(name === "data" && NO_DATA.includes(item.type)));
  if (!tabs.some(([name]) => name === tab)) tab = "content";
  const bar = make("div", { className: "tabs", role: "tablist", "aria-label": "Settings" }, ...tabs.map(([name, text]) => button(text, () => { tab = name; hooks.panel(); }, "", {
    role: "tab", "aria-selected": String(tab === name), id: `tab-${name}`,
  })));
  let body;
  if (tab === "content") body = CONTENT[item.type](item);
  else if (tab === "data") body = [dataEditor(item, "data", { optional: P.isSnippet ? "What the snippet is given" : "None" }),
    hint(P.isSnippet ? "In a snippet, None means the rows it's given where it's used." : "With None, it uses the page's own rows, if the page is made for each value.")];
  else if (tab === "style") body = styleTab([item.style], item);
  else if (tab === "rules") body = rulesTab(item);
  else body = layoutTab(item);
  return [make("div", { className: "panel-head" }, make("strong", {}, P.act.label(item)), make("small", {}, P.act.typeName(item))), bar,
    make("div", { className: "tab-body", role: "tabpanel", "aria-labelledby": `tab-${tab}` }, ...body)];
}

export function showTab(name) { tab = name; }

export function manyPanel(items) {
  return [make("div", { className: "panel-head" }, make("strong", {}, `${items.length} chosen`), make("small", {}, "Shift-click to add or remove one")),
    heading("Line them up"),
    make("div", { className: "choices wide", role: "group", "aria-label": "Line them up" },
      ...ALIGNS.map(([way, title]) => button(icon(way), () => P.act.align(way, false), "", { title: `Line up the ${title.toLowerCase()}`, "aria-label": `Line up the ${title.toLowerCase()}` }))),
    make("div", { className: "actions" },
      button("Space evenly across", () => P.act.distribute("x"), "", { disabled: items.length < 3 }),
      button("Space evenly down", () => P.act.distribute("y"), "", { disabled: items.length < 3 }),
      button("Same width", () => P.act.same("w")), button("Same height", () => P.act.same("h"))),
    heading("Style them all"), ...styleTab(items.map((item) => item.style)),
    make("div", { className: "actions" }, button("Copy", P.act.duplicate), button("Delete", P.act.remove, "danger-text"))];
}

// The page itself, when nothing is chosen

export function pagePanel() {
  const { state, kind, isSnippet } = P;
  const parts = [make("div", { className: "panel-head" }, make("strong", {}, isSnippet ? "Snippet" : kind === "base" ? "Every page" : "Page"),
    make("small", {}, "Click something on the page to change it, or add something from the left."))];
  const basics = [];
  if (kind !== "base") {
    const box = input(state, "name", { maxLength: 100 });
    basics.push(field("Name", box));
    box.addEventListener("change", () => P.act.renamed());
    if (kind === "page") {
      basics.push(textEditor(state.body, "title", () => state.body.repeat?.data?.source || "", { single: true, label: "Title, if it isn't the name" }));
      basics.push(textEditor(state.body, "heading", () => state.body.repeat?.data?.source || "", { single: true, label: "Heading it goes under in the contents" }));
    }
  }
  if (isSnippet) {
    for (const [index, label] of ["Width", "Height"].entries()) basics.push(amountField(label, state.size, index, "mm", { min: 5, max: 420, redraw: true }));
  }
  if (kind === "base") parts.push(make("p", {}, "What you put here is behind every page of the report: a title, a logo, a footer or page numbers."));
  parts.push(grid(...basics));
  if (isSnippet) {
    parts.push(heading("Data to design with"), dataEditor(state.body, "sample", { optional: "None" }),
      hint("Only for this screen. Where the snippet is used, it's given that place's rows."));
  }
  if (kind === "page") {
    if (!state.use_code) parts.push(grid(tick(state.body, "plain", "Leave out what's on every page")));
    parts.push(heading("Make a page for each value"));
    const repeat = { data: state.body.repeat?.data ?? null };
    const after = () => {
      const first = columnsOf(repeat.data?.source).find((item) => !item.number)?.name ?? "";
      state.body.repeat = repeat.data ? { ...state.body.repeat, data: repeat.data, column: state.body.repeat?.column || first } : null;
    };
    parts.push(dataEditor(repeat, "data", { optional: "Just one page", after }));
    if (state.body.repeat) {
      parts.push(grid(field("A page for each", select(state.body.repeat, "column", namesOf(repeat.data.source))),
        tick(state.body.repeat, "mix", "Mix with the pages before, in the data's order")));
      parts.push(hint("+ Data → About the page → What this page is for gives each page's value, in text and filters."));
      if (P.choices.length) {
        const now = { show: P.show || P.choices[0] };
        parts.push(grid(field(`Showing (${P.choices.length} pages)`, select(now, "show", P.choices, { after: (value) => { P.act.showPage(value); } }))));
      }
    }
  }
  const view = P.act.view;
  parts.push(section("Grid", [grid(tick(view, "grid", "Show a grid", P.act.saveView), tick(view, "snap", "Snap to the grid", P.act.saveView),
    field("Grid size", select(view, "size", [[1, "1 mm"], [2, "2 mm"], [2.5, "2.5 mm"], [5, "5 mm"], [10, "10 mm"]], { number: true, after: P.act.saveView }), { all: false }),
    hint("Hold Alt while dragging to place things freely."))], { id: "grid", open: false }));
  if (P.root.dataset.report) parts.push(make("p", {}, make("a", { href: P.root.dataset.report }, "The report's font, colours and values")));
  return parts;
}
