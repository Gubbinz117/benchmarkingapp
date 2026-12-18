// Filters a table's rows as you type or choose, and keeps the filters in the address.
for (const box of document.querySelectorAll("[data-filter]")) {
  const rows = [...document.getElementById(box.dataset.filter).tBodies[0].rows];
  const [find, area, show] = ["find", "area", "show"].map((name) => box.querySelector(`[data-${name}]`));
  const chips = [...box.querySelectorAll("[data-group]")];
  const address = new URL(location.href);
  const start = (name) => address.searchParams.get(name) ?? "";

  find.value = start("q");
  area.value = start("area");
  if (area.selectedIndex < 0) area.value = "";
  let group = start("show");
  if (show) show.value = group;

  const apply = () => {
    if (show) group = show.value;
    const words = find.value.toLowerCase().split(/\s+/).filter(Boolean);
    let count = 0;
    for (const row of rows) {
      const text = row.dataset.text.toLowerCase();
      row.hidden = !(words.every((word) => text.includes(word))
        && (!area.value || row.dataset.area === area.value)
        && (!group || row.dataset.groups.split(" ").includes(group)));
      if (!row.hidden) count += 1;
    }
    for (const chip of chips) chip.setAttribute("aria-pressed", String(chip.dataset.group === group));
    box.querySelector("[data-count]").textContent = count === rows.length ? `${count} indicators` : `${count} of ${rows.length} indicators`;
    const chosen = { q: find.value, area: area.value, show: group };
    const update = (url) => {
      for (const [name, value] of Object.entries(chosen)) {
        if (value) url.searchParams.set(name, value); else url.searchParams.delete(name);
      }
      return url;
    };
    history.replaceState(null, "", update(address));
    for (const tab of box.querySelectorAll(".tabs a")) tab.href = update(new URL(tab.href));
  };
  box.addEventListener("input", apply);
  for (const chip of chips) chip.addEventListener("click", () => { group = chip.dataset.group; apply(); });
  apply();
}
