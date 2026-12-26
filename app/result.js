// One answer first. Everything else comes after it.
import { h, icon, api, panel, copy, rupees } from "./ui.js";
import { face } from "./faces.js";
import { realPlaces } from "./places.js";
import { sharing } from "./card.js";
import { hear, readCall, tag, wire } from "./talk.js";

const cap = t => t ? t[0].toUpperCase() + t.slice(1) : t;
const none = t => /^none$/i.test(t || "");

/** What was said about one offer: what is in the price, what is not, and what nobody mentioned. */
function facts(s, r) {
  const yes = [], other = [], silent = [];
  const [inside, outside] = [/(?:^|, )including ([^]*?)(?=, not including|$)/.exec(r.covers_text || ""), /not including (.+)$/.exec(r.covers_text || "")];
  if (inside) yes.push(cap(inside[1]) + " included");
  if (outside) other.push([cap(outside[1]), "Not in this price"]);
  for (const u of r.usual || []) u.state === "included" ? yes.push(u.label + " included") : u.state === "extra" ? other.push([u.label, "Extra"]) : u.state === "none" ? other.push([u.label, "Not offered"]) : silent.push(u.label.toLowerCase());
  if (r.amount) none(r.other_charges) ? yes.push("They said nothing is extra") : r.other_charges ? other.push(["Extra", cap(r.other_charges)]) : silent.push("other charges");
  for (const a of s.plan.asks.filter(a => a.optional)) r.answers[a.label] ? other.push([a.label, cap(r.answers[a.label])]) : silent.push(a.label.toLowerCase());
  const planned = new Set(s.plan.asks.map(a => a.label));                          // and what you added during the call
  for (const n of s.rounds[r.round]?.calls.find(c => c.id === r.place.id)?.nudges || []) if (n.kind === "ask" && !planned.has(n.label)) { planned.add(n.label); if (r.answers[n.label]) other.push([n.label, cap(r.answers[n.label])]); else if (n.state !== "left_out") silent.push(n.label.toLowerCase()); }
  return { yes, other, silent };
}
const factList = f => [f.yes.length > 0 && h("ul", { class: "ticks" }, f.yes.map(t => h("li", {}, icon("tick"), t))), f.other.length > 0 && h("dl", { class: "facts" }, f.other.map(([k, v]) => h("div", {}, h("dt", {}, k), h("dd", {}, v)))),
  f.silent.length > 0 && h("p", { class: "silent" }, h("b", {}, "Not mentioned: "), f.silent.join(", "), ". Ask before you pay.")];

export function result(s, { short, live, onCalls, onSaved }) {
  const rows = s.results, best = s.best, won = best && rows.find(r => r.place.id === best.place), priced = won?.amount;
  const callOf = r => { const c = s.rounds[r.round].calls.find(c => c.id === r.place.id); return () => readCall(s, r.round, c, short(c.name)); };
  const slot = h("div", { class: "slot" }), total = r => r.to_compare ?? r.amount, per = r => r.amount_text.replace(/^[^\d₹]*₹?[\d,]+\s*/, "");
  const off = priced ? Math.max(0, won.first_amount - total(won)) : 0, name = won && short(won.place.name);

  const words = priced ? [
    h("div", { class: "who" }, slot, h("h1", {}, won.firm ? name : h("span", {}, name, h("small", {}, "Lowest price named, not promised")))),
    h("p", { class: "total" }, rupees(total(won)), h("small", {}, per(won))),
    h("p", { class: "below" }, off > 0 ? [h("s", {}, rupees(won.first_amount)), ` ${rupees(off)} less than they first asked `] : "Their first price ", tag(won.kind)),
  ] : [won && h("div", { class: "who" }, slot, h("h1", {}, name)), h("h1", { class: won ? "plain" : "" }, best ? best.title : "No call was finished."), best && h("p", { class: "below" }, tag(best.kind))];

  const again = rows.filter(r => r.to_compare && r.available), share = async () => {
    if (priced) return sharing({ title: s.title, per: per(won), off, first: won.first_amount, practice: won.kind === "practice", rows: [won, ...rows.filter(r => r !== won && r.kind === won.kind && r.available)].map(r => ({ id: r.place.id, kind: r.kind, name: short(r.place.name), price: r.amount ? total(r) : null })) }, s.summary);
    if (navigator.share) return navigator.share({ title: s.title, text: s.summary }).catch(() => {});
    copy(s.summary, "Copied, ready to paste");
  };
  const why = !priced && (rows.length ? best?.detail : "The calls ended before anyone answered.");
  const rest = rows.filter(r => r !== won), offers = rest.filter(r => r.available && (r.amount || !s.details.ask_price)), no = rest.filter(r => !offers.includes(r));
  const groups = [["Real people", "person"], ["Practice owners", "practice"]].map(([t, k]) => [t, offers.filter(r => r.kind === k)]).filter(g => g[1].length);
  const asked = rows.map(r => [short(r.place.name), [...new Set((r.asked_you || []).map(q => (q.match(/[^.!?]*\?/g) || [q]).join(" ").trim()))]]).filter(a => a[1].length);      // only the question, not all they said
  const reply = won?.reply;

  const offer = r => h("li", {}, h("details", {}, h("summary", {}, face(r.place.id, r.kind, r.place.name), h("span", { class: "grow" }, h("b", {}, short(r.place.name)), h("small", {}, r.amount ? r.firm ? "Agreed" : "Not promised" : "Said yes")), r.amount && h("span", { class: "cost" }, r.came_down && h("s", {}, rupees(r.first_amount)), h("b", {}, rupees(total(r))))),
    h("div", { class: "stack" }, factList(facts(s, r)), h("button", { type: "button", class: "quiet", onclick: callOf(r) }, "Read the call"))));

  const body = [
    h("p", { class: "label" }, s.title),
    why && h("p", {}, why),
    won && factList(facts(s, won)),
    reply && h("blockquote", {}, h("p", { lang: "mul" }, `“${reply.said}”`), reply.en && reply.en !== reply.said && h("p", { class: "en" }, reply.en), h("footer", {}, `${name}, when the price was read back `, reply.clip && hear(async () => reply.clip))),
    h("div", { class: "acts" }, best?.place && h("button", { type: "button", class: "main", onclick: async e => { const b = e.currentTarget; b.setAttribute("aria-busy", "true"); await share(); b.removeAttribute("aria-busy"); } }, icon("share"), "Share"), live && again.length > 0 && s.rounds.length < 5 && h("button", { type: "button", onclick: () => bargain(s, again, total, short, onCalls) }, "Bargain again"), won && h("button", { type: "button", class: "quiet", onclick: callOf(won) }, "Read the call"),
      !rows.some(r => r.available) && h("a", { class: "button main", href: "#/" }, "Try another request")),
    best?.kind === "practice" && h("p", { class: "small mute" }, "Practice owners are AI and their prices are made up. This is not a real offer."),
    (offers.length > 0 || no.length > 0) && h("details", { class: "rest", open: !won || matchMedia("(min-width:900px)").matches }, h("summary", {}, h("span", {}, won ? `The other ${rest.length === 1 ? "place" : rest.length + " places"}` : "What each one said"), icon("next")),
      groups.map(([t, g]) => [groups.length > 1 && h("h3", {}, t), h("ul", { class: "offers" }, g.map(offer))]),
      no.length > 0 && h("ul", { class: "offers no" }, no.map(r => h("li", {}, h("button", { type: "button", onclick: callOf(r) }, face(r.place.id, r.kind, r.place.name), h("span", { class: "grow" }, h("b", {}, short(r.place.name)), h("small", {}, r.available === false && r.instead ? `Can’t, but offered ${r.instead}` : wire.ended(r.outcome)))))))),
    asked.length > 0 && h("section", { class: "stack" }, h("h3", {}, "They asked, and it didn’t know"), h("ul", { class: "plainlist" }, asked.map(([n, all]) => h("li", {}, h("b", {}, n), all.map(q => h("div", { class: "mute" }, q)))))),
    h("button", { type: "button", class: "whom", onclick: () => realPlaces(s, onSaved) }, h("span", {}, h("b", {}, "Ring real places yourself"), h("small", {}, "Numbers near you, in Hyderabad")), icon("next")),
  ];
  return { words, body, slot, win: won?.place.id, happy: won?.firm };
}

