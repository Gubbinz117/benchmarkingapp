// Data in text, without writing code. A value from the data is a token: a chip in the text that
// stands for a Jinja expression such as {{ row.value|number("0.0%") }}. Tokens are made and
// changed with menus, and anything the menus can't describe stays as code, untouched.

import { button, closePop, colourChooser, field, grid, hint, hooks, icon, make, popover, select, uid } from "./ui.js";

export const ctx = { columnsOf: () => [], values: [], isSnippet: false, hasRepeat: () => false, valuesUrl: "" };

export const FORMATS = [
  ["#,##0", "Whole number", "1,235"],
  ["#,##0.0", "1 decimal place", "1,234.6"],
  ["#,##0.00", "2 decimal places", "1,234.57"],
  ["#,##0.##", "Up to 2 decimal places", "1,234.5"],
  ["0", "No thousands separator", "1235"],
  ['0.0"%"', "Already a percentage", "12.3%"],
  ["0%", "Fraction as a percentage", "0.123 → 12%"],
  ["0.0%", "Fraction as a percentage, 1 decimal", "0.123 → 12.3%"],
  ["£#,##0", "Pounds", "£1,235"],
  ["£#,##0.00", "Pounds and pence", "£1,234.57"],
  ['#,##0.0 "pp"', "Percentage points", "1.2 pp"],
];
export const SUMMARIES = [
  ["mean", "Average"], ["median", "Median"], ["sum", "Total"], ["min", "Lowest"], ["max", "Highest"],
  ["count", "Number of rows with a value"], ["distinct", "Number of different values"],
  ["first", "First value"], ["last", "Last value"],
];
export const CALCS = [["-", "minus"], ["+", "plus"], ["*", "times"], ["/", "divided by"], ["% of", "as a share of"], ["% change", "change from"]];
export const CASES = [["", "As it is"], ["upper", "CAPITALS"], ["lower", "lower case"], ["title", "Title Case"]];
const PAGE = {
  each: "What this page is for", page_number: "Page number", page_count: "Number of pages",
  page_title: "Page title", page_name: "Page name", "report.name": "Report name",
};
export const OPS = [
  ["is", "is"], ["is not", "is not"], [">", "is more than"], [">=", "is at least"], ["<", "is less than"],
  ["<=", "is at most"], ["contains", "contains"], ["starts", "starts with"], ["blank", "is blank"], ["filled", "has a value"],
];
export const NO_RIGHT = ["blank", "filled"];

// Writing and reading expressions

const NAME = /^[A-Za-z]\w*$/;
const KEYWORDS = new Set(["and", "or", "not", "in", "is", "if", "else", "true", "false", "none", "True", "False", "None"]);
export const ref = (name, row = "row") => (NAME.test(name) && !KEYWORDS.has(name) && !name.startsWith("_") ? `${row}.${name}` : `${row}[${JSON.stringify(name)}]`);

export function build(token) {
  let source;
  switch (token.kind) {
    case "column": source = ref(token.column, token.row || "row"); break;
    case "summary": source = `summary(rows, ${JSON.stringify(token.column)}, ${JSON.stringify(token.how)})`; break;
    case "calc": {
      const right = token.number ? String(Number(token.right) || 0) : ref(token.right);
      source = `calc(${ref(token.column)}, ${JSON.stringify(token.op)}, ${right})`;
      break;
    }
    case "value": source = ref(token.name, "vars"); break;
    case "page": source = token.what; break;
    default: return token.code || "";
  }
  if (token.format) source += `|number(${token.format.startsWith("@") ? ref(token.format.slice(1)) : JSON.stringify(token.format)})`;
  if (token.case) source += `|${token.case}`;
  if (token.blank) source += `|blank(${JSON.stringify(token.blank)})`;
  return source;
}

