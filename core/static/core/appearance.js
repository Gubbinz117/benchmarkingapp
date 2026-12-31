// The Appearance page: each choice is saved and shown at once, without reloading the page.
// In a block: the other scripts share the page's top-level names.
{
const form = document.getElementById("appearance");
const status = document.getElementById("appearance-status");
const reset = form.querySelector("[name=reset]");
let sending = null;

async function save(extra = {}) {
  const data = new FormData(form);
  for (const [key, value] of Object.entries(extra)) data.set(key, value);
  const mine = (sending = Symbol("save"));
  status.textContent = "Saving…";
  try {
    const answer = await fetch(form.action || location.href, { method: "POST", body: data, headers: { Accept: "application/json" } });
    if (!answer.ok) throw new Error(answer.status);
    const look = await answer.json();
    if (mine !== sending) return;
    document.getElementById("theme").textContent = look.css;
    const body = document.documentElement.classList;
    for (const name of [...body]) if (/^(style|side|corners)-/.test(name)) body.remove(name);
    for (const name of look.class.split(" ").filter(Boolean)) body.add(name);
    reset.disabled = !look.css && !look.class && form.querySelector("[name=style]:checked")?.value === "fluent";
    form.querySelector("[name=font] option[value=style]").textContent = `The style's own: ${look.font}`;
    form.querySelector("[name=heading] option[value=style]").textContent = `The style's own: ${look.heading}`;
    status.textContent = "Saved";
    return look;
  } catch {
    status.textContent = "Couldn't save: try again";
  }
}

form.addEventListener("change", (event) => {
  const field = event.target;
  if (field.name === "own_accent") form.querySelector("[name=accent][value=own]").checked = true;
  for (const list of form.querySelectorAll("select[data-sample]")) {
    const option = list.selectedOptions[0];
    if (option?.dataset.stack && field === list) document.getElementById(list.dataset.sample).style.fontFamily = option.dataset.stack;
  }
  save();
});
// The colour picker reports while dragging too: show it once it settles.
let timer = null;
form.querySelector("[name=own_accent]").addEventListener("input", () => {
  form.querySelector("[name=accent][value=own]").checked = true;
  clearTimeout(timer);
  timer = setTimeout(save, 250);
});
form.addEventListener("submit", async (event) => {
  if (event.submitter?.name !== "reset") return;
  event.preventDefault();
  await save({ reset: "1" });
  location.reload();
});
}
