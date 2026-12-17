// "Use this" puts the source's value back into a field, ready to save.
for (const button of document.querySelectorAll("[data-restore]")) {
  button.addEventListener("click", () => {
    const field = document.getElementById(button.dataset.restore);
    field.value = button.dataset.value;
    field.focus();
  });
}
for (const button of document.querySelectorAll("[data-confirm]")) {
  button.addEventListener("click", (event) => {
    if (!window.confirm(button.dataset.confirm)) event.preventDefault();
  });
}