// A small reader for the expressions build() writes.
function reader(text) {
  let at = 0;
  const space = () => { while (/\s/.test(text[at] ?? "")) at += 1; };
  const take = (pattern) => {
    space();
    const found = pattern.exec(text.slice(at));
    if (!found || found.index) return null;
    at += found[0].length;
    return found[0];
  };
  const string = () => { const found = take(/^"(?:[^"\\]|\\.)*"/); return found === null ? null : JSON.parse(found); };
  const reference = (rows = ["row", "last"]) => {
    const start = at, base = take(/^[A-Za-z_]\w*/);
    if (!base || !rows.includes(base)) { at = start; return null; }
    if (take(/^\./)) { const name = take(/^[A-Za-z_]\w*/); if (name) return { row: base, name }; }
    else if (take(/^\[/)) { const name = string(); if (name !== null && take(/^\]/)) return { row: base, name }; }
    at = start;
    return null;
  };
  return { take, string, reference, done: () => { space(); return at >= text.length; }, get at() { return at; }, set at(value) { at = value; } };
}

export function parse(code) {
  const text = code.trim(), read = reader(text);
  let token = null;
  const column = read.reference();
  if (column) token = { kind: "column", column: column.name, row: column.row };
  else if (read.take(/^summary\(/)) {
    if (read.take(/^rows/) && read.take(/^,/)) {
      const name = read.string();
      if (name !== null && read.take(/^,/)) {
        const how = read.string();
        if (how !== null && read.take(/^\)/)) token = { kind: "summary", column: name, how };
      }
    }
  } else if (read.take(/^calc\(/)) {
    const left = read.reference(["row"]);
    if (left && read.take(/^,/)) {
      const op = read.string();
      if (op !== null && read.take(/^,/)) {
        const right = read.reference(["row"]), amount = right ? null : read.take(/^-?\d+(?:\.\d+)?/);
        if ((right || amount !== null) && read.take(/^\)/)) {
          token = { kind: "calc", column: left.name, op, right: right ? right.name : amount, number: !right };
        }
      }
    }
  } else {
    const value = read.reference(["vars"]);
    if (value) token = { kind: "value", name: value.name };
    else {
      const what = read.take(/^(report\.name|each|page_number|page_count|page_title|page_name)\b/);
      if (what) token = { kind: "page", what };
    }
  }
  if (!token) return { kind: "code", code: text };
  while (read.take(/^\|/)) {
    const name = read.take(/^\w+/);
    if (name === "number" && read.take(/^\(/)) {
      const pattern = read.string();
      if (pattern !== null) token.format = pattern;
      else {
        const from = read.reference(["row"]);
        if (!from) return { kind: "code", code: text };
        token.format = `@${from.name}`;
      }
      if (!read.take(/^\)/)) return { kind: "code", code: text };
    } else if (["upper", "lower", "title"].includes(name) && !token.case) token.case = name;
    else if (name === "blank" && read.take(/^\(/)) {
      token.blank = read.string() ?? "";
      if (!read.take(/^\)/)) return { kind: "code", code: text };
    } else return { kind: "code", code: text };
  }
  return read.done() ? token : { kind: "code", code: text };
}

export function describe(token) {
  const format = token.format ? ` · ${token.format.startsWith("@") ? `format from ${token.format.slice(1)}` : (FORMATS.find((item) => item[0] === token.format)?.[2] ?? token.format)}` : "";
  switch (token.kind) {
    case "column": return `${token.column}${token.row === "last" ? " (last row)" : ""}${format}`;
    case "summary": return `${SUMMARIES.find((item) => item[0] === token.how)?.[1] ?? token.how} of ${token.column}${format}`;
    case "calc": return `${token.column} ${CALCS.find((item) => item[0] === token.op)?.[1] ?? token.op} ${token.right}${format}`;
    case "value": return token.name;
    case "page": return PAGE[token.what] ?? token.what;
    default: return token.code.length > 40 ? `${token.code.slice(0, 38)}…` : token.code;
  }
}

