// Opens and closes the sidebar on small screens.
const toggle = document.getElementById("nav-toggle");
const sidebar = document.getElementById("sidebar");

function setOpen(open) {
  sidebar.classList.toggle("open", open);
  toggle?.setAttribute("aria-expanded", String(open));
}

// Signed-out pages have no menu.
toggle?.addEventListener("click", () => setOpen(!sidebar.classList.contains("open")));
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && sidebar.classList.contains("open")) {
    setOpen(false);
    toggle.focus();
  }
});
document.getElementById("content").addEventListener("click", () => setOpen(false));

// Lists that show their choice straight away, without a button.
for (const list of document.querySelectorAll("select[data-submit]")) {
  list.addEventListener("change", () => { if (list.value) list.form.requestSubmit(); });
}
for (const list of document.querySelectorAll("select[data-go]")) {
  list.addEventListener("change", () => { if (list.value) location.href = list.value; });
}

// Deep links: the address always says what the page shows. A page that worked out some of its
// choices (from what was chosen before, or defaults) gives the whole address in data-address.
const main = document.getElementById("content");
if (main?.dataset.address) {
  const full = new URL(main.dataset.address, location.href);
  full.hash = location.hash;
  const open = new URL(location.href).searchParams.get("open");
  if (open) full.searchParams.set("open", open); // a drill-through panel (drill.js)
  if (full.origin === location.origin && full.href !== location.href) history.replaceState(null, "", full);
}

// Copy a link to this view, or to one card on it (an <a data-copy-link href="#card">).
async function copyLink(target, address) {
  let said = "Link copied";
  try {
    await navigator.clipboard.writeText(address);
  } catch {
    said = "Couldn't copy: use the address bar";
  }
  target.dataset.done = said;
  target.setAttribute("aria-label", said);
  setTimeout(() => { delete target.dataset.done; target.removeAttribute("aria-label"); }, 2000);
}
document.addEventListener("click", (event) => {
  const target = event.target.closest("[data-copy-link]");
  if (!target) return;
  event.preventDefault();
  const address = new URL(location.href);
  const hash = target.getAttribute("href");
  if (hash?.startsWith("#")) {
    address.hash = hash;
    address.searchParams.delete("open");
    history.replaceState(null, "", address);
  }
  copyLink(target, address.href);
});

// Copy a piece of text shown on the page: a token, an address, a key (<button data-copy="...">).
document.addEventListener("click", async (event) => {
  const target = event.target.closest("[data-copy]");
  if (!target) return;
  let said = "Copied";
  try {
    await navigator.clipboard.writeText(target.dataset.copy);
  } catch {
    said = "Couldn't copy: select the text instead";
  }
  target.dataset.done = said;
  setTimeout(() => { delete target.dataset.done; }, 2000);
});

// Saving a view saves the address as it is now, with any card or panel opened since.
for (const field of document.querySelectorAll("[data-address-now]")) {
  field.form.addEventListener("submit", () => { field.value = location.pathname + location.search + location.hash; });
}
// It starts with a name from the page: its title and the topic or tab shown.
for (const details of document.querySelectorAll(".save-view")) {
  details.addEventListener("toggle", () => {
    const name = details.querySelector("input[name=name]");
    if (!details.open || name.value) return;
    const title = document.title.replace(/ \| Benchmarking App$/, "");
    const tab = document.querySelector("main .tabs [aria-current=page]")?.textContent.trim();
    name.value = (tab && tab !== title ? `${title}, ${tab}` : title).slice(0, 80);
    name.select();
  });
}

// A card's menu closes when you click elsewhere or press Escape.
document.addEventListener("click", (event) => {
  for (const menu of document.querySelectorAll("details.card-menu[open]")) {
    if (!menu.contains(event.target) || event.target.closest(".card-menu-list a, .card-menu-list button:not([data-picture])")) menu.open = false;
  }
});
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") return;
  for (const menu of document.querySelectorAll("details.card-menu[open]")) { menu.open = false; menu.querySelector("summary").focus(); }
});
