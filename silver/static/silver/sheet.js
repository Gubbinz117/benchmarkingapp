// Indicator properties edited in place. Cells save themselves.
const root = document.getElementById("sheet");
const bar = document.getElementById("bar");
const columns = JSON.parse(document.getElementById("sheet-columns")?.textContent ?? "{}");
const token = document.querySelector("[name=csrfmiddlewaretoken]")?.value;
const CELL = "[data-name]";
const ALIKE = ["aim", "suggest", "number", "format"]; // worth giving to several indicators
let editor = null;
let queue = Promise.resolve();
let unsaved = 0;

const make = (tag, values = {}) => Object.assign(document.createElement(tag), values);
const codeOf = (cell) => cell.closest("[data-code]").dataset.code;
const key = (code, name) => `${code}\n${name}`;
const visible = () => [...root.querySelectorAll("tr")].filter((row) => !row.hidden && row.querySelector(CELL));
const cellsOf = (row) => [...row.querySelectorAll(CELL)];

// Only one cell is a tab stop; the arrow keys move between them.
function focusCell(cell) {
  if (!cell) return;
  root.querySelector(`${CELL}[tabindex="0"]`)?.setAttribute("tabindex", "-1");
  cell.tabIndex = 0;
  cell.focus();
}

function beside(cell, down, across) {
  const rows = visible();
  const row = rows.indexOf(cell.closest("tr"));
  const place = cellsOf(rows[row]).indexOf(cell) + across;
  const width = cellsOf(rows[row]).length;
  if (place < 0 || place >= width) {
    const next = rows[row + Math.sign(across)];
    return next && cellsOf(next).at(across > 0 ? 0 : -1);
  }
  return rows[row + down] && cellsOf(rows[row + down])[place];
}

function say(text, problem = false, buttons = []) {
  bar.className = problem ? "problem" : "";
  bar.replaceChildren(make("span", { textContent: text }), ...buttons);
}

function action(label, run) {
  const item = make("button", { type: "button", textContent: label });
  item.addEventListener("click", run);
  return item;
}

function show(cell, result) {
  cell.firstElementChild.textContent = result.text;
  cell.dataset.value = result.value;
  cell.classList.toggle("edited", result.edited);
  if (result.edited) cell.dataset.source = result.source; else delete cell.dataset.source;
  if (result.name === "service_area" && cell.parentElement.dataset.area !== undefined) {
    cell.parentElement.dataset.area = result.value;
  }
}

// changes: [{code, name, value}]. A value of null goes back to the source.
function save(changes, done) {
  const big = changes.length > 1;
  unsaved += big;
  say(changes.length > 1 ? `Saving ${changes.length} cells…` : "Saving…");
  const result = queue.then(() => send(changes, done)).finally(() => { unsaved -= big; });
  queue = result.catch(() => {});
  return result;
}

async function send(changes, done) {
  const body = JSON.stringify(changes);
  let answer;
  try {
    const response = await fetch(root.dataset.save, {
      method: "POST",
      headers: { "X-CSRFToken": token, "Content-Type": "application/json" },
      body,
      keepalive: body.length < 60000, // finishes even if you leave the page
    });
    if (!(response.headers.get("Content-Type") ?? "").includes("json")) throw new Error();
    answer = await response.json();
  } catch {
    answer = { error: "The app didn't answer. Check that you're still signed in, then try again." };
  }
  if (answer.error) {
    say(`Not saved. ${answer.error}`, true);
    return answer.error;
  }
  const places = new Map([...root.querySelectorAll(CELL)].map((cell) => [key(codeOf(cell), cell.dataset.name), cell]));
  for (const result of answer.cells) {
    const cell = places.get(key(result.code, result.name));
    if (cell) show(cell, result);
  }
  for (const [code, row] of Object.entries(answer.rows)) {
    const line = [...root.querySelectorAll("tr[data-code]")].find((item) => item.dataset.code === code);
    if (line) line.dataset.groups = `${row.edited ? "edited " : ""}${row.problem ? "problem" : ""}`;
    const note = (line ?? document).querySelector("[data-problem]");
    note.textContent = row.problem;
    note.hidden = !row.problem;
  }
  const undo = action("Undo", () => save(answer.undo, () => say("Undone.")));
  if (done) done(undo);
  else say(changes.length > 1 ? `Saved ${changes.length} cells.` : "Saved.", false, [undo]);
  return "";
}

// After one cell changes, offer the same value to every indicator shown.
function offer(change) {
  return (undo) => {
    const others = visible().filter((row) => row.dataset.code && row.dataset.code !== change.code);
    const useful = others.length && change.value !== null && ALIKE.includes(columns[change.name].kind);
    const all = others.map((row) => ({ ...change, code: row.dataset.code }));
    say("Saved.", false, useful
      ? [action(`Use for the other ${others.length} shown`, () => save(all)), undo]
      : [undo]);
  };
}

async function commit(cell, value, shown) {
  const change = { code: codeOf(cell), name: cell.dataset.name, value };
  const before = cell.firstElementChild.textContent;
  cell.firstElementChild.textContent = shown;
  const error = await save([change], offer(change));
  if (!error) return;
  cell.firstElementChild.textContent = before;
  if (!editor) open(cell, value, error);
}

function close(keep, focus = true) {
  if (!editor) return;
  const { cell, box, input } = editor;
  const column = columns[cell.dataset.name];
  editor = null;
  box.remove();
  cell.classList.remove("open");
  if (focus) focusCell(cell);
  if (keep && input.value !== cell.dataset.value) {
    const shown = column.kind === "aim" ? input.selectedOptions[0].textContent : input.value;
    commit(cell, input.value, shown);
  }
}

