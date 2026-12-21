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
    for (const list of button.form.querySelectorAll(".name select")) {
      if (!list.value && list.dataset.suggested) {
        list.value = list.dataset.suggested;
        showTitle(list);
      }
    }
  });
}