// Splitting text into its plain parts and its Jinja parts
export const PARTS = /(\{\{[\s\S]*?\}\}|\{%[\s\S]*?%\}|\{#[\s\S]*?#\})/;

// The menu that makes or changes a token

const quietSelect = (object, key, options, more = {}) => select(object, key, options, { ...more, quiet: true });

export function tokenMenu(anchor, source, now, done, { remove = null } = {}) {
  const columns = ctx.columnsOf(source);
  const token = now ? structuredClone(now) : {
    kind: columns.length ? "column" : ctx.values.length ? "value" : "page", column: columns[0]?.name ?? "", row: "row",
    name: ctx.values[0] ?? "", what: ctx.isSnippet ? "page_number" : "each", how: "mean",
  };
  const body = make("div", { className: "token-menu" });
  const isNumber = (name) => columns.find((item) => item.name === name)?.number;
  const draw = () => {
    const kinds = [];
    if (columns.length) kinds.push(["column", "A value from the data"], ["summary", "A summary of several rows"], ["calc", "A calculation"]);
    if (ctx.values.length) kinds.push(["value", "A report value"]);
    kinds.push(["page", "About the page"]);
    if (token.kind === "code") kinds.push(["code", "Code"]);
    const parts = [field("Show", quietSelect(token, "kind", kinds, {
      after: (kind) => {
        if (["column", "summary", "calc"].includes(kind)) token.column ||= columns.find((item) => kind === "column" || item.number)?.name ?? "";
        if (kind === "summary") token.how ||= "mean";
        if (kind === "calc") Object.assign(token, { op: token.op || "-", right: token.right || columns.find((item) => item.number)?.name || "", number: false });
        if (kind === "value") token.name ||= ctx.values[0];
        if (kind === "page") token.what ||= ctx.isSnippet ? "page_number" : "each";
        if (kind !== "column" && kind !== "summary" && kind !== "calc") delete token.format;
        draw();
      },
    }))];
    const names = columns.map((item) => item.name);
    const numbers = columns.filter((item) => item.number).map((item) => item.name);
    if (token.kind === "column") {
      parts.push(field("Column", quietSelect(token, "column", names, { after: (name) => { if (!isNumber(name)) delete token.format; draw(); } })));
      parts.push(field("From", quietSelect(token, "row", [["row", "The first row"], ["last", "The last row"]]), { all: false }));
    } else if (token.kind === "summary") {
      parts.push(field("Summary", quietSelect(token, "how", SUMMARIES, { after: draw }), { all: false }));
      parts.push(field("Of", quietSelect(token, "column", ["count", "distinct", "first", "last"].includes(token.how) ? names : numbers), { all: false }));
    } else if (token.kind === "calc") {
      parts.push(field("Column", quietSelect(token, "column", numbers), { all: false }));
      parts.push(field("Calculation", quietSelect(token, "op", CALCS), { all: false }));
      const kind = { which: token.number ? "number" : "column" };
      parts.push(field("With", quietSelect(kind, "which", [["column", "Another column"], ["number", "A number"]], { after: (which) => { token.number = which === "number"; token.right = token.number ? "1" : numbers[0] ?? ""; draw(); } }), { all: false }));
      if (token.number) {
        parts.push(field("Number", make("input", { type: "number", value: token.right, oninput: (event) => { token.right = event.target.value; } }), { all: false }));
      } else parts.push(field("Column", quietSelect(token, "right", numbers), { all: false }));
      parts.push(hint("A share and a change are fractions: show them as a percentage with a % format."));
    } else if (token.kind === "value") {
      parts.push(field("Value", quietSelect(token, "name", ctx.values)));
    } else if (token.kind === "page") {
      parts.push(field("What", quietSelect(token, "what", Object.entries(PAGE).filter(([what]) => !(ctx.isSnippet && what === "each")))));
    } else {
      const box = make("textarea", { className: "code", value: token.code, spellcheck: false, oninput: (event) => { token.code = event.target.value; } });
      parts.push(field("Jinja expression", box), hint("Advanced: anything Jinja allows, without the {{ }}."));
    }
    const numeric = token.kind === "summary" ? !["first", "last", "distinct", "count"].includes(token.how) || ["count", "distinct"].includes(token.how) || isNumber(token.column)
      : token.kind === "calc" || (token.kind === "column" && isNumber(token.column));
    if (numeric) parts.push(formatField(token, "format", source, "Number format", true));
    if (token.kind !== "code") {
      if (!numeric) parts.push(field("Letters", quietSelect(token, "case", CASES), { all: false }));
      parts.push(field("When it's blank, show", make("input", { value: token.blank ?? "", placeholder: "Nothing", oninput: (event) => { token.blank = event.target.value; } }), { all: false }));
    }
    body.replaceChildren(grid(...parts), make("div", { className: "actions" },
      button(now ? "Done" : "Insert", () => { closePop(); done(token); }, "primary"),
      remove ? button("Remove", () => { closePop(); remove(); }, "subtle") : null));
  };
  popover(anchor, body);
  draw();
}

// Number formats: the usual ones by name, any other as a pattern, or one from a column.
export function formatField(object, key, source, label = "Number format", quiet = false) {
  const now = object[key] ?? "";
  const known = FORMATS.some((item) => item[0] === now);
  const columns = ctx.columnsOf(source).filter((item) => !item.number).map((item) => [`@${item.name}`, `From the column ${item.name}`]);
  const state = { pick: now === "" ? "" : known || now.startsWith("@") ? now : "custom" };
  const custom = make("input", {
    value: known || now.startsWith("@") ? "" : now, placeholder: '#,##0.0 "days"', className: "code",
    oninput: (event) => { object[key] = event.target.value; if (!quiet) hooks.changed(key); },
  });
  custom.hidden = state.pick !== "custom";
  const options = [["", "As it is"], ...FORMATS.map(([value, name, example]) => [value, `${name} · ${example}`])];
  const box = select(state, "pick", [...options, ["custom", "Your own pattern…"], ...(columns.length ? [{ group: "From the data", options: columns }] : [])], {
    quiet,
    after: (pick) => {
      custom.hidden = pick !== "custom";
      object[key] = pick === "custom" ? custom.value || "#,##0.##" : pick;
      if (pick === "custom") { custom.value = object[key]; custom.focus(); }
    },
  });
  return field(label, box, { around: make("div", { className: "stack" }, box, custom), hint: state.pick === "custom" ? 'As in Excel: 0 and # are digits, text goes in quotes, % multiplies by 100.' : "" });
}

// Values of a column, to pick from, fetched once.
const known = new Map();
export async function valuesOf(source, column) {
  const key = `${source}\n${column}`;
  if (!known.has(key)) {
    known.set(key, fetch(`${ctx.valuesUrl}?${new URLSearchParams({ source, column })}`)
      .then((answer) => (answer.ok ? answer.json() : { values: [] })).then((found) => found.values).catch(() => []));
  }
  return known.get(key);
}

// The text editor: plain text with tokens as chips, and for text boxes simple formatting.

function escapeText(text) {
  return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function chip(code) {
  const block = code.startsWith("{%") || code.startsWith("{#");
  const token = block ? { kind: "code", code } : parse(code.slice(2, -2));
  const node = make("span", { className: `token${token.kind === "code" ? " code" : ""}`, contentEditable: "false", tabIndex: 0, title: block ? code : `{{ ${build(token)} }}` }, block ? code : describe(token));
  node.dataset.code = block ? code : `{{ ${build(token)} }}`;
  return node;
}

const FORMATTING = { B: "b", STRONG: "b", I: "i", EM: "i", U: "u", S: "s", STRIKE: "s", SUB: "sub", SUP: "sup", UL: "ul", OL: "ol", LI: "li" };

// What the editor holds, as the design stores it: { text, rich }.
function serialise(root, single) {
  let rich = false;
  const walk = (node, first) => {
    let out = "";
    for (const [index, child] of [...node.childNodes].entries()) {
      if (child.nodeType === Node.TEXT_NODE) out += escapeText(child.textContent.replace(/\u00a0/g, " "));
      else if (child.nodeType !== Node.ELEMENT_NODE) continue;
      else if (child.classList.contains("token")) out += child.dataset.code;
      else if (child.tagName === "BR") out += single ? " " : "\n";
      else if (["DIV", "P"].includes(child.tagName) && !child.closest("li")) {
        const inner = walk(child, false);
        out += (index || !first ? "\n" : "") + (inner === "\n" ? "" : inner);
      } else {
        const inner = walk(child, false);
        let tag = FORMATTING[child.tagName];
        const style = [];
        if (child.style?.color) style.push(`color: ${child.style.color}`);
        if (child.style?.backgroundColor) style.push(`background-color: ${child.style.backgroundColor}`);
        if (child.tagName === "FONT" && child.getAttribute("color")) style.push(`color: ${child.getAttribute("color")}`);
        if (child.style?.fontWeight && Number(child.style.fontWeight) >= 600) tag = tag || "b";
        if (child.style?.fontStyle === "italic") tag = tag || "i";
        if (single) { out += inner; continue; }
        const href = child.tagName === "A" ? child.getAttribute("href") || "" : "";
        if (/^(https?:\/\/|mailto:)/.test(href)) { rich = true; out += `<a href="${href.replace(/"/g, "&quot;")}">${inner}</a>`; continue; }
        if (style.length) { rich = true; out += `<span style="${style.join("; ")}">${tag ? `<${tag}>${inner}</${tag}>` : inner}</span>`; }
        else if (tag) { rich = true; out += `<${tag}>${inner}</${tag}>`; }
        else out += inner;
      }
    }
    return out;
  };
  let text = walk(root, true).replace(/^\n/, "");
  if (rich) text = text.replace(/\n/g, "<br>");
  else text = text.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&");
  return { text, rich };
}

function fill(root, text, rich) {
  root.replaceChildren();
  const parts = text.split(PARTS);
  if (rich) {
    // Build it as HTML with placeholders, so tags around tokens stay whole.
    const holders = [];
    const html = parts.map((part, index) => (index % 2 ? `<span data-holder="${holders.push(part) - 1}"></span>` : part)).join("");
    const parsed = new DOMParser().parseFromString(`<div>${html}</div>`, "text/html").body.firstChild;
    for (const holder of parsed.querySelectorAll("[data-holder]")) holder.replaceWith(chip(holders[Number(holder.dataset.holder)]));
    for (const bad of parsed.querySelectorAll("script, style, iframe, img, a")) bad.replaceWith(...bad.childNodes);
    root.append(...parsed.childNodes);
  } else {
    parts.forEach((part, index) => {
      if (index % 2) root.append(chip(part));
      else {
        part.split("\n").forEach((line, number) => {
          if (number) root.append(make("br"));
          if (line) root.append(document.createTextNode(line));
        });
      }
    });
  }
  if (root.lastChild?.nodeName === "BR") root.append(make("br"));
}

// object[key] is the text; object.rich says whether it has formatting (text boxes only).
export function textEditor(object, key, source, { single = false, formatting = false, placeholder = "", label = "Text", onchange = null } = {}) {
  const box = make("div", {
    className: `editor${single ? " single" : ""}`, contentEditable: "true", role: "textbox", "aria-multiline": String(!single),
    "aria-label": label, spellcheck: true, "data-placeholder": placeholder, id: uid("t"),
  });
  fill(box, object[key] ?? "", formatting && object.rich);
  const save = () => {
    const found = serialise(box, single || !formatting);
    if (found.text === object[key] && (!formatting || found.rich === Boolean(object.rich))) return;
    object[key] = found.text;
    if (formatting) object.rich = found.rich;
    box.classList.toggle("blank", !box.textContent && !box.querySelector(".token"));
    hooks.changed(`${key}-text`);
    onchange?.();
  };
  box.classList.toggle("blank", !box.textContent && !box.querySelector(".token"));
  box.addEventListener("input", save);
  box.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && single) event.preventDefault();
    if (event.key === "Enter" && !single && !event.shiftKey) { event.preventDefault(); document.execCommand("insertLineBreak"); }
    if ((event.ctrlKey || event.metaKey) && formatting && ["b", "i", "u"].includes(event.key.toLowerCase())) {
      event.preventDefault();
      document.execCommand({ b: "bold", i: "italic", u: "underline" }[event.key.toLowerCase()]);
      save();
    }
  });
  box.addEventListener("paste", (event) => {
    event.preventDefault();
    const words = event.clipboardData.getData("text/plain");
    document.execCommand("insertText", false, single ? words.replace(/\s*\n\s*/g, " ") : words);
  });
  let caret = null;
  const remember = () => {
    const chosen = window.getSelection();
    if (chosen.rangeCount && box.contains(chosen.anchorNode)) caret = chosen.getRangeAt(0).cloneRange();
  };
  document.addEventListener("selectionchange", remember);
  const gone = new MutationObserver(() => { if (!box.isConnected) { document.removeEventListener("selectionchange", remember); gone.disconnect(); } });
  setTimeout(() => gone.observe(document.body, { childList: true, subtree: true }), 0);
  const put = (node) => {
    box.focus();
    const range = caret && box.contains(caret.startContainer) ? caret : (() => { const end = document.createRange(); end.selectNodeContents(box); end.collapse(false); return end; })();
    range.deleteContents();
    range.insertNode(node);
    range.setStartAfter(node);
    range.collapse(true);
    const chosen = window.getSelection();
    chosen.removeAllRanges();
    chosen.addRange(range);
    save();
  };
  const insertToken = (anchor) => tokenMenu(anchor, source(), null, (token) => put(chip(`{{ ${build(token)} }}`)));
  box.addEventListener("click", (event) => {
    const node = event.target.closest(".token");
    if (!node) return;
    const block = !node.dataset.code.startsWith("{{");
    const token = block ? { kind: "code", code: node.dataset.code } : parse(node.dataset.code.slice(2, -2));
    tokenMenu(node, source(), token, (changed) => {
      const code = changed.kind === "code" && block ? changed.code : `{{ ${build(changed)} }}`;
      node.replaceWith(chip(code));
      save();
    }, { remove: () => { node.remove(); save(); } });
  });
  box.addEventListener("keydown", (event) => {
    if (event.target.classList?.contains("token") && (event.key === "Enter" || event.key === " ")) { event.preventDefault(); event.target.click(); }
  });
  const tools = [button("+ Data", (event) => insertToken(event.currentTarget), "insert", { title: "Insert a value from the data, a report value or a page number", "data-keeps-pop": "" })];
  if (formatting) {
    const format = (command, text, title, value) => button(text, () => { box.focus(); if (caret) { const chosen = window.getSelection(); chosen.removeAllRanges(); chosen.addRange(caret); } document.execCommand("styleWithCSS", false, command === "foreColor" || command === "hiliteColor"); document.execCommand(command, false, value); save(); }, "toggle", { title, "aria-label": title });
    const colourButton = button("A", (event) => {
      const anchor = event.currentTarget;
      popover(anchor, ...colourChooser("", (value) => {
        box.focus();
        if (caret) { const chosen = window.getSelection(); chosen.removeAllRanges(); chosen.addRange(caret); }
        document.execCommand("styleWithCSS", false, true);
        document.execCommand("foreColor", false, value || "#242424");
        save();
      }, { none: false }));
    }, "toggle colour-a", { title: "Colour of the chosen words", "aria-label": "Colour of the chosen words", "data-keeps-pop": "" });
    const link = button(icon("link"), () => {
      const address = window.prompt("Link to (a web address starting https://, or mailto:)", "https://");
      if (!address || !/^(https?:\/\/|mailto:)\S+$/.test(address)) return;
      box.focus();
      if (caret) { const chosen = window.getSelection(); chosen.removeAllRanges(); chosen.addRange(caret); }
      document.execCommand("createLink", false, address);
      save();
    }, "toggle", { title: "Link the chosen words to a web page", "aria-label": "Link" });
    tools.unshift(format("bold", "B", "Bold (Ctrl+B)"), format("italic", "I", "Italic (Ctrl+I)"), format("underline", "U", "Underline (Ctrl+U)"),
      format("strikeThrough", "S", "Crossed out"), format("superscript", "x²", "Raised"), colourButton,
      format("insertUnorderedList", "•", "Bullet points"), format("insertOrderedList", "1.", "Numbered list"), link,
      format("removeFormat", "⌫", "Plain: remove formatting from the chosen words"));
  }
  const toolbar = make("div", { className: "editor-tools", role: "toolbar", "aria-label": `${label}: formatting and data` }, ...tools);
  toolbar.addEventListener("mousedown", (event) => { if (event.target.closest("button")) event.preventDefault(); });
  const around = make("div", { className: `editor-wrap${single ? " single" : ""}` }, ...(single ? [box, toolbar] : [toolbar, box]));
  around.focusEditor = () => { box.focus(); const end = document.createRange(); end.selectNodeContents(box); end.collapse(false); const chosen = window.getSelection(); chosen.removeAllRanges(); chosen.addRange(end); };
  return field(label, box, { around });
}

