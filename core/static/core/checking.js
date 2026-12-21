// While a check for new files runs: shows the results once it's done.
const checking = document.getElementById("checking");

async function look() {
  try {
    const answer = await fetch(checking.dataset.status);
    if (answer.ok && !(await answer.json()).active) { location.reload(); return; }
  } catch { /* offline for a moment: look again */ }
  setTimeout(look, 4000);
}
setTimeout(look, 4000);
