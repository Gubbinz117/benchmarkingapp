const form = document.getElementById("notebook");
const cells = document.getElementById("cells");
let dirty = false;

form.addEventListener("input", () => { dirty = true; });
form.addEventListener("submit", () => { dirty = false; });
window.addEventListener("beforeunload", (event) => { if (dirty) event.preventDefault(); });

for (const button of document.querySelectorAll("[data-add]")) {
  button.addEventListener("click", () => {
    cells.append(document.getElementById(`new-${button.dataset.add}`).content.cloneNode(true));
    cells.lastElementChild.querySelector("textarea").focus();
    dirty = true;
  });
}

cells.addEventListener("click", (event) => {
  const action = event.target.closest("[data-do]")?.dataset.do;
  if (!action) return;
  const cell = event.target.closest("[data-cell]");
  if (action === "up") cell.previousElementSibling?.before(cell);
  if (action === "down") cell.nextElementSibling?.after(cell);
  if (action === "delete") {
    if (cell.querySelector("textarea").value.trim() && !window.confirm("Delete this cell?")) return;
    cell.remove();
  } else {
    event.target.focus();
  }
  dirty = true;
});

// Tab indents code. Escape lets the next Tab move on, so the keyboard never gets stuck.
let leaving = false;
form.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
    event.preventDefault();
    form.requestSubmit(form.querySelector("[name=run]"));
  } else if (event.key === "Escape") {
    leaving = true;
  } else if (event.key === "Tab" && !event.shiftKey && !leaving && event.target.matches("textarea.code")) {
    event.preventDefault();
    const box = event.target;
    box.setRangeText("    ", box.selectionStart, box.selectionEnd, "end");
    dirty = true;
  } else if (event.key !== "Shift") {
    leaving = false;
  }
});

for (const button of document.querySelectorAll("[data-confirm]")) {
  button.addEventListener("click", (event) => {
    if (window.confirm(button.dataset.confirm)) dirty = false;
    else event.preventDefault();
  });
}

// While a run is going, wait for it, then show its results without losing any typing.
async function watch() {
  const status = document.getElementById("status");
  if (status.dataset.active !== "yes") return;
  try {
    const answer = await fetch(status.dataset.url);
    if (answer.ok && !(await answer.json()).active) {
      const page = new DOMParser().parseFromString(await (await fetch(location.href)).text(), "text/html");
      status.replaceWith(page.getElementById("status"));
      const fresh = [...page.querySelectorAll("#cells [data-cell]")];
      [...cells.children].forEach((cell, index) => {
        const same = fresh[index]?.querySelector("textarea").value === cell.querySelector("textarea").value;
        const output = same ? fresh[index].querySelector("[data-output]") : null;
        if (output) cell.querySelector("[data-output]").replaceWith(output);
      });
      return;
    }
  } catch { /* the server may be restarting; keep trying */ }
  setTimeout(watch, 1000);
}
watch();