// Pick from a column's values, for filters and conditions.
export function valuePicks(source, column, choose) {
  const list = make("div", { className: "value-list" }, make("small", {}, "Loading values…"));
  valuesOf(source, column).then((found) => {
    const search = make("input", { type: "search", placeholder: `Find a value of ${column}`, "aria-label": `Find a value of ${column}` });
    const shown = make("div", { className: "values" });
    const draw = () => {
      const wanted = search.value.toLowerCase();
      shown.replaceChildren(...found.filter((value) => String(value ?? "").toLowerCase().includes(wanted)).slice(0, 200)
        .map((value) => button(value === null || value === "" ? "(blank)" : String(value), () => { choose(value === null ? "" : String(value)); closePop(); }, "subtle")));
    };
    search.addEventListener("input", draw);
    draw();
    list.replaceChildren(search, shown, found.length >= 500 ? make("small", {}, "Only the first 500 values are listed.") : null);
  });
  return list;
}

// A value to compare with: typed, the page's own value, a report value or a value from the data.
export function valueEditor(object, key, source, { column = "", label = "Value", allowColumns = true, several = false } = {}) {
  const current = () => (typeof column === "function" ? column() : column);
  const editor = textEditor(object, key, source, {
    single: true, label, placeholder: several ? "Type values, separated by ;" : "Type a value",
  });
  const pick = current() && source() ? button("Pick ▾", (event) => {
    popover(event.currentTarget, valuePicks(source(), current(), (value) => {
      object[key] = several && object[key] ? `${object[key]}; ${value}` : value;
      hooks.changed(key);
      hooks.panel();
    }));
  }, "subtle pick", { "data-keeps-pop": "", title: `Choose from the values of ${current()}` }) : null;
  if (pick) editor.querySelector(".editor-tools").append(pick);
  if (!allowColumns) editor.dataset.noColumns = "";
  return editor;
}