/** Ring them back with a new number. */
function bargain(s, rows, total, short, onCalls) {
  const cheapest = Math.min(...rows.map(total)), limit = s.details.limit || Infinity, step = cheapest >= 5000 ? 100 : cheapest >= 1000 ? 50 : cheapest >= 200 ? 10 : 1;
  const most = Math.min(cheapest, limit) - 1, least = Math.max(1, Math.round(cheapest * .6 / step) * step), round = n => Math.min(most, Math.max(least, Math.round(n / step) * step));
  let target = round(cheapest * .93); const chosen = new Set(rows.map(r => r.place.id));
  panel("Bargain again", close => {
    const big = h("output", { class: "target" }), off = h("p", { class: "mute" }), slide = h("input", { type: "range", min: least, max: most, step: 1, "aria-label": "New price to aim for" }), wrong = h("p", { class: "error", role: "alert", hidden: true }), go = h("button", { class: "main big" });
    const draw = () => { big.textContent = rupees(target); slide.value = target; slide.setAttribute("aria-valuetext", rupees(target)); slide.style.setProperty("--at", `${(target - least) / (most - least) * 100}%`); off.textContent = `${rupees(cheapest - target)} below the best price so far. They may be told this number.`; go.textContent = chosen.size ? `Ring ${chosen.size === 1 ? "it" : chosen.size} back` : "Choose who to ring"; go.disabled = !chosen.size; };
    const move = by => () => { target = round(target + by); draw(); };
    slide.oninput = () => { target = round(+slide.value); draw(); }; draw();
    return h("form", { class: "stack loose", onsubmit: async e => { e.preventDefault(); go.disabled = true; go.setAttribute("aria-busy", "true"); wrong.hidden = true;
      try { const next = await api(`searches/${s.id}/again`, "POST", { target, places: [...chosen] }); close(); onCalls(next); } catch (x) { wrong.textContent = x.message; wrong.hidden = false; } go.disabled = false; go.removeAttribute("aria-busy"); } },
      h("div", { class: "aimfor" }, h("button", { type: "button", class: "round", "aria-label": "Lower", onclick: move(-step) }, "−"), big, h("button", { type: "button", class: "round", "aria-label": "Higher", onclick: move(step) }, "+")), slide, off,
      h("ul", { class: "people" }, rows.map(r => h("li", {}, h("label", {}, face(r.place.id, r.kind, r.place.name), h("span", { class: "grow" }, h("b", {}, short(r.place.name)), h("small", {}, rupees(total(r)))), h("input", { type: "checkbox", class: "switch", checked: true, onchange: e => { e.target.checked ? chosen.add(r.place.id) : chosen.delete(r.place.id); draw(); } }))))),
      rows.some(r => r.kind === "person") && h("p", { class: "small mute" }, "A real person gets a new link."), wrong, go);
  });
}
