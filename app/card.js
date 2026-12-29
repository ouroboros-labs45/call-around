// A picture of the answer, to send to a friend. A practice run says so on the picture itself.
import { words as message } from "./words.js";
import { h, icon, panel, copy, rupees, toast } from "./ui.js";
import { CALLER } from "./faces.js";

const picture = () => new Promise((ok, no) => {
  const image = new Image();
  image.onload = () => ok(image);
  image.onerror = no;
  const svg = CALLER.replace("<svg ", '<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100" ')
    .replace('class="disc"', 'fill="#1B2A8A"').replace('class="hole"', 'fill="#FFC800"');
  image.src = "data:image/svg+xml," + encodeURIComponent(svg);
});

export async function draw({ title, rows, per, off, first, practice, apart }) {
  await document.fonts.load("700 80px Anek");
  const canvas = document.createElement("canvas"), g = canvas.getContext("2d");
  const others = rows.slice(1, 5), winner = rows[0];
  canvas.width = 1080;
  canvas.height = 740 + 112 * others.length;
  g.fillStyle = "#fff";
  g.fillRect(0, 0, canvas.width, canvas.height);
  const text = (value, x, y, size, weight = 600, max = 930, color = "#14183A") => {
    g.fillStyle = color;
    g.font = `${weight} ${size}px Anek, sans-serif`;
    g.fillText(value, x, y, max);
  };
  g.drawImage(await picture(), 72, 68, 62, 62);
  text("Call Around", 154, 115, 50, 700, 730, "#1B2A8A");
  text(title, 72, 220, 42, 500);
  g.fillStyle = "#FFC800";
  g.fillRect(0, 250, canvas.width, 294);
  text(winner.name, 72, 333, 66, 700, 930, "#1B2A8A");
  text(rupees(winner.price) + " " + per, 72, 445, 88, 700, 930, "#1B2A8A");
  if (off) {
    text(`First asked ${rupees(first)}`, 72, 518, 41, 500);
    const left = 72 + g.measureText("First asked ").width;
    const right = left + g.measureText(rupees(first)).width;
    g.strokeStyle = "#D8291C";
    g.lineWidth = 5;
    g.beginPath();
    g.moveTo(left, 507);
    g.lineTo(right, 494);
    g.stroke();
    text(`${rupees(off)} less`, right + 24, 518, 41, 600);
  }
  if (apart) text(apart, 72, 582, 36, 500);
  for (const [i, row] of others.entries()) {
    const y = 650 + i * 112;
    g.fillStyle = "#9DB0BA";
    g.fillRect(72, y - 40, 930, 2);
    text(row.name, 72, y + 26, 40, 500, 590);
    text(row.price ? rupees(row.price) : "No price", 720, y + 26, 42, 600, 280);
  }
  if (practice) text("Practice run. The owners are AI and the prices are made up.", 72, canvas.height - 38, 34, 500, 930, "#14183A");
  return new Promise(ok => canvas.toBlob(ok, "image/png"));
}

export async function sharing(view, summary) {
  let blob; try { blob = await draw(view); } catch (error) { console.error(error); return copy(summary, "Copied, ready to paste"); }
  const url = URL.createObjectURL(blob), file = new File([blob], "call-around.png", { type: "image/png" }), can = navigator.canShare?.({ files: [file] });
  panel("Share", () => h("div", { class: "stack" }, h("img", { class: "shot", src: url, alt: `${view.rows[0].name}, ${rupees(view.rows[0].price)} ${view.per}` }), h("div", { class: "acts" },
    can ? h("button", { type: "button", class: "main", onclick: () => navigator.share({ files: [file], text: view.title }).catch(e => e.name !== "AbortError" && toast(message("no_share"))) }, icon("share"), "Share picture") : h("a", { class: "button main", href: url, download: "call-around.png" }, "Save picture"),
    h("button", { type: "button", onclick: () => copy(summary, "Copied, ready to paste") }, icon("copy"), "Copy as text"))), { onclose: () => URL.revokeObjectURL(url) });
}
