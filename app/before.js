// "Before you go": what to see, what to skip, and what to check yourself. Only what the calls stored.
// Tea: confirmed on the call. Leaves: check this yourself. The user's own target and limit come from the search details, never from the page data.
import { h, api, rupees, spoken } from "./ui.js";
import { hear } from "./talk.js";

const TEA = "Tea · Confirmed on the call", LEAF = "Leaves · Check this yourself", NOBODY = "Nobody said";
const TICKS = [["yes", "True"], ["no", "Not true"], ["cant", "Can’t tell"]], ASKED = [["yes", "Fine"], ["no", "Not fine"], ["cant", "Can’t tell"]];
const cap = t => t ? t[0].toUpperCase() + t.slice(1) : t;

function store(id) {
  const key = "byg:" + id; let all = {}; try { all = JSON.parse(localStorage[key] || "{}"); } catch {}
  return { get: k => all[k], set: (k, v) => { all[k] = v; try { localStorage[key] = JSON.stringify(all); } catch {} } };
}

/** The ▶ for one line of a call: its own recording, or for a practice call made only when tapped. */
function play(s, at) {
  if (!at) return null;
  const call = s.rounds[at.round]?.calls.find(c => c.id === at.place), line = call && spoken(call.lines, call.lang).find(l => l.n === at.n);
  if (!line || !(line.clip || call.kind === "practice")) return null;
  return hear(async () => line.clip || (await api(`searches/${s.id}/speech/${at.round}/${at.place}/${at.n}`, "POST")).clip, "");
}

export function beforeYouGo(s, { short, callOf }) {
  const b = s.before; if (!b || !b.places.length) return null;
  const rows = Object.fromEntries(s.results.map(r => [r.place.id, r])), files = Object.fromEntries(b.places.map(p => [p.id, p]));
  const name = id => short(rows[id].place.name), price = r => r.to_compare ?? r.amount, ticks = store(s.id), go = b.mode === "go";
  const n = b.places.length, see = b.see, word = go ? "See" : "Book";
  const headline = !see.length ? [`${n} ${n === 1 ? "place" : "places"}.`, "None is worth", "the trip yet."]
    : go ? [`${n} places.`, "We know.", `${word} ${see.length}.`] : [`${n} ${n === 1 ? "shop" : "shops"}.`, `Book ${name(see[0])}.`];

  const verdict = h("section", { class: "byg pink" },
    h("p", { class: "kick" }, go ? "Before you go" : "Before you book", b.practice && h("span", { class: "tag" }, "Practice")),
    h("h2", { class: "huge" }, headline.map(l => h("span", {}, l))),
    h("p", {}, "Hate calling? Good. We called."),
    b.practice && h("p", { class: "small" }, "Practice owners are AI, their prices are made up."));

  const picks = see.length && h("section", { class: "byg ink" }, see.map(id => { const r = rows[id]; return h("div", { class: "pick" },
    h("p", { class: "line" }, h("b", {}, name(id)), h("span", { class: "num" }, rupees(price(r)), r.came_down && h("s", {}, rupees(r.first_amount)))),
    h("p", { class: "small soft" }, r.came_down ? `Said ${rupees(r.first_amount)}, took ${rupees(price(r))}.` : r.firm ? "Their first price, agreed." : "Named, not promised.")); }));

  const skip = b.skip.length && h("section", { class: "byg sun" }, h("p", { class: "kick" }, "Skip"),
    b.skip.map(x => h("p", { class: "line" }, h("span", {}, name(x.id)), h("b", {}, x.why))));

  // one file per place worth seeing: tea with its line, leaves, nobody said, then the check list
  const file = id => { const f = files[id], r = rows[id];
    const tea = f.tea.map(t => h("li", {}, play(s, t.line) || h("i", { class: "dot" }), h("span", {}, cap(t.label)), h("b", {}, cap(t.text))));
    const checks = [...f.leaves.map(l => ({ ...l, level: LEAF })), ...f.nobody.map(x => ({ ...x, level: NOBODY, why: "" }))].slice(0, 5);
    const check = c => { const k = `${id}:${c.label}`, box = h("div", { class: "tick" }), note = h("p", { class: "small" });
      const draw = () => { const v = ticks.get(k); box.replaceChildren(...(c.level === NOBODY ? ASKED : TICKS).map(([val, t]) => h("button", { type: "button", "aria-pressed": String(v === val), onclick: () => { ticks.set(k, v === val ? null : val); draw(); } }, t)));
        note.textContent = c.level === LEAF && v === "yes" ? "You checked. Now it’s tea." : c.level === LEAF && v === "no" ? "You checked. We were wrong about this one." : ""; };
      draw(); return h("li", {}, h("span", { class: "lv" + (c.level === NOBODY ? " none" : "") }, c.level), h("p", { class: "q" }, cap(c.label)), c.why && h("p", { class: "small" }, c.why),
        (c.lines || []).map(at => play(s, at)), h("p", { class: "small" }, h("b", {}, "Check: "), c.test), box, note); };
    return h("details", { class: "byg-file", open: id === see[0] },
      h("summary", {}, h("b", {}, name(id)), r.amount && h("span", { class: "num" }, rupees(price(r)))),
      tea.length > 0 && [h("p", { class: "kick" }, TEA), h("ul", { class: "tea" }, tea)],
      checks.length > 0 && h("div", { class: "byg sun" }, h("h3", { class: "big2" }, "Prove it."), h("p", { class: "small" }, `${checks.length} ${checks.length === 1 ? "thing" : "things"} the phone couldn’t settle.`),
        h("ul", { class: "checks" }, checks.map(check)), h("p", { class: "small" }, "Visit as a normal customer. No recording, no going where you’re not let in, no pretending to be someone else.")),
      private_(s), h("button", { type: "button", class: "quiet", onclick: callOf(r) }, "Read the call")); };

  const cost = see.length > 0 && costs(s, see.map(id => rows[id]), name, go);
  return [verdict, picks, skip, ...(see.length ? see : b.places.slice(0, 2).map(p => p.id)).map(file), compare(b, rows, name), cost].filter(Boolean);
}

