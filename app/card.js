// A picture of the answer, to send to a friend. A practice run says so on the picture itself.
import { words as message } from "./words.js";
import { h, icon, panel, copy, rupees, toast } from "./ui.js";
import { CALLER, face } from "./faces.js";

const STYLE = `<style>svg{fill:#210a15}.skin,.disc{fill:#fff}.line{fill:none;stroke:#210a15;stroke-width:4.500;stroke-linecap:round;stroke-linejoin:round}.cheeks{fill:#ffb3cf}.dot,.hole{fill:#d3005e}.gem{fill:#fff;stroke:#210a15;stroke-width:2}.pale .line{stroke:#fff}.pale .grin{fill:#fff}.shut,.mouth>*{opacity:0}.lower .mouth{transform:translateY(8px)}.happy .grin,.calm .smile{opacity:1}</style>`;
const load = svg => new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = no; i.src = "data:image/svg+xml," + encodeURIComponent(svg); });
const picture = (markup, cls) => load(markup.replace(/<svg ([^>]*)>/, (_, a) => `<svg xmlns="http://www.w3.org/2000/svg" width="400" height="400" class="${cls}" ${a.replace('aria-hidden="true"', "")}>${STYLE}`));

/** `rows`: [{ id, kind, name, price }], cheapest first; the first is the answer. */
export async function draw({ title, rows, per, off, first, practice, apart }) {
  await document.fonts.load("700 80px Anek"); const W = 1080, H = 1350, c = document.createElement("canvas"), g = c.getContext("2d"); c.width = W; c.height = H;
  g.fillStyle = "#d3005e"; g.fillRect(0, 0, W, H); g.fillStyle = "#fff"; g.textBaseline = "alphabetic";
  const text = (t, x, y, size, weight = 700, stretch = "condensed", max = W - 2 * 72) => { g.fontStretch = stretch; g.font = `${weight} ${size}px Anek, "Anek Indic", sans-serif`; while (size > 24 && g.measureText(t).width > max) g.font = `${weight} ${size -= 4}px Anek, "Anek Indic", sans-serif`; g.fillText(t, x, y); return g.measureText(t).width; };
  const w1 = text("call ar", 72, 128, 62), me = await picture(CALLER, "calm"); g.drawImage(me, 72 + w1 + 2, 90, 41, 41); text("und", 72 + w1 + 46, 128, 62);
  text(title, 72, 236, 44, 500, "normal");
  // everyone on the wire, at the height of their price
  const all = rows.filter(r => r.price).slice(0, 5), hi = Math.max(...all.map(r => r.price)), lo = Math.min(...all.map(r => r.price)), col = (W - 144) / all.length, size = Math.min(150, col - 24);
  g.globalAlpha = .45; g.fillRect(0, 290, W, 5); g.globalAlpha = 1;
  for (const [i, r] of [...all].sort((a, b) => a.id < b.id ? -1 : 1).entries()) {
    const x = 72 + col * (i + .5), y = 340 + (hi === lo ? 100 : (hi - r.price) / (hi - lo) * 210), win = r === rows[0];
    g.globalAlpha = .45; g.fillRect(x - 2.5, 290, 5, y - 290); g.globalAlpha = 1;
    if (r.kind === "person") { g.fillStyle = "#210a15"; g.beginPath(); g.arc(x, y + size / 2, size / 2, 0, 7); g.fill(); g.fillStyle = "#fff"; g.textAlign = "center"; text(r.name[0].toUpperCase(), x, y + size * .68, size * .5); }
    else g.drawImage(await picture(face(r.id, r.kind).innerHTML, win ? "happy" : "calm"), x - size * .56, y - size * .1, size * 1.12, size * 1.12 * 112 / 108);
    g.textAlign = "center"; const t = rupees(r.price); g.fontStretch = "condensed"; g.font = `700 44px Anek`;
    if (win) { const w = g.measureText(t).width + 32; g.beginPath(); g.roundRect(x - w / 2, y + size + 18, w, 58, 14); g.fill(); g.fillStyle = "#a80049"; }
    text(t, x, y + size + 62, 44, 700, "condensed", col); if (r.why) text(r.why, x, y + size + 100, 28, 500, "condensed", col); g.fillStyle = "#fff"; g.textAlign = "left";
  }
  const best = rows[0], bottom = 1010;
  text(best.name, 72, bottom - 18, 70); const w = text(rupees(best.price), 64, bottom + 180, 250, 700, "condensed", W - 340); text(per, 64 + w + 24, bottom + 180, 48, 500, "normal", 260);
  text([off ? `${rupees(off)} less than their first ${rupees(first)}` : "", apart].filter(Boolean).join(". "), 72, bottom + 256, 44, 500, "normal");
  if (practice) { g.fillStyle = "#210a15"; g.fillRect(0, H - 60, W, 60); g.fillStyle = "#fff"; text("Practice run. The places are AI and the prices are made up.", 72, H - 20, 32, 500, "normal"); }
  return new Promise(ok => c.toBlob(ok, "image/png"));
}

export async function sharing(view, summary) {
  let blob; try { blob = await draw(view); } catch (error) { console.error(error); return copy(summary, "Copied, ready to paste"); }
  const url = URL.createObjectURL(blob), file = new File([blob], "call-around.png", { type: "image/png" }), can = navigator.canShare?.({ files: [file] });
  panel("Share", () => h("div", { class: "stack" }, h("img", { class: "shot", src: url, alt: `${view.rows[0].name}, ${rupees(view.rows[0].price)} ${view.per}` }), h("div", { class: "acts" },
    can ? h("button", { type: "button", class: "main", onclick: () => navigator.share({ files: [file], text: view.title }).catch(e => e.name !== "AbortError" && toast(message("no_share"))) }, icon("share"), "Share picture") : h("a", { class: "button main", href: url, download: "call-around.png" }, "Save picture"),
    h("button", { type: "button", onclick: () => copy(summary, "Copied, ready to paste") }, icon("copy"), "Copy as text"))), { onclose: () => URL.revokeObjectURL(url) });
}
