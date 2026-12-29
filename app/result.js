// One answer first. Everything else comes after it.
import { h, icon, api, panel, copy, rupees, languages, unchecked } from "./ui.js";
import { calendar } from "./calendar.js";
import { sharing } from "./card.js";
import { hear, readCall, wire } from "./talk.js";
import { beforeYouGo, verdictWords } from "./before.js";

/** What the price leaves out, in few words: electricity by the meter, a joining fee, parts if they are needed. */
const apart = r => (r.separate || []).map(x => (x.per === "meter" ? "electricity" : x.name.toLowerCase()) + (x.amount ? ` ${rupees(x.amount)}` : "") + (x.per === "if" ? " if needed" : ""));
/** The answer read out, in the language of the person who asked. Made when it is asked for. */
function aloud(s) {
  const pick = h("select", { class: "lang", "aria-label": "Language to listen in" }, Object.entries(languages.names).map(([k, v]) => h("option", { value: k }, unchecked(k) ? `${v} (new)` : v)));
  pick.value = "en-IN"; try { if (languages.names[localStorage.lang]) pick.value = localStorage.lang; } catch {}
  return h("div", { class: "aloud" }, hear(async () => (await api(`searches/${s.id}/aloud`, "POST", { lang: pick.value })).clip, "Listen to the answer"), pick);
}

function nextSteps(s, won, share, { onFindReal, live, isPublic }) {
  const phone = won?.kind === "person" && (won.place.phone || s.rounds[won.round].calls.find(c => c.id === won.place.id)?.phone);
  const message = won?.kind === "person" && won.firm && won.amount &&
    `Hello, I’m following up about ${s.title}. You agreed to ${won.amount_text}${won.covers_text ? ", " + won.covers_text : ""}. Is that still available?`;
  const to = phone ? phone.replace(/^\+/, "") : "";
  const canFindReal = won?.kind === "practice" && live && !isPublic && onFindReal;
  const realLabel = s.details.area ? `Find real places in ${s.details.area}` : "Find real places";
  const times = s.results.flatMap(r => {
    const save = calendar(s, r);
    return save ? [{ r, save }] : [];
  });
  const saveDate = times.length === 1 ? times[0].save : times.length > 1 && (() => panel("Add to calendar", () =>
    h("div", { class: "stack" }, times.map(({ r, save }) =>
      h("button", { type: "button", onclick: save }, r.place.name, r.kind === "practice" && " · Practice")))));
  const hasMain = !!(canFindReal || message || phone || !won);
  return h("div", { class: "acts" },
    canFindReal && h("button", { type: "button", class: "main", onclick: () => onFindReal(s) }, realLabel),
    message && h("a", { class: "button main", href: `https://wa.me/${to}?text=${encodeURIComponent(message)}`, target: "_blank", rel: "noopener noreferrer" }, "Send on WhatsApp"),
    message && h("button", { type: "button", onclick: () => copy(message) }, icon("copy"), "Copy message"),
    phone && h("a", { class: "button" + (message ? "" : " main"), href: "tel:" + phone }, icon("phone"), "Call them"),
    !won && h("a", { class: "button main", href: "#/" }, "New search"),
    saveDate && h("button", { type: "button", onclick: saveDate }, "Add to calendar"),
    h("button", { type: "button", class: hasMain ? "" : "main", onclick: share }, icon("share"), "Share"));
}