/** Only you see this: your own numbers, read from what you typed, never from the page data, never shared. */
function private_(s) {
  const aim = s.details.budget, top = s.plan?.limit ?? s.details.limit;
  if (!aim && !top) return null;
  return h("div", { class: "mine" }, h("p", { class: "kick" }, "Only you see this"),
    aim && h("p", { class: "line" }, h("span", {}, "Start at"), h("b", {}, rupees(aim))), top && h("p", { class: "line" }, h("span", {}, "Walk away above"), h("b", {}, rupees(top))));
}

/** A month really costs: the price they said, plus your own travel if you type it. Empty is not counted. */
function costs(s, picks, name, go) {
  if (!go || picks.length < 1) return null;
  const travel = store(s.id + ":travel"), cells = [];
  const sum = picks.map(r => h("b", { class: "num" }));
  const draw = () => picks.forEach((r, i) => { const t = +(travel.get(r.place.id) || 0); sum[i].textContent = rupees((r.to_compare ?? r.amount) + t) + (r.charges_clear === false ? " + extra" : ""); });
  for (const [i, r] of picks.entries()) cells.push(h("label", {}, h("span", {}, name(r.place.id)), h("input", { type: "number", inputmode: "numeric", min: 0, placeholder: "Travel a month", value: travel.get(r.place.id) || "", oninput: e => { travel.set(r.place.id, e.target.value); draw(); } }), sum[i]));
  draw();
  return h("section", { class: "byg pink" }, h("h2", { class: "huge" }, h("span", {}, "What a month"), h("span", {}, "really costs.")),
    h("div", { class: "cost" }, cells), h("p", { class: "small" }, "The price they said, plus the travel you type. Leave it empty and it isn’t counted. Your travel stays on this phone."));
}

/** One detail across every place that gave a price. Only what they said; a detail said two ways reads "Said two things". */
function compare(b, rows, name) {
  const places = b.places.filter(p => rows[p.id].amount);
  if (places.length < 2) return null;
  const labels = [...new Set(places.flatMap(p => p.tea.map(t => t.label)))].filter(l => l !== "Visit time");
  const cell = (p, label) => { const t = p.tea.find(x => x.label === label); return t ? cap(t.text) : p.leaves.some(x => x.label === label) ? "Said two things" : "Didn’t say"; };
  return h("section", { class: "byg" }, h("p", { class: "kick" }, "Side by side"), h("div", { class: "cmp" }, h("table", {},
    h("thead", {}, h("tr", {}, h("th", {}, ""), places.map(p => h("th", { scope: "col" }, name(p.id))))),
    h("tbody", {}, h("tr", {}, h("th", { scope: "row" }, "Price"), places.map(p => h("td", { class: "num" }, rupees(rows[p.id].to_compare ?? rows[p.id].amount), !rows[p.id].firm && h("small", {}, " not promised")))),
      labels.map(l => h("tr", {}, h("th", { scope: "row" }, cap(l)), places.map(p => { const v = cell(p, l); return h("td", { class: v === "Didn’t say" ? "mute" : "" }, v); })))))));
}
