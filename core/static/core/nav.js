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
