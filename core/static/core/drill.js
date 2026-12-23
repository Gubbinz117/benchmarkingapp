// Drill-through from table cells marked with data-drill (silver/drill.py). Hovering says what a
// click does; a click (or Enter) opens the figure over time beside the other councils in a side
// panel; a right-click (or the menu key) offers that, its own page, or copying the figure.
// The panel is our own HTML from the server, fetched from the same address with panel=1.

const cells = document.querySelectorAll("[data-drill]:not([data-drill=''])");
if (cells.length) {
  const HINT = "Click: over time, beside the other councils. Right-click for more.";
  const dialog = document.createElement("dialog");
  dialog.className = "drill-panel";
  dialog.setAttribute("aria-labelledby", "drill-title");
  dialog.innerHTML =
    '<button type="button" class="drill-close" aria-label="Close">×</button><div class="drill-body"></div>';
  document.body.append(dialog);
  const body = dialog.querySelector(".drill-body");
  dialog.querySelector(".drill-close").addEventListener("click", () => dialog.close());
  // The open panel is in the address, so a link or a reload opens it again.
  const remember = (address) => {
    const here = new URL(location.href);
    if (address) {
      const shown = new URL(address, location.href);
      shown.searchParams.delete("panel");
      here.searchParams.set("open", shown.pathname + shown.search);
    } else {
      here.searchParams.delete("open");
    }
    history.replaceState(null, "", here);
  };
  dialog.addEventListener("close", () => remember(""));
  // A click on the dimmed page beside the panel closes it.
  dialog.addEventListener("click", (event) => { if (event.target === dialog) dialog.close(); });

  const menu = document.createElement("div");
  menu.className = "drill-menu";
  menu.setAttribute("role", "menu");
  menu.hidden = true;
  document.body.append(menu);

  async function open(address) {
    const url = new URL(address, location.href);
    url.searchParams.set("panel", "1");
    body.innerHTML = '<p class="drill-loading">Loading…</p>';
    if (!dialog.open) dialog.showModal();
    remember(address);
    try {
      const answer = await fetch(url, { headers: { Accept: "text/html" } });
      if (!answer.ok) throw new Error(answer.status);
      body.innerHTML = await answer.text();
    } catch {
      const link = Object.assign(document.createElement("a"), { href: address, textContent: "Open it on its own page" });
      const note = document.createElement("p");
      note.append("That couldn’t be shown. ", link, ".");
      body.replaceChildren(note);
    }
    body.querySelector("h2")?.setAttribute("tabindex", "-1");
    body.querySelector("h2")?.focus();
  }

  // Links in the panel that change its group load in the panel.
  body.addEventListener("click", (event) => {
    const link = event.target.closest("a[data-panel]");
    if (!link) return;
    event.preventDefault();
    open(link.href);
  });

  function closeMenu() {
    if (menu.hidden) return;
    menu.hidden = true;
    menu.owner?.focus();
  }

  function showMenu(cell, x, y) {
    const value = cell.innerText.trim().split("\n")[0];
    const items = [
      ["Over time and other councils", () => open(cell.dataset.drill)],
      ["Open on its own page", () => { location.href = cell.dataset.drill; }],
    ];
    if (value && navigator.clipboard) {
      items.push(["Copy the figure (" + value + ")", () => navigator.clipboard.writeText(value)]);
    }
    menu.replaceChildren(...items.map(([label, act]) => {
      const button = document.createElement("button");
      button.type = "button";
      button.setAttribute("role", "menuitem");
      button.textContent = label;
      button.addEventListener("click", () => { closeMenu(); act(); });
      return button;
    }));
    menu.owner = cell;
    menu.hidden = false;
    const room = menu.getBoundingClientRect();
    menu.style.left = Math.min(x, innerWidth - room.width - 8) + "px";
    menu.style.top = Math.min(y, innerHeight - room.height - 8) + "px";
    menu.querySelector("button").focus();
  }

  menu.addEventListener("keydown", (event) => {
    const buttons = [...menu.querySelectorAll("button")];
    const at = buttons.indexOf(document.activeElement);
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      buttons[(at + step + buttons.length) % buttons.length].focus();
    } else if (event.key === "Escape" || event.key === "Tab") {
      event.preventDefault();
      closeMenu();
    }
  });
  document.addEventListener("click", (event) => { if (!menu.contains(event.target)) closeMenu(); });
  addEventListener("scroll", closeMenu, { passive: true });
  addEventListener("resize", closeMenu);

  // Clicks on a cell's own links, buttons and notes do what they always did.
  const OWN = "a, button, summary, details, input, select, label";

  for (const cell of cells) {
    cell.classList.add("drillable");
    cell.tabIndex = 0;
    // Its own words first (what it is, its unit), then what a click does.
    cell.title = cell.title ? `${cell.title}\n${cell.dataset.drillHint || HINT}` : (cell.dataset.drillHint || HINT);
    cell.addEventListener("click", (event) => {
      if (event.target.closest(OWN) || getSelection().toString()) return;
      open(cell.dataset.drill);
    });
    cell.addEventListener("keydown", (event) => {
      if (event.target !== cell) return;
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        open(cell.dataset.drill);
      }
    });
    cell.addEventListener("contextmenu", (event) => {
      if (event.target.closest("a")) return; // a link's own menu
      event.preventDefault();
      const box = cell.getBoundingClientRect();
      // The menu key has no pointer: put it by the cell.
      const keyboard = event.clientX === 0 && event.clientY === 0;
      showMenu(cell, keyboard ? box.left : event.clientX, keyboard ? box.bottom : event.clientY);
    });
  }

  // Only our own pages, never another site.
  const asked = new URL(location.href).searchParams.get("open");
  if (asked && new URL(asked, location.href).origin === location.origin) open(asked);
}
