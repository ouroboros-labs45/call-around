// Real places near you, to ring yourself. The app never calls them, and they are never shown beside practice prices.
import { h, icon, api, toast, panel, busy } from "./ui.js";

const shown = p => p.shown || p.phone.replace(/^(\+91)(\d{5})/, "$1 $2 ");

export function realPlaces(s, onSaved) {
  panel("Find or save places", () => {
    const wrong = h("p", { class: "error", role: "alert", hidden: true }), out = h("div", { class: "stack" }), saved = h("div", { class: "stack" });
    const want = h("input", { type: "text", maxLength: 120, value: s.details.place_type || s.details.want, "aria-label": "Kind of place" }), area = h("input", { type: "text", maxLength: 80, value: s.details.area, "aria-label": "Near" });
    const find = h("button", { class: "main" }, h("span", {}, "Find")), paste = h("textarea", { rows: 3, maxLength: 5000, placeholder: "One place on each line, with its number", "aria-label": "Your own numbers" }), read = h("button", { type: "button", class: "quiet" }, h("span", {}, "Read the numbers"));
    let mine = [...s.saved];
    const keep = async next => {
      try { const got = await api(`searches/${s.id}/saved`, "PUT", { places: next.map(p => ({ name: p.name, phone: p.phone, address: p.address || "", note: p.note || null, source: p.source || "" })) }); mine = got.saved; onSaved(got); draw(); } catch (e) { toast(e.message); }
    };
    const row = p => { const has = mine.some(x => x.phone === p.phone); return h("li", {}, h("span", { class: "grow" }, h("b", {}, p.name), h("small", {}, [shown(p), p.km != null && `about ${p.km} km`, p.note].filter(Boolean).map((x, i) => [i ? " · " : "", h("span", { class: x === p.note ? "" : "keep" }, x)]))),
      h("button", { type: "button", class: "chip", "aria-pressed": String(has), onclick: () => keep(has ? mine.filter(x => x.phone !== p.phone) : [...mine, p]) }, has ? "Saved" : "Save"), h("a", { class: "button main round", href: "tel:" + p.phone, "aria-label": `Ring ${p.name}` }, icon("phone"))); };
    let found = [], credit = "";
    const draw = () => {
      saved.replaceChildren(...(mine.length ? [h("h3", {}, "Saved"), h("ul", { class: "people" }, mine.map(row))] : []));
      const rest = found.filter(p => !mine.some(x => x.phone === p.phone)); out.replaceChildren(...[rest.length > 0 && h("ul", { class: "people" }, rest.map(row)), credit && h("p", { class: "small mute" }, credit)].filter(Boolean));
    };
    read.onclick = () => busy(read, wrong, async () => { const got = await api("pasted", "POST", { text: paste.value }); if (got.places.length) await keep([...mine, ...got.places.filter(p => !mine.some(x => x.phone === p.phone))]); if (got.unread.length || !got.places.length) { wrong.textContent = got.unread.length ? "Could not read: " + got.unread.join("; ") : "No phone number found."; wrong.hidden = false; } else paste.value = ""; });
    draw();
    return h("div", { class: "stack loose" }, h("p", { class: "mute" }, "Save a place to use it for a call link. Search covers Hyderabad. Check the number first."), saved,
      h("form", { class: "stack", onsubmit: e => { e.preventDefault(); busy(find, wrong, async () => { const got = await api(`places?want=${encodeURIComponent(want.value)}&area=${encodeURIComponent(area.value)}`); found = got.places; credit = got.credit || ""; draw(); if (!found.length) out.replaceChildren(h("p", { class: "calm" }, "Nothing found. Try a simpler word, such as “tailor”, or a bigger area.")); }); } }, h("div", { class: "line" }, want, area, find)), wrong, out,
      s.plan && h("details", { class: "fold" }, h("summary", {}, "What to ask"), h("ul", { class: "plainlist" }, s.plan.asks.map(a => h("li", {}, a.text["en-IN"])))),
      h("details", { class: "fold" }, h("summary", {}, "Paste your own numbers"), h("div", { class: "stack" }, paste, h("div", {}, read))));
  });
}