export function result(s, { short, live, isPublic, onCalls, onFindReal }) {
  if (s.before?.mode === "find_out")
    return { words: verdictWords(s, short), body: [beforeYouGo(s, { short })] };
  const rows = s.results, best = s.best;
  const won = rows.find(r => r.place.id === (s.before ? s.before.see[0] : best?.place));
  const total = r => r.to_compare ?? r.amount;
  const callOf = r => () => {
    const c = s.rounds[r.round].calls.find(c => c.id === r.place.id);
    readCall(s, r.round, c, c.name);
  };
  const share = async () => {
    if (won?.amount && won.firm) {
      const per = won.amount_text.replace(/^[^\d₹]*₹?[\d,]+\s*/, "");
      const off = Math.max(0, won.first_amount - total(won));
      const group = [won, ...rows.filter(r => r !== won && r.kind === won.kind && r.available)];
      return sharing({ title: s.title, per, off, first: won.first_amount, practice: won.kind === "practice",
        apart: (won.separate || []).length ? `Separate: ${apart(won).join(", ")}` : "",
        rows: group.map(r => ({ id: r.place.id, kind: r.kind, name: r.place.name, price: r.amount ? total(r) : null,
  })) }, s.summary);
    }
    if (navigator.share) return navigator.share({ title: s.title, text: s.summary }).catch(() => {});
    copy(s.summary, "Copied, ready to paste");
  };
  const again = rows.filter(r => r.to_compare && r.available && r.kind === best?.kind &&
    !s.rounds[r.round].calls.some(c => c.id === r.place.id && c.dialled));
  const extra = [
    live && again.length > 0 && s.rounds.length < 5 && h("button", { type: "button", onclick: () => bargain(s, again, total, short, onCalls) }, "Bargain again"),
    best && aloud(s)
  ].filter(Boolean);
  const acts = best && nextSteps(s, won, share, { onFindReal, live, isPublic });
  const words = [...verdictWords(s, short), ...(won && acts ? [acts] : [])];
  if (s.before?.places.length) return { words, body: [beforeYouGo(s, { short, callOf, acts: won ? null : acts, extra })] };
  return { words, body: [!won && acts, rows.length > 0 && h("ul", { class: "people" }, rows.map(r =>
    h("li", {}, h("button", { class: "quiet", onclick: callOf(r) }, r.place.name, " · ", wire.ended(r.outcome))))),
    ...extra, !best && h("a", { href: "#/", class: "button main" }, "New search")] };
}

/** Ring them back with a new number. */
function bargain(s, rows, total, short, onCalls) {
  const cheapest = Math.min(...rows.map(total)), limit = s.plan.limit ?? (s.details.limit || Infinity), each = s.plan.count ? " each" : "", step = cheapest >= 5000 ? 100 : cheapest >= 1000 ? 50 : cheapest >= 200 ? 10 : 1;
  const most = Math.min(cheapest, limit) - 1, least = Math.max(1, Math.round(cheapest * .6 / step) * step), round = n => Math.min(most, Math.max(least, Math.round(n / step) * step));
  let target = round(cheapest * .93); const chosen = new Set(rows.map(r => r.place.id));
  panel("Bargain again", close => {
    const big = h("output", { class: "target" }), off = h("p", { class: "mute" }), slide = h("input", { type: "range", min: least, max: most, step: 1, "aria-label": "New price to aim for" }), wrong = h("p", { class: "error", role: "alert", hidden: true }), go = h("button", { class: "main big" });
    const draw = () => { big.textContent = rupees(target) + each; slide.value = target; slide.setAttribute("aria-valuetext", rupees(target)); slide.style.setProperty("--at", `${(target - least) / (most - least) * 100}%`); off.textContent = `${rupees(cheapest - target)} below the best price so far. They may be told this number.`; go.textContent = chosen.size ? `Ring ${chosen.size === 1 ? "it" : chosen.size} back` : "Choose who to ring"; go.disabled = !chosen.size; };
    const move = by => () => { target = round(target + by); draw(); };
    slide.oninput = () => { target = round(+slide.value); draw(); }; draw();
    return h("form", { class: "stack loose", onsubmit: async e => { e.preventDefault(); go.disabled = true; go.setAttribute("aria-busy", "true"); wrong.hidden = true;
      try { const next = await api(`searches/${s.id}/again`, "POST", { target, places: [...chosen] }); close(); onCalls(next); } catch (x) { wrong.textContent = x.message; wrong.hidden = false; } go.disabled = false; go.removeAttribute("aria-busy"); } },
      h("div", { class: "aimfor" }, h("button", { type: "button", class: "round", "aria-label": "Lower", onclick: move(-step) }, "−"), big, h("button", { type: "button", class: "round", "aria-label": "Higher", onclick: move(step) }, "+")), slide, off,
      h("ul", { class: "people" }, rows.map(r => h("li", {}, h("label", {}, h("span", { class: "grow" }, h("b", {}, short(r.place.name)), h("small", {}, rupees(total(r)))), h("input", { type: "checkbox", class: "switch", checked: true, onchange: e => { e.target.checked ? chosen.add(r.place.id) : chosen.delete(r.place.id); draw(); } }))))),
      rows.some(r => r.kind === "person") && h("p", { class: "small mute" }, "A real person gets a new link."), wrong, go);
  });
}
