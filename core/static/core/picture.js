// A chart card as a picture for slides (user's pick): drawn again from the card on a white
// ground, with its title, axis, lines, names and source, then saved or copied as a PNG.
// Colours are the light theme's (app.css, .k-council and so on): slides are usually white.

const COLOURS = {
  council: "#5d2381", scotland: "#6b6475", family: "#0f7c7a",
  x0: "#c2620a", x1: "#2f63b5", x2: "#3d7d2a", x3: "#b0306e", x4: "#7a5a1e",
};
const INK = "#21152b", SOFT = "#5c4d6b", GRID = "#d6cbe0", BAND = "#e4e1e8";

function colourOf(element) {
  const kinds = [...element.classList];
  const kind = kinds.find((c) => c.startsWith("k-"))?.slice(2);
  if (kind === "group" || kind === "other") return COLOURS[kinds.find((c) => /^x\d$/.test(c))] || SOFT;
  return COLOURS[kind] || SOFT;
}

const esc = (text) => String(text).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

function drawing(card) {
  const plot = card.querySelector(".plot");
  if (!plot) return null;
  const height = plot.offsetHeight;
  const left = 90, top = 92, wide = 760, right = 260, below = 70;
  const width = left + wide + right, tall = top + height + below;
  const parts = [`<rect width="${width}" height="${tall}" fill="#fff"/>`];
  const title = card.querySelector("h2")?.textContent.trim() || "";
  const unit = card.querySelector(".series-head small")?.textContent.trim() || "";
  const size = title.length > 80 ? 16 : title.length > 64 ? 19 : 22; // long titles still fit
  parts.push(`<text x="24" y="40" font-size="${size}" font-weight="700" fill="${INK}">${esc(title)}</text>`);
  if (unit) parts.push(`<text x="24" y="66" font-size="14" fill="${SOFT}">${esc(unit)}</text>`);
  parts.push(`<g transform="translate(${left},${top})">`);
  for (const line of plot.querySelectorAll(".grid line")) {
    parts.push(`<line x1="0" x2="${wide}" y1="${line.getAttribute("y1")}" y2="${line.getAttribute("y2")}" stroke="${GRID}"/>`);
  }
  for (const mark of plot.querySelectorAll(".axis span")) {
    const y = parseFloat(mark.style.top) + 4;
    parts.push(`<text x="-10" y="${y}" font-size="13" text-anchor="end" fill="${SOFT}">${esc(mark.textContent)}</text>`);
  }
  const inner = plot.querySelector("svg.chart svg");
  const lines = [];
  for (const band of inner.querySelectorAll("path.band")) lines.push(`<path d="${band.getAttribute("d")}" fill="${BAND}"/>`);
  for (const group of inner.querySelectorAll("g.series")) {
    const colour = colourOf(group), heavy = group.classList.contains("k-council") ? 3 : 2.2;
    for (const path of group.querySelectorAll("path")) {
      const dash = path.classList.contains("dashed") ? ' stroke-dasharray="6 4"' : "";
      lines.push(`<path d="${path.getAttribute("d")}" fill="none" stroke="${colour}" stroke-width="${heavy}" stroke-linecap="round" vector-effect="non-scaling-stroke"${dash}/>`);
    }
  }
  const [, , boxWide, boxTall] = inner.getAttribute("viewBox").split(" ").map(Number);
  parts.push(`<svg width="${wide}" height="${height}" viewBox="0 0 ${boxWide} ${boxTall}" preserveAspectRatio="none" overflow="visible">${lines.join("")}</svg>`);
  for (const dot of plot.querySelectorAll("svg.chart > g.series circle.dot")) {
    const x = parseFloat(dot.getAttribute("cx")) / 100 * wide;
    parts.push(`<circle cx="${x}" cy="${dot.getAttribute("cy")}" r="4.5" fill="${colourOf(dot.parentNode)}" stroke="#fff" stroke-width="2"/>`);
  }
  for (const end of plot.querySelectorAll(".ends .end")) {
    const y = parseFloat(end.style.top) + 4;
    const figure = end.querySelector(".figure")?.textContent || "";
    const name = end.firstChild?.textContent.trim() || "";
    const bold = end.classList.contains("own") ? "700" : "400";
    parts.push(`<rect x="${wide + 10}" y="${y - 9}" width="12" height="4" rx="2" fill="${colourOf(end)}"/>`);
    parts.push(`<text x="${wide + 28}" y="${y}" font-size="13" font-weight="${bold}" fill="${INK}">${esc(name)} <tspan fill="${SOFT}">${esc(figure)}</tspan></text>`);
  }
  const range = card.querySelector("tr.range th")?.textContent.trim();
  if (range && inner.querySelector("path.band")) {
    parts.push(`<rect x="${wide + 10}" y="${height - 14}" width="12" height="12" fill="${BAND}" stroke="${GRID}"/>`);
    parts.push(`<text x="${wide + 28}" y="${height - 4}" font-size="12" fill="${SOFT}">${esc(range)}</text>`);
  }
  const heads = [...card.querySelectorAll("table.numbers thead th.number")];
  heads.forEach((head, i) => {
    const x = (i + 0.5) / heads.length * wide;
    const label = head.childNodes[0]?.textContent.trim() || "";
    parts.push(`<text x="${x}" y="${height + 22}" font-size="13" text-anchor="middle" fill="${SOFT}">${esc(label)}</text>`);
  });
  parts.push("</g>");
  const source = card.querySelector(".series-head .badge")?.getAttribute("title") || "";
  const note = `${source ? "Source: " + source + ". " : ""}Medians worked out by the Benchmarking App.`;
  parts.push(`<text x="24" y="${tall - 20}" font-size="12" fill="${SOFT}">${esc(note)}</text>`);
  return {
    width, tall,
    svg: `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${tall}" font-family="Segoe UI, system-ui, sans-serif">${parts.join("")}</svg>`,
  };
}

async function png(card) {
  const made = drawing(card);
  if (!made) throw new Error("No chart");
  const scale = 2; // sharp on slides and high-resolution screens
  const url = URL.createObjectURL(new Blob([made.svg], { type: "image/svg+xml" }));
  try {
    const image = new Image();
    image.src = url;
    await image.decode();
    const canvas = document.createElement("canvas");
    canvas.width = made.width * scale;
    canvas.height = made.tall * scale;
    const context = canvas.getContext("2d");
    context.scale(scale, scale);
    context.drawImage(image, 0, 0);
    return await new Promise((done) => canvas.toBlob(done, "image/png"));
  } finally {
    URL.revokeObjectURL(url);
  }
}

function say(button, text) {
  const was = button.textContent;
  button.textContent = text;
  setTimeout(() => { button.textContent = was; }, 2000);
}

document.addEventListener("click", async (event) => {
  const button = event.target.closest("[data-picture]");
  if (!button) return;
  const card = button.closest(".series-card");
  try {
    const picture = await png(card);
    if (button.dataset.picture === "copy") {
      await navigator.clipboard.write([new ClipboardItem({ "image/png": picture })]);
      say(button, "Copied: paste it into a slide");
    } else {
      const link = document.createElement("a");
      link.href = URL.createObjectURL(picture);
      link.download = (card.querySelector("h2")?.textContent.trim() || "chart").replace(/[^\w -]+/g, "").slice(0, 80) + ".png";
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    }
  } catch {
    say(button, button.dataset.picture === "copy" ? "Couldn't copy: save the picture instead" : "Couldn't make the picture");
  }
});
