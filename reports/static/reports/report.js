for (const button of document.querySelectorAll("[data-confirm]")) {
  button.addEventListener("click", (event) => {
    if (!window.confirm(button.dataset.confirm)) event.preventDefault();
  });
}

// Always keep one empty row for another value.
const values = document.getElementById("values");
values?.addEventListener("input", () => {
  const last = values.lastElementChild;
  if (![...last.querySelectorAll("input")].some((box) => box.value)) return;
  const next = last.cloneNode(true);
  for (const box of next.querySelectorAll("input")) box.value = "";
  values.append(next);
});

async function watch() {
  const status = document.getElementById("status");
  if (status?.dataset.active !== "yes") return;
  try {
    const answer = await fetch(status.dataset.url);
    if (answer.ok && !(await answer.json()).active) {
      const page = new DOMParser().parseFromString(await (await fetch(location.href)).text(), "text/html");
      status.replaceWith(page.getElementById("status"));
      return;
    }
  } catch { /* the server may be restarting; keep trying */ }
  setTimeout(watch, 1000);
}
watch();

// Choosing a new colour adds it, without having to tick Add as well.
for (const tick of document.querySelectorAll("[data-tick-on-change]")) {
  tick.closest(".swatch").querySelector("input[type=color]").addEventListener("input", () => { tick.checked = true; });
}