// Which things a condition can look at: columns, the page's value and report values.
export function subjects(source) {
  const columns = ctx.columnsOf(source).map((item) => [`{{ ${ref(item.name)} }}`, item.name]);
  const others = [];
  if (!ctx.isSnippet && ctx.hasRepeat()) others.push(["{{ each }}", PAGE.each]);
  others.push(...ctx.values.map((name) => [`{{ ${ref(name, "vars")} }}`, `Report value: ${name}`]));
  others.push(["{{ page_number }}", PAGE.page_number]);
  return [{ group: "Columns", options: columns }, { group: "Other", options: others }];
}

export function columnOf(left) {
  const found = parse(left.replace(/^\s*\{\{|\}\}\s*$/g, ""));
  return found.kind === "column" ? found.column : "";
}

// "Show only when..." and the like: tests on the data, all of them or any of them.
export function conditionEditor(holder, key, source, { title = "Only when", empty = "Always" } = {}) {
  const condition = holder[key];
  const redo = () => { hooks.changed(); hooks.panel(); };
  const parts = [];
  if (!condition) {
    parts.push(make("div", { className: "actions all" }, button(`Add a condition`, () => {
      const first = ctx.columnsOf(source())[0]?.name;
      holder[key] = { all: true, tests: [{ left: first ? `{{ ${ref(first)} }}` : "{{ page_number }}", op: "is", right: "" }] };
      redo();
    })), hint(empty));
    return parts;
  }
  if (condition.tests.length > 1) {
    const mode = { all: condition.all ? "all" : "any" };
    parts.push(field("Needs", select(mode, "all", [["all", "All of these"], ["any", "Any of these"]], { after: (value) => { condition.all = value === "all"; } })));
  }
  for (const [index, test] of condition.tests.entries()) {
    const options = subjects(source());
    const known = options.some((group) => group.options.some(([value]) => value === test.left));
    const left = known ? field("What", select(test, "left", options, { after: hooks.panel }), { all: false })
      : textEditor(test, "left", source, { single: true, label: "What" });
    const op = field("Test", select(test, "op", OPS, { after: hooks.panel }), { all: false });
    const right = NO_RIGHT.includes(test.op) ? null
      : valueEditor(test, "right", source, { column: columnOf(test.left), label: "Value", several: ["is", "is not"].includes(test.op) });
    parts.push(make("div", { className: "part all" },
      make("div", { className: "line" }, make("span", {}, index ? (condition.all ? "And" : "Or") : title),
        button("Remove", () => { condition.tests.splice(index, 1); if (!condition.tests.length) holder[key] = null; redo(); }, "subtle")),
      grid(left, op, right)));
  }
  parts.push(make("div", { className: "actions all" }, button("Add another test", () => { condition.tests.push({ ...condition.tests.at(-1), right: "" }); redo(); })));
  return parts;
}
