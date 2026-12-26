// The request as one sentence. Every part of it can be tapped and changed.
import { h, icon, api, busy, panel, rupees } from "./ui.js";
import { state } from "./app.js";

/** With a number of people or jobs, a price is for each of them or for all together, and always says which. */
const whose = (d, per = d.per) => !d.count ? PER[per] : `${/^(month|day|visit)$/.test(per) ? PER[per] + " " : ""}${unsure(d) ? "" : d.budget_for_all ? `for all ${d.count}` : "each"}`;
/** The price is for each or for all of them, and nobody has said which. No call begins before that. */
export const unsure = d => !!(d.ask_price && d.count && d.budget && d.budget_for_all == null);
export const PER = { job: "in total", month: "a month", day: "a day", visit: "a visit", piece: "each" };

/** A piece of running text that works like a button. A real button cannot break across lines. */
export const tap = (text, label, onclick) => h("span", { role: "button", tabindex: 0, class: "part", "aria-label": label, onclick, onkeydown: e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onclick(); } } }, text);

const listed = a => a.length < 2 ? a[0] : a.slice(0, -1).join(", ") + " and " + a.at(-1);
export const topic = q => { const t = q.replace(/\?+$/, ""), m = /^(?:how much is|what is|what about|can you tell me|tell me about|what are) (?:the |your )?(.+)$/i.exec(t); return m ? m[1] : t[0].toLowerCase() + t.slice(1); };

export function sentence(d, edit) {
  const part = (key, text, label) => tap(text, `${label}: ${text}. Change`, () => edit(key));
  // "PG room with food from 5 January" already has the day and the food in it: they are not said twice
  const has = x => !!x && d.want.toLowerCase().includes(x.toLowerCase().trim()), inWant = has(d.area), must = d.must.filter(x => !has(x));
  return [
    h("h1", { class: "sentence" }, part("want", d.want, "What"), !inWant && [" in ", d.area ? part("area", d.area, "Area") : tap("which area?", "Set the area", () => document.getElementById("where")?.focus())],
      d.when && !has(d.when) && [", ", part("when", d.when, "When")], d.ask_price && must.length > 0 && [", including ", part("must", listed(must), "Must be in the price")],
      d.ask_price && d.budget && [", around ", part("price", `${rupees(d.budget)} ${whose(d)}`.trim(), "Price")], "."),
    h("p", { class: "also" }, [
      d.ask_price && d.for_one && h("span", {}, icon("tick"), d.for_one),
      d.ask_price && d.count && h("span", {}, icon("tick"), part("count", `For ${d.count}`, "How many"), d.bargain ? ", so it asks for a lower price each" : ", and it asks the price for each"),
      d.ask_price && d.limit && h("span", {}, icon("lock"), part("price", `Up to ${rupees(d.limit)}${d.count ? " " + whose(d) : ""}`, "Top price"), ", kept private"),
      d.questions.length > 0 && h("span", {}, icon("ask"), "Asks: ", part("questions", d.questions.map(topic).filter((t, i, all) => all.findIndex(x => x.replace(/s$/, "") === t.replace(/s$/, "")) === i).join(", "), "Questions")),
      (d.about || d.who || d.basics.some(b => b.answer)) && h("span", {}, icon("tick"), "Tells them: ", part("about", [d.who && `for ${d.who}`, d.about.replace(/\.$/, ""), ...d.basics.map(b => b.answer && `${b.label.toLowerCase()}: ${b.answer}`)].filter(Boolean).join(", "), "About you")),
      d.ask_price && !d.bargain && h("span", {}, part("price", "Will not bargain", "Bargaining")),
    ].filter(Boolean)),
    d.ask_price && h("p", { class: "also" }, d.own_quote
      ? h("span", {}, icon("tick"), "Your quote: ", part("quote", [rupees(d.own_quote.amount), d.own_quote.what, d.own_quote.covers, d.own_quote.from && `from ${d.own_quote.from}`].filter(Boolean).join(", "), "Your quote"), quoteNote())
      : h("span", {}, icon("plus"), tap("I already have a quote", "Add a quote you already have", () => edit("quote")))),
  ];
}

/** Why the calls don't use all of the quote. The server says so once it has read the new details. */
function quoteNote() {
  const note = h("small", { class: "note", role: "status" }), fill = () => { note.textContent = state.prep?.state === "ready" && state.search?.own_quote_note || ""; };
  fill(); state.prep?.done?.then(fill);
  return note;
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
