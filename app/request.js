// Editable rows for the request and its call questions.
import { h, icon, api, busy, panel, rupees } from "./ui.js";
import { state } from "./app.js";

/** With a number of people or jobs, a price is for each of them or for all together, and always says which. */
const whose = (d, per = d.per) => !d.count ? PER[per] : `${/^(month|day|visit)$/.test(per) ? PER[per] + " " : ""}${unsure(d) ? "" : d.budget_for_all ? `for all ${d.count}` : "each"}`;
/** The price is for each or for all of them, and nobody has said which. No call begins before that. */
export const unsure = d => !!(d.ask_price && d.count && d.budget && d.budget_for_all == null);
const PER = { job: "in total", month: "a month", day: "a day", visit: "a visit", piece: "each" };

function shortQuestions(questions) {
  const short = questions.map(q => {
    const t = q.trim().replace(/[?.!]+$/, "");
    if (/\bdeposit\b/i.test(t)) return "deposit";
    if (/\b(?:come and see|see it|visit(?:ing)?)\b/i.test(t)) return "visit time";
    if (/\b(?:night|gate|curfew|timings?|late)\b/i.test(t)) return "night timings";
    if (/\bwarrant(?:y|ee)\b/i.test(t)) return "warranty";
    if (/\bnotice\b/i.test(t)) return "notice period";
    if (/\bwi-?fi|internet\b/i.test(t)) return "Wi-Fi";
    if (/\bparking\b/i.test(t)) return "parking";
    if (/\blaundry|washing\b/i.test(t)) return "laundry";
    if (/\belectricity|current bill\b/i.test(t)) return "electricity";
    if (/\bwater\b/i.test(t)) return "water";
    if (/\bcleaning\b/i.test(t)) return "cleaning";
    return t.replace(/^(?:is there (?:a |an |any )?|are there (?:any )?|do you (?:have |allow |give |provide |charge )?(?:a |an |any )?|can (?:i |we |someone )|what(?:'s|’s| is| are) (?:the |your )?|when (?:can |is )(?:i |we |someone )?|does it (?:have |include )?)/i, "").trim();
  }).filter(Boolean);
  const unique = [...new Set(short)];
  const text = unique.map((s, i) => i ? s[0].toLowerCase() + s.slice(1) : s[0].toUpperCase() + s.slice(1)).join(", ");
  return text || questions.join(", ");
}

export function summary(d, edit) {
  const row = (key, label, value, hint = "Add", valueClass = "") => h("button", { type: "button", class: "detail-row", onclick: () => edit(key) },
    h("span", {}, label), h("span", { class: (value ? "value" : "hint") + (valueClass ? " " + valueClass : "") }, value || hint), icon("next"));
  const about = [d.who, d.about, ...d.basics.map(b => b.answer)].filter(Boolean).join(", ");
  const quote = d.own_quote;
  const more = [
    d.questions.length < 6 && row("questions", "Add a question", "", ""),
    d.ask_price && row("quote", "I already have a quote", quote && [rupees(quote.amount), quote.what, quote.covers].filter(Boolean).join(" · ")),
    row("about", "About you", about),
  ].filter(Boolean);
  const brief = h("div", { class: "brief" },
    h("b", {}, d.want),
    h("span", {}, [d.area || "Set area", d.when, d.count && `For ${d.count}`].filter(Boolean).join(" · ")),
    d.ask_price && d.budget && h("span", {}, "Budget ", rupees(d.budget), " ", whose(d)),
    d.ask_price && d.must.length > 0 && h("span", {}, "Must include ", d.must.join(", ")),
    d.questions.length > 0 && h("span", {}, "Ask about ", shortQuestions(d.questions)));
  const editAll = h("button", { type: "button", class: "edit-request", "aria-expanded": "false" }, "Edit");
  editAll.onclick = () => {
    const open = editAll.getAttribute("aria-expanded") === "true";
    editAll.setAttribute("aria-expanded", String(!open));
    editAll.textContent = open ? "Edit" : "Done";
  };
  return h("section", { class: "summary", "aria-label": "Your request" },
    h("div", { class: "summary-head" }, brief, editAll),
    row("want", "What", d.want), row("area", "Where", d.area, "Set area"), row("when", "When", d.when),
    d.ask_price && row("price", "Budget", d.budget && `${rupees(d.budget)} ${whose(d)}`),
    d.ask_price && row("must", "Must have", d.must.join(", ")),
    d.questions.length > 0 && row("questions", "Questions", shortQuestions(d.questions), "Add", "two-lines"),
    d.ask_price && row("price", "Your top price (kept private)", d.limit && "Set"),
    d.ask_price && (state.status.groups || d.count) && row("count", "How many", d.count),
    more.length > 0 && h("details", { class: "summary-more fold" }, h("summary", {}, "More"), h("div", { class: "more-rows" }, more)));
}

/** A photo, made smaller before it is sent. Drawing it again also drops where and when it was taken. */
async function smaller(file) {
  const picture = file.type !== "application/pdf" && await createImageBitmap(file).catch(() => null);
  if (!picture) return file;
  const k = Math.min(1, 2200 / Math.max(picture.width, picture.height)), sheet = h("canvas", { width: Math.round(picture.width * k), height: Math.round(picture.height * k) }), pen = sheet.getContext("2d");
  pen.fillStyle = "#fff"; pen.fillRect(0, 0, sheet.width, sheet.height); pen.drawImage(picture, 0, 0, sheet.width, sheet.height);
  return new Promise(done => sheet.toBlob(small => done(small || file), "image/jpeg", .85));
}

/** A quote the user already has: typed or read from a photo, then shown to check. Only what they confirm is saved. */
function quote(d, save) {
  panel("A quote you have", close => {
    const inside = h("div", { class: "stack" });
    const check = q => {
      const amount = number(q.amount, { required: true }), what = text(q.what || "", { maxLength: 80 }), covers = text(q.covers || "", { maxLength: 160 }), from = text(q.from || "", { maxLength: 60 }), date = h("input", { type: "date", value: q.date || "" });
      inside.replaceChildren(h("form", { class: "stack", onsubmit: e => { e.preventDefault(); close(); save({ own_quote: { amount: Math.round(+amount.value), what: what.value.trim(), covers: covers.value.trim(), from: from.value.trim(), date: date.value } }); } },
        h("p", { class: "mute" }, "Check it and change anything that is wrong. It is used only if you say so."),
        money("Price", amount), h("label", { class: "field" }, "For what", what), h("label", { class: "field" }, "What the price includes", covers), h("label", { class: "field" }, "From whom (optional)", from), h("label", { class: "field" }, "Date (optional)", date),
        h("button", { class: "main" }, "Use this quote"),
        d.own_quote ? h("button", { type: "button", class: "quiet mute", onclick: () => { close(); save({ own_quote: null }); } }, "Remove the quote") : h("button", { type: "button", class: "quiet mute", onclick: ask }, "Start again")));
      amount.focus();
    };
    const ask = () => {
      const wrong = h("p", { class: "error", role: "alert", hidden: true });
      const read = (button, path, body) => busy(button, wrong, async () => { const got = await api(path, "POST", await body()); if (inside.isConnected) check(got); });
      const said = h("textarea", { rows: 2, maxLength: 800, placeholder: "Geyser guy said 1,800, visit included", "aria-label": "What you were quoted" });
      const go = h("button", { class: "main" }, h("span", {}, "Read it"));
      const file = h("input", { type: "file", accept: "image/jpeg,image/png,image/webp,application/pdf", hidden: true, onchange: () => { const chosen = file.files[0]; file.value = ""; if (chosen) read(add, "quote/photo", () => smaller(chosen)); } });
      const add = h("button", { type: "button", onclick: () => file.click() }, h("span", {}, "Add a photo or PDF of the bill"));
      inside.replaceChildren(h("form", { class: "stack", onsubmit: e => { e.preventDefault(); if (said.value.trim().length < 3) return said.focus(); read(go, "quote/typed", () => ({ request: said.value.trim() })); } }, said, go),
        h("div", { class: "stack" }, add, file, h("p", { class: "small mute" }, "One page, up to 5 MB. The photo goes to Sarvam to be read. We don’t keep it; Sarvam keeps uploads for up to 45 days.")),
        wrong, h("button", { type: "button", class: "quiet mute", onclick: () => check({}) }, "Fill it in myself"));
    };
    d.own_quote ? check(d.own_quote) : ask();
    return inside;
  });
}

const text = (value, props) => h("input", { type: "text", value, ...props });
const number = (value, props) => h("input", { type: "number", min: 1, max: 9999999, inputMode: "numeric", value: value ?? "", placeholder: "0", ...props });
const money = (label, input, hint) => h("label", { class: "sum" }, h("span", {}, label), h("span", { class: "figure" }, "₹", input), hint && h("small", {}, hint));

function several(values, most, placeholder) {
  const list = h("ul", { class: "several" }), box = text("", { maxLength: 120, placeholder, "aria-label": placeholder }), items = [...values];
  const draw = () => { list.replaceChildren(...items.map((v, i) => h("li", {}, h("span", {}, v), h("button", { type: "button", class: "round quiet", "aria-label": `Remove ${v}`, onclick: () => { items.splice(i, 1); draw(); box.focus(); } }, icon("x"))))); add.hidden = items.length >= most; };
  const put = () => { const v = box.value.trim(); if (v && items.length < most) { items.push(v); box.value = ""; draw(); } };
  const add = h("div", { class: "line" }, box, h("button", { type: "button", class: "quiet", onclick: () => { put(); box.focus(); } }, "Add"));
  box.onkeydown = e => { if (e.key === "Enter" && box.value.trim()) { e.preventDefault(); put(); } };
  draw();
  return { el: h("div", { class: "stack" }, list, add), values: () => { put(); return items; } };
}

/** Change one part. `save` gets only what changed. */
export function change(key, d, save) {
  if (key === "quote") return quote(d, save);
  const EDIT = {
    want: ["What do you need?", () => { const a = text(d.want, { maxLength: 120, required: true, "aria-label": "What you need" }), b = text(d.place_type, { maxLength: 80, "aria-label": "Kind of place" }); return [[a, h("label", { class: "field" }, "Who to phone", b)], () => ({ want: a.value.trim(), place_type: b.value.trim() })]; }],
    area: ["Which area?", () => { const a = text(d.area, { maxLength: 80, required: true, "aria-label": "Area" }); return [a, () => ({ area: a.value.trim() })]; }],
    when: ["When?", () => { const a = text(d.when, { maxLength: 120, placeholder: "By Friday", "aria-label": "When" }); return [[a, h("div", { class: "row" }, ["today", "tomorrow", "this week", "this weekend"].map(x => h("button", { type: "button", class: "chip", onclick: () => { a.value = x; a.form.requestSubmit(); } }, x[0].toUpperCase() + x.slice(1))))], () => ({ when: a.value.trim() })]; }],
    must: ["What must the price include?", () => { const a = several(d.must, 3, "For example delivery"); return [[h("p", { class: "mute" }, "Some places charge extra for these, so each one is asked."), a.el], () => ({ must: a.values() })]; }],
    count: ["For how many?", () => { const a = number(d.count, { min: 2, max: 50, placeholder: "3", "aria-label": "How many people or jobs" }); return [[h("p", { class: "mute" }, "For example 3 people or 2 ACs. It asks for a lower price each. Leave it empty for one."), a], () => ({ count: +a.value > 1 ? Math.round(+a.value) : null, budget_for_all: +a.value > 1 && d.count ? d.budget_for_all : null })]; }],
    questions: ["What else should it ask?", () => { const a = several(d.questions, 6, "Is there a warranty?"); return [[h("p", { class: "mute" }, d.ask_price ? "The price and any extra charges are always asked." : "Every place is asked these."), a.el], () => ({ questions: a.values() })]; }],
    about: ["What may it tell them?", () => {
      const a = text(d.who, { maxLength: 20 }), b = text(d.about, { maxLength: 200 }), rest = d.basics.map(x => text(x.answer, { maxLength: 160 }));
      return [[h("p", { class: "mute" }, "Leave out phone numbers, prices and your exact address."), h("label", { class: "field" }, "First name", a), h("label", { class: "field" }, "Something useful to mention", b), d.basics.map((x, i) => h("label", { class: "field" }, x.ask, rest[i]))],
        () => ({ who: a.value.trim(), about: b.value.trim(), basics: d.basics.map((x, i) => ({ ...x, answer: rest[i].value.trim() })) })];
    }],
    price: ["Price", () => {
      const a = number(d.budget), b = number(d.limit), num = x => x.value ? Math.round(+x.value) : null, bargain = h("input", { type: "checkbox", class: "switch", checked: d.bargain });
      let per = d.per; const pers = h("div", { class: "row" }, Object.entries(PER).filter(([k]) => !d.count || k !== "piece" || per === k).map(([k, v]) => h("button", { type: "button", class: "chip", "aria-pressed": String(k === per), onclick: e => { per = k; [...pers.children].forEach(x => x.setAttribute("aria-pressed", String(x === e.currentTarget))); } }, d.count && k === "job" ? "one time" : v)));
      let all = d.budget_for_all; const both = d.count && h("div", { class: "row" }, [[false, "For each"], [true, `For all ${d.count}`]].map(([v, name]) => h("button", { type: "button", class: "chip", "aria-pressed": String(v === all), onclick: e => { all = v; [...both.children].forEach(x => x.setAttribute("aria-pressed", String(x === e.currentTarget))); } }, name)));
      return [[h("div", { class: "sums" }, money("Aim for", a, "It may say this while bargaining."), money("Never above", b, "Private. No place is ever told.")), both, pers, h("label", { class: "row apart" }, "Bargain for less", bargain)],
        () => ({ budget: num(a), limit: num(b), per, budget_for_all: d.count ? all : null, bargain: bargain.checked }), () => d.count && num(a) && all == null ? `Say if it is for each or for all ${d.count}.` : num(b) && !num(a) ? "Give a price to aim for too." : num(b) && num(b) <= num(a) ? "The top price has to be more than the one you aim for." : ""];
    }],
  };
  const [title, make] = EDIT[key], [body, read, bad] = make();
  const { box } = panel(title, close => {
    const wrong = h("p", { class: "error", role: "alert", hidden: true });
    return h("form", { class: "stack", onsubmit: e => { e.preventDefault(); const why = bad?.(); if (why) { wrong.textContent = why; wrong.hidden = false; return; } close(); save(read()); } }, body, wrong, h("button", { class: "main" }, "Done"));
  });
  const box1 = box.querySelector("form input"); box1?.focus(); box1?.select?.();
}
