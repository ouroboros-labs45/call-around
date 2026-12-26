// The request as one sentence. Every part of it can be tapped and changed.
import { h, icon, panel, rupees } from "./ui.js";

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
      d.ask_price && d.budget && [", around ", part("price", `${rupees(d.budget)} ${PER[d.per]}`, "Price")], "."),
    h("p", { class: "also" }, [
      d.ask_price && d.limit && h("span", {}, icon("lock"), part("price", `Up to ${rupees(d.limit)}`, "Top price"), ", kept private"),
      d.questions.length > 0 && h("span", {}, icon("ask"), "Asks: ", part("questions", d.questions.map(topic).filter((t, i, all) => all.findIndex(x => x.replace(/s$/, "") === t.replace(/s$/, "")) === i).join(", "), "Questions")),
      (d.about || d.who || d.basics.some(b => b.answer)) && h("span", {}, icon("tick"), "Tells them: ", part("about", [d.who && `for ${d.who}`, d.about.replace(/\.$/, ""), ...d.basics.map(b => b.answer && `${b.label.toLowerCase()}: ${b.answer}`)].filter(Boolean).join(", "), "About you")),
      d.ask_price && !d.bargain && h("span", {}, part("price", "Will not bargain", "Bargaining")),
    ].filter(Boolean)),
  ];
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
  const EDIT = {
    want: ["What do you need?", () => { const a = text(d.want, { maxLength: 120, required: true, "aria-label": "What you need" }), b = text(d.place_type, { maxLength: 80, "aria-label": "Kind of place" }); return [[a, h("label", { class: "field" }, "Who to phone", b)], () => ({ want: a.value.trim(), place_type: b.value.trim() })]; }],
    area: ["Which area?", () => { const a = text(d.area, { maxLength: 80, required: true, "aria-label": "Area" }); return [a, () => ({ area: a.value.trim() })]; }],
    when: ["When?", () => { const a = text(d.when, { maxLength: 120, placeholder: "By Friday", "aria-label": "When" }); return [[a, h("div", { class: "row" }, ["today", "tomorrow", "this week", "this weekend"].map(x => h("button", { type: "button", class: "chip", onclick: () => { a.value = x; a.form.requestSubmit(); } }, x[0].toUpperCase() + x.slice(1))))], () => ({ when: a.value.trim() })]; }],
    must: ["What must the price include?", () => { const a = several(d.must, 3, "For example delivery"); return [[h("p", { class: "mute" }, "Some places charge extra for these, so each one is asked."), a.el], () => ({ must: a.values() })]; }],
    questions: ["What else should it ask?", () => { const a = several(d.questions, 6, "Is there a warranty?"); return [[h("p", { class: "mute" }, d.ask_price ? "The price and any extra charges are always asked." : "Every place is asked these."), a.el], () => ({ questions: a.values() })]; }],
    about: ["What may it tell them?", () => {
      const a = text(d.who, { maxLength: 20 }), b = text(d.about, { maxLength: 200 }), rest = d.basics.map(x => text(x.answer, { maxLength: 160 }));
      return [[h("p", { class: "mute" }, "Leave out phone numbers, prices and your exact address."), h("label", { class: "field" }, "First name", a), h("label", { class: "field" }, "Something useful to mention", b), d.basics.map((x, i) => h("label", { class: "field" }, x.ask, rest[i]))],
        () => ({ who: a.value.trim(), about: b.value.trim(), basics: d.basics.map((x, i) => ({ ...x, answer: rest[i].value.trim() })) })];
    }],
    price: ["Price", () => {
      const a = number(d.budget), b = number(d.limit), num = x => x.value ? Math.round(+x.value) : null, bargain = h("input", { type: "checkbox", class: "switch", checked: d.bargain });
      let per = d.per; const pers = h("div", { class: "row" }, Object.entries(PER).map(([k, v]) => h("button", { type: "button", class: "chip", "aria-pressed": String(k === per), onclick: e => { per = k; [...pers.children].forEach(x => x.setAttribute("aria-pressed", String(x === e.currentTarget))); } }, v)));
      return [[h("div", { class: "sums" }, money("Aim for", a, "It may say this while bargaining."), money("Never above", b, "Private. No place is ever told.")), pers, h("label", { class: "row apart" }, "Bargain for less", bargain)],
        () => ({ budget: num(a), limit: num(b), per, bargain: bargain.checked }), () => num(b) && !num(a) ? "Give a price to aim for too." : num(b) && num(b) <= num(a) ? "The top price has to be more than the one you aim for." : ""];
    }],
  };
  const [title, make] = EDIT[key], [body, read, bad] = make();
  const { box } = panel(title, close => {
    const wrong = h("p", { class: "error", role: "alert", hidden: true });
    return h("form", { class: "stack", onsubmit: e => { e.preventDefault(); const why = bad?.(); if (why) { wrong.textContent = why; wrong.hidden = false; return; } close(); save(read()); } }, body, wrong, h("button", { class: "main" }, "Done"));
  });
  const box1 = box.querySelector("form input"); box1?.focus(); box1?.select?.();
}