function open(cell, typed, problem = "") {
  close(true, false);
  const column = columns[cell.dataset.name];
  const label = column.label;
  let input;
  if (column.kind === "aim") {
    input = make("select");
    if (!cell.dataset.value) input.append(new Option("Choose…", ""));
    for (const [value, text] of column.options) input.append(new Option(text, value));
  } else if (column.kind === "long") {
    input = make("textarea", { rows: 6 });
  } else {
    input = make("input", { autocomplete: "off" });
    if (column.kind === "number") input.inputMode = "decimal";
  }
  input.setAttribute("aria-label", label);
  input.value = typed ?? cell.dataset.value;
  const box = make("div", { className: `editor ${column.kind}` });
  box.append(input);
  if (column.kind === "suggest") {
    const list = make("datalist", { id: "sheet-options" });
    list.append(...column.options.map((text) => new Option(text, text)));
    input.setAttribute("list", list.id);
    box.append(list);
  }
  if (problem) box.append(make("small", { className: "error", textContent: problem }));
  if (column.help) box.append(make("small", { textContent: column.help }));
  if (cell.classList.contains("edited")) {
    const back = action(`Go back to the source: ${cell.dataset.source || "(empty)"}`, () => {
      close(false);
      commit(cell, null, cell.dataset.source);
    });
    back.className = "link";
    box.append(back);
  }
  editor = { cell, box, input };
  cell.classList.add("open");
  cell.append(box);
  const edge = (cell.closest(".sheet") ?? document.documentElement).getBoundingClientRect().right;
  if (box.getBoundingClientRect().right > edge) box.classList.add("left");
  input.focus();
  if (column.kind === "aim") {
    input.addEventListener("change", () => close(true));
    try { input.showPicker(); } catch { /* the list can still be opened by hand */ }
  } else if (typed === undefined) {
    input.select();
  }
}

// Spreadsheets copy cells as lines of tab-separated text, with quotes around awkward ones.
function readBlock(text) {
  const rows = [[""]];
  let quoted = false;
  text = text.replace(/\r\n?/g, "\n").replace(/\n$/, "");
  for (let i = 0; i < text.length; i += 1) {
    const row = rows.at(-1);
    const letter = text[i];
    if (quoted) {
      if (letter !== '"') row[row.length - 1] += letter;
      else if (text[i + 1] === '"') { row[row.length - 1] += '"'; i += 1; }
      else quoted = false;
    } else if (letter === '"' && row.at(-1) === "") quoted = true;
    else if (letter === "\t") row.push("");
    else if (letter === "\n") rows.push([""]);
    else row[row.length - 1] += letter;
  }
  return rows;
}

function paste(cell, block) {
  const rows = visible();
  const top = rows.indexOf(cell.closest("tr"));
  const left = cellsOf(rows[top]).indexOf(cell);
  const changes = [];
  block.forEach((values, down) => {
    const cells = rows[top + down] ? cellsOf(rows[top + down]) : [];
    values.forEach((value, across) => {
      const target = cells[left + across];
      if (target) changes.push({ code: codeOf(target), name: target.dataset.name, value });
    });
  });
  if (changes.length === 1) commit(cell, changes[0].value, changes[0].value);
  else save(changes);
}

if (root) {
  for (const cell of root.querySelectorAll(CELL)) cell.tabIndex = -1;
  root.querySelector(CELL)?.setAttribute("tabindex", "0");

  root.addEventListener("click", (event) => {
    const cell = event.target.closest(CELL);
    if (cell && !event.target.closest(".editor")) open(cell);
  });
  root.addEventListener("focusout", (event) => {
    if (editor && document.hasFocus() && !editor.box.contains(event.relatedTarget)) close(true, false);
  });
  root.addEventListener("paste", (event) => {
    const cell = event.target.closest(CELL);
    if (!cell) return;
    const text = event.clipboardData.getData("text/plain");
    const block = readBlock(text);
    const single = block.length === 1 && block[0].length === 1;
    if (editor && (single || columns[cell.dataset.name].kind === "long")) return;
    event.preventDefault();
    close(false);
    paste(cell, block);
  });
  root.addEventListener("copy", (event) => {
    if (editor || !event.target.matches?.(CELL) || !getSelection().isCollapsed) return;
    event.clipboardData.setData("text/plain", event.target.firstElementChild.textContent);
    event.preventDefault();
  });
  root.addEventListener("keydown", (event) => {
    const cell = event.target.closest(CELL);
    if (!cell || event.isComposing) return;
    if (editor) {
      const long = event.target.matches("textarea") && !event.ctrlKey && !event.metaKey;
      if (event.key === "Escape") close(false);
      else if (event.key === "Enter" && !event.target.matches("button, select") && !long) {
        close(true, false);
        focusCell(beside(cell, 1, 0) ?? cell);
      } else if (event.key === "Tab" && !cell.querySelector(".editor button")) {
        const next = beside(cell, 0, event.shiftKey ? -1 : 1);
        if (!next) return;
        close(true, false);
        focusCell(next);
      } else return;
      event.preventDefault();
      return;
    }
    const moves = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] };
    if (moves[event.key]) focusCell(beside(cell, ...moves[event.key]));
    else if (event.key === "Enter" || event.key === "F2") open(cell);
    else if (event.key.length === 1 && !event.ctrlKey && !event.metaKey && !event.altKey) {
      open(cell, columns[cell.dataset.name].kind === "aim" ? undefined : event.key);
    } else return;
    event.preventDefault();
  });
  window.addEventListener("beforeunload", (event) => { if (unsaved || (editor && editor.input.value !== editor.cell.dataset.value)) event.preventDefault(); });
}
