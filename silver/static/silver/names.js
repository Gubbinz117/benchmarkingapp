// The New names page: fill in the best matches when asked, and ask for a title only if it's new.
function showTitle(list) {
  const title = list.closest(".name").querySelector(".new-title");
  if (title) title.hidden = list.value !== "new";
}
for (const list of document.querySelectorAll(".name select")) {
  showTitle(list);
  list.addEventListener("change", () => showTitle(list));
}
for (const button of document.querySelectorAll(".use-suggested")) {
  button.hidden = false;
  button.addEventListener("click", () => {
    const used = new Set();
    for (const list of button.form.querySelectorAll(".name select")) {
      const best = list.dataset.suggested;
      // Two names can't both be the same line, so the second is left to choose.
      const place = list.closest(".name").querySelector('[name^="code:"]').value + best;
      if (!list.value && best && !used.has(place)) {
        list.value = best;
        used.add(place);
        showTitle(list);
      }
    }
  });
}
