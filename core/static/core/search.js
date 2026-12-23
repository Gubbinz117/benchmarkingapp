// Search everywhere: results appear under the box as you type (core/search.py, panel=1).
// Arrow keys move through them, Enter opens one, Escape closes the list.
const form = document.getElementById("search");
if (form) {
  const box = form.querySelector("input");
  const list = form.querySelector(".search-list");
  const status = document.getElementById("search-status");
  // Said by screen readers as the list changes; arrow down to reach the results.
  const say = () => {
    const found = list.querySelectorAll("li a").length;
    status.textContent = found ? `${found} result${found === 1 ? "" : "s"}, arrow down to choose` : "Nothing matches";
  };
  let timer = 0;
  let asked = "";

  // Beside the box, over the page: the sidebar would cut it off.
  const place = () => {
    const room = box.getBoundingClientRect();
    list.style.left = room.left + "px";
    list.style.top = room.bottom + 4 + "px";
  };
  addEventListener("resize", () => { if (!list.hidden) place(); });
  const links = () => [...list.querySelectorAll("a")];
  const close = () => { list.hidden = true; box.setAttribute("aria-expanded", "false"); };

  async function show() {
    const text = box.value.trim();
    if (text === asked) return;
    asked = text;
    if (!text) { close(); status.textContent = ""; return; }
    const url = new URL(form.action, location.href);
    url.searchParams.set("q", text);
    url.searchParams.set("panel", "1");
    try {
      const answer = await fetch(url, { headers: { Accept: "text/html" } });
      if (!answer.ok || text !== asked) return;
      list.innerHTML = await answer.text();
      place();
      list.hidden = false;
      box.setAttribute("aria-expanded", "true");
      say();
    } catch {
      close();
    }
  }

  box.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(show, 150); });
  box.addEventListener("focus", () => { if (list.innerHTML.trim() && box.value.trim()) { place(); list.hidden = false; } });
  form.addEventListener("keydown", (event) => {
    const all = links();
    const at = all.indexOf(document.activeElement);
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      if (list.hidden || !all.length) return;
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      const next = at < 0 ? (step > 0 ? 0 : all.length - 1) : at + step;
      if (next < 0 || next >= all.length) box.focus(); else all[next].focus();
    } else if (event.key === "Escape") {
      close();
      box.focus();
    }
  });
  document.addEventListener("click", (event) => { if (!form.contains(event.target)) close(); });
}
