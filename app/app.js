import { h, icon, api, toast, copy, sure, busy, rupees, ago, Trouble } from "./ui.js";
import { openMic } from "./mic.js";

const main = document.getElementById("main");
const LANGS = { "hi-IN": "Hindi", "te-IN": "Telugu", "en-IN": "English" };
const PER = { job: "in total", month: "a month", day: "a day", visit: "a visit", piece: "each" };
let status = {}, search = null, socket = null, leave = null, screen = "";
const problem = () => h("p", { class: "error", role: "alert", hidden: true });
const field = (label, input, hint) => h("div", { class: "field" }, h("label", { htmlFor: input.id }, label), input.type === "number" ? h("div", { class: "money" }, input) : input, hint && h("small", {}, hint));
let ids = 0;
const input = (props) => h("input", { id: "f" + ++ids, type: "text", autocomplete: "off", ...props });
const go = hash => { location.hash = hash; };
const top = (back, text, title, ...more) => h("div", { class: "top" }, back && h("a", { class: "back", href: back }, "‹ " + text), h("h1", {}, title), ...more);

// ---- moving between screens ----

async function route() {
  leave?.(); leave = null;
  const [, a, b, c, d, e] = location.hash.split("/");
  document.querySelectorAll("[data-nav]").forEach(x => x.toggleAttribute("aria-current", (x.dataset.nav === "history") === (a === "history")));
  if (a !== "s") disconnect();
  const name = a === "s" ? `${b}/${c || ""}` : a || "home";
  const moved = name !== screen; screen = name;
  try {
    if (a === "history") await showHistory();
    else if (a === "s") await showSearch(b, c, d, e);
    else await showHome();
  } catch (error) {
    if (!(error instanceof Trouble)) console.error(error);
    main.replaceChildren(h("div", { class: "empty" }, h("h1", {}, "This didn’t open"), h("p", { class: "mute" }, error.message), h("a", { class: "button", href: "#/" }, "Start a new search")));
  }
  if (moved) { scrollTo(0, 0); main.focus({ preventScroll: true }); }
}
const waiting = () => main.replaceChildren(h("div", { class: "wait", "aria-label": "Loading" }, h("i"), h("i"), h("i")));

function disconnect() { const old = socket; socket = null; search = null; old?.close(); }

function connect(id) {
  if (socket?.id === id && socket.readyState <= 1) return;
  const old = socket;
  const mine = socket = new WebSocket(new URL("ws/searches/" + id, location.href.split("#")[0]).href.replace(/^http/, "ws"));
  old?.close();
  mine.id = id;
  mine.onmessage = event => {
    if (socket !== mine) return;
    const m = JSON.parse(event.data);
    if (m.type === "search") search = m.search;
    else {
      const calls = search.rounds.at(-1).calls, i = calls.findIndex(c => c.id === m.call.id);
      calls[i] = { ...m.call, link: calls[i].link };
    }
    dispatchEvent(new CustomEvent("moved", { detail: m }));
  };
  mine.onclose = () => { if (socket === mine) setTimeout(() => socket === mine && search && (socket = null, connect(id)), 1500); };
}

const STEPS = ["details", "who", "calls", "result", "places"];
async function showSearch(id, step, extra, round) {
  if (search?.id !== id) { waiting(); search = null; search = await api("searches/" + id); }
  if (!STEPS.includes(step)) return location.replace(`#/s/${id}/${search.step}`);
  if (step === "who" && !search.plan || (step === "calls" || step === "result") && !search.rounds.length) return location.replace(`#/s/${id}/${search.step}`);
  if ((step === "who" || step === "details") && search.rounds.length) return location.replace(`#/s/${id}/${search.step}`);
  if (step === "calls" || step === "result") connect(id);
  ({ details: showDetails, who: showWho, calls: showCalls, result: showResult, places: showPlaces })[step](extra, round);
}

// ---- 1. home ----

async function showHome() {
  waiting();
  const [now, past] = await Promise.all([api("status"), api("searches")]);
  status = now;
  const wrong = problem(), level = h("i"), meter = h("div", { class: "level", hidden: true }, level);
  const box = h("textarea", { id: "need", maxLength: 800, rows: 5, placeholder: "A tailor in Kondapur to stitch two blouses by Friday, around ₹1,200", "aria-label": "What do you need?" });
  const lang = h("select", { "aria-label": "Language you will speak" }, Object.entries(LANGS).map(([k, v]) => h("option", { value: k }, v)));
  try { lang.value = localStorage.lang || "en-IN"; } catch {}
  lang.onchange = () => { try { localStorage.lang = lang.value; } catch {} };
  const speak = h("button", { type: "button" }, icon("mic"), h("span", {}, "Speak"));
  const next = h("button", { class: "main" }, h("span", {}, "Continue"));

  let stop = null;
  speak.onclick = async () => {
    if (stop) return stop();
    wrong.hidden = true; speak.disabled = true;
    let mic, ear, over = false, said = box.value.trim(), timer;
    stop = () => {
      if (over) return;
      over = true; clearInterval(timer); mic?.stop(); stop = null;
      setTimeout(() => ear?.close(), 900);           // the last words are still on their way
      speak.classList.remove("live"); speak.replaceChildren(icon("mic"), h("span", {}, "Speak")); meter.hidden = true;
    };
    const fail = text => { stop?.(); wrong.textContent = text; wrong.hidden = false; };
    try {
      ear = new WebSocket(new URL("ws/dictate/" + lang.value, location.href.split("#")[0]).href.replace(/^http/, "ws"));
      ear.onmessage = e => {
        const m = JSON.parse(e.data), text = [said, m.text].filter(Boolean).join(" ");
        box.value = text; if (m.final) said = text;
      };
      ear.onclose = e => { if (!over) fail(e.code === 4402 ? "The spending limit is used up, so speaking is off. You can still type." : "Listening stopped. Check what was written, or try again."); };
      const opened = await openMic(pcm => ear.readyState === 1 && ear.send(pcm));
      if (over) return opened.stop();                // they left, or it failed, while the permission question was open
      mic = opened;
      speak.classList.add("live"); speak.replaceChildren(icon("stop"), h("span", {}, "Stop")); meter.hidden = false;
      timer = setInterval(() => level.style.width = mic.level() * 100 + "%", 100);
    } catch (error) { fail(error.message); }
    speak.disabled = false;
  };
  leave = () => stop?.();

  const form = h("form", { class: "stack", onsubmit: event => {
    event.preventDefault(); stop?.();
    if (box.value.trim().length < 3) { wrong.textContent = "Say what you need first."; wrong.hidden = false; return box.focus(); }
    busy(next, wrong, async () => {
      next.lastChild.textContent = "Reading it";
      try { search = await api("searches", "POST", { request: box.value.trim() }); go(`#/s/${search.id}/details`); }
      finally { next.lastChild.textContent = "Continue"; }
    });
  } },
    h("div", { class: "card ask" }, box, meter, h("div", { class: "row" }, speak, lang, next)), wrong);
  if (!status.live) { speak.disabled = next.disabled = true; }
  box.onkeydown = e => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) form.requestSubmit(); };

  main.replaceChildren(h("div", { class: "home" + (past.length ? " has" : "") },
    h("section", { class: "stack big" },
      h("div", { class: "stack tight" }, h("h1", {}, "What do you need?"), h("p", { class: "mute" }, "Say it once. It asks several places, bargains, and shows you who gave the best price.")),
      !status.live && h("div", { class: "note" }, h("b", {}, "Calls are off. "), status.key ? "Start the app with LIVE=1 to turn them on." : "Put your Sarvam key in the file .env, set LIVE=1 there, and start the app again.", " You can still open past searches."),
      form,
      h("p", { class: "small mute" }, "Not for medicines or emergencies. ", h("a", { href: "example/" }, "See an example"))),
    past.length > 0 && h("aside", { class: "stack" }, h("div", { class: "row apart" }, h("h2", {}, "Recent"), past.length > 4 && h("a", { href: "#/history", class: "small" }, "All searches")), h("ul", { class: "list" }, past.slice(0, 4).map(pastRow)))));
  if (matchMedia("(min-width:820px)").matches) box.focus();
}

const HOW = { details: "Not finished", who: "Calls not made yet", calls: "Calling now", result: "Finished" };
const pastRow = p => h("li", {}, h("a", { class: "call", href: `#/s/${p.id}`, style: "text-decoration:none;color:inherit" },
  h("span", { class: "grow" }, h("b", {}, p.title), h("span", { class: "small mute" }, p.answer || HOW[p.step])), h("span", { class: "small mute" }, ago(p.created))));

// ---- history ----

async function showHistory() {
  waiting();
  const draw = async () => {
    const past = await api("searches");
    main.replaceChildren(top(null, "", "History", h("p", { class: "mute" }, "Kept only on this computer.")),
      past.length ? h("ul", { class: "list" }, past.map(p => { const li = pastRow(p); li.className = "row"; li.style.flexWrap = "nowrap"; li.firstChild.classList.add("grow");
        li.append(h("button", { class: "icon plain", type: "button", "aria-label": `Delete ${p.title}`, style: "margin-right:8px", onclick: async () => {
          if (!await sure("Delete this search?", "Its transcripts, recordings and saved places are removed from this computer.", "Delete")) return;
          try { await api("searches/" + p.id, "DELETE"); toast("Deleted"); await draw(); } catch (e) { toast(e.message); }
        } }, icon("bin")))
        return li; }))
      : h("div", { class: "card empty" }, h("h2", {}, "Nothing here yet"), h("p", { class: "mute" }, "Your searches will be listed here."), h("a", { class: "button main", href: "#/" }, "New search")));
  };
  await draw();
}

// ---- 2. details ----

function lines(title, hint, values, most, placeholder, addText) {
  const box = h("div", { class: "items" }), add = h("button", { type: "button", class: "plain", style: "justify-self:start" }, icon("plus"), addText);
  const line = value => {
    const text = input({ value, maxLength: 120, placeholder, "aria-label": title });
    const row = h("div", { class: "row" }, h("span", { class: "grow" }, text), h("button", { type: "button", class: "icon plain", "aria-label": "Remove", onclick: () => { row.remove(); add.hidden = false; } }, icon("x")));
    box.append(row); add.hidden = box.children.length >= most;
    return text;
  };
  values.forEach(line);
  add.onclick = () => line("").focus();
  return { el: h("div", { class: "stack" }, h("p", { class: "small mute" }, hint), box, add), values: () => [...box.querySelectorAll("input")].map(x => x.value.trim()).filter(Boolean) };
}

// A part of the form. On a phone it is one line with what is filled in, and opens when tapped.
function part(title, short, body, open) {
  if (matchMedia("(min-width:820px)").matches) return { el: h("section", { class: "card stack" }, h("h2", {}, title), body), sum() {} };
  const text = h("span", { class: "small mute" });
  return { el: h("details", { class: "fold", open }, h("summary", {}, h("span", { class: "grow" }, h("b", {}, title), text), icon("next")), h("div", { class: "stack" }, body)), sum() { text.textContent = short(); } };
}

function showDetails() {
  const d = search.details, wrong = problem();
  const f = {
    want: input({ value: d.want, maxLength: 120 }), place_type: input({ value: d.place_type, maxLength: 80 }), area: input({ value: d.area, maxLength: 80, placeholder: "For example Ameerpet" }),
    when: input({ value: d.when, maxLength: 120, placeholder: "Any time" }), who: input({ value: d.who, maxLength: 20, placeholder: "First name only, if you like" }), about: input({ value: d.about, maxLength: 200 }),
    budget: input({ type: "number", min: 1, inputMode: "numeric", value: d.budget ?? "", placeholder: "Not set" }), limit: input({ type: "number", min: 1, inputMode: "numeric", value: d.limit ?? "", placeholder: "Not set" }),
    per: h("select", { id: "per" }, Object.entries(PER).map(([k, v]) => h("option", { value: k }, v))),
    bargain: h("input", { type: "checkbox", id: "bargain", checked: d.bargain }),
  };
  f.per.value = d.per;
  const must = lines("Must be in the price", "Every place is asked if its price has these in it.", d.must, 3, "For example delivery", "Add a must-have");
  const questions = lines("Ask every place", "Optional. The price and your must-haves are asked anyway.", d.questions, 6, "For example: Is there a warranty?", "Add a question");
  const basics = d.basics.map(b => ({ ...b, el: input({ value: b.answer, maxLength: 160, placeholder: "Leave empty to skip" }) }));
  const next = h("button", { class: "main" }, h("span", {}, "Continue"));
  const told = h("div", { class: "stack" });
  const num = x => x.value ? Math.round(Number(x.value)) : null;
  const preview = () => {
    const say = [f.want.value, f.area.value && "in " + f.area.value, f.when.value].filter(Boolean).join(", ");
    const facts = [f.who.value && `It is for ${f.who.value}`, f.about.value, ...basics.map(b => b.el.value && `${b.label}: ${b.el.value}`)].filter(Boolean);
    told.replaceChildren(h("p", {}, say || "Nothing yet"), facts.length > 0 && h("p", {}, facts.join(". ")),
      d.ask_price && num(f.budget) && f.bargain.checked && h("p", {}, `Your target, ${rupees(num(f.budget))} ${PER[f.per.value]}, while bargaining`),
      num(f.limit) && h("p", { class: "note row", style: "flex-wrap:nowrap;align-items:flex-start" }, icon("lock"), h("span", {}, `Your upper limit of ${rupees(num(f.limit))} is never told to anyone.`)));
  };
  const list = x => x.values().join(", ");
  const parts = [
    basics.length > 0 && { el: h("section", { class: "card stack" }, h("div", { class: "stack tight" }, h("h2", {}, "Places will probably ask"), h("p", { class: "small mute" }, "Answer what you can, so the call doesn’t get stuck.")), basics.map(b => field(b.ask, b.el))), sum() {} },
    part("What and where", () => [f.want.value, f.area.value || "area missing", f.when.value].filter(Boolean).join(" · "), [field("What you need", f.want), h("div", { class: "two" }, field("Area", f.area), field("When", f.when)), field("Kind of place to call", f.place_type)], !d.area),
    d.ask_price && part("Price", () => (num(f.budget) ? `Aim for ${rupees(num(f.budget))} ${PER[f.per.value]}` : "No target") + (num(f.limit) ? `, limit ${rupees(num(f.limit))}, private` : "") + (f.bargain.checked ? "" : ", no bargaining"),
      [h("div", { class: "two" }, field("Target price", f.budget, "What you hope to pay."), field("Upper limit", f.limit, "Private: the most you would pay. The caller leaves politely above it and never says it.")),
        h("div", { class: "two" }, field("The price is", f.per), h("label", { class: "row", htmlFor: "bargain", style: "align-self:end;min-height:46px;font-weight:400" }, f.bargain, "Bargain for a lower price"))]),
    d.ask_price && part("Must be in the price", () => list(must) || "Nothing", must.el),
    part("Ask every place", () => list(questions) || (d.ask_price ? "Only the price" : "Nothing yet"), questions.el),
    part("About you", () => [f.who.value, f.about.value].filter(Boolean).join(" · ") || "Nothing", [h("p", { class: "small mute" }, "Places may be told this. Leave out phone numbers, prices and your exact address."), h("div", { class: "two" }, field("Who it is for", f.who), field("Something useful to mention", f.about))]),
  ].filter(Boolean);
  const heard = part("What places may hear", () => "Read it before going on", told);
  const update = () => { preview(); [...parts, heard].forEach(p => p.sum()); };
  const missing = (el, text) => { wrong.textContent = text; wrong.hidden = false; const fold = el.closest("details"); if (fold) fold.open = true; el.focus(); };
  const form = h("form", { class: "split", oninput: update, onclick: () => setTimeout(update), onsubmit: event => {
    event.preventDefault();
    if (!f.want.value.trim()) return missing(f.want, "Say what you need.");
    if (!f.area.value.trim()) return missing(f.area, "Say which area to call in.");
    busy(next, wrong, async () => {
      next.lastChild.textContent = "Getting ready";
      try {
        search = await api(`searches/${search.id}/details`, "PUT", {
          ...Object.fromEntries(["want", "place_type", "area", "when", "who", "about"].map(k => [k, f[k].value.trim()])), per: f.per.value, budget: num(f.budget), limit: num(f.limit),
          ask_price: d.ask_price, bargain: d.ask_price && f.bargain.checked, must: must.values(), questions: questions.values(), basics: basics.map(b => ({ label: b.label, ask: b.ask, answer: b.el.value.trim() })) });
        go(`#/s/${search.id}/who`);
      } finally { next.lastChild.textContent = "Continue"; }
    });
  } },
    h("div", { class: "parts" }, parts.map(p => p.el)),
    h("aside", { class: "side stack" }, heard.el, wrong, h("div", { class: "dock" }, next)));
  form.addEventListener("invalid", e => { const fold = e.target.closest("details"); if (fold) fold.open = true; }, true);       // a closed part cannot show what is wrong in it
  update();
  main.replaceChildren(top("#/", "New search", "Check the details", h("p", { class: "mute" }, `You said: “${search.request}”`)), form);
}

// ---- 3. who to call ----

let people = [], tab = "calls";
function showWho() {
  if (people.of !== search.id) { people = []; people.of = search.id; tab = "calls"; }
  const picked = new Set(search.practice.map(p => p.id)), wrong = problem();
  const body = h("div", { class: "stack big" }), next = h("button", { class: "main", type: "button" }, h("span", {}, ""));
  const count = () => { const n = picked.size + people.length; next.lastChild.textContent = n ? `Start ${n} call${n > 1 ? "s" : ""}` : "Choose who to call"; next.disabled = !n; };
  next.onclick = () => busy(next, wrong, async () => { search = await api(`searches/${search.id}/calls`, "POST", { practice: [...picked], people: people.map(({ name, lang }) => ({ name, lang })) }); people = []; go(`#/s/${search.id}/calls`); });

  const name = input({ maxLength: 40, placeholder: "Their name or shop" }), lang = h("select", { id: "plang" }, Object.entries(LANGS).map(([k, v]) => h("option", { value: k }, v)));
  const added = h("ul", { class: "list" });
  const drawPeople = () => {
    added.hidden = !people.length;
    added.replaceChildren(...people.map(p => h("li", { class: "pick", style: "cursor:default" }, h("span", { class: "face real" }, p.name[0].toUpperCase()), h("span", { class: "grow stack tight" }, h("b", {}, p.name), h("span", { class: "small mute" }, LANGS[p.lang])),
      h("button", { type: "button", class: "icon plain", "aria-label": `Remove ${p.name}`, onclick: () => { people.splice(people.indexOf(p), 1); drawPeople(); count(); } }, icon("x")))));
  };
  const addPerson = h("form", { class: "card stack", onsubmit: e => {
    e.preventDefault();
    if (!name.value.trim()) return name.focus();
    if (people.length >= 4) return toast("Four links at most.");
    people.push({ name: name.value.trim(), lang: lang.value }); name.value = ""; drawPeople(); count();
  } }, h("div", { class: "two" }, field("Who will answer", name), field("Language of the call", lang)), h("button", { style: "justify-self:start" }, icon("plus"), "Add a call link"));

  const calls = () => [
    h("section", { class: "stack" }, h("div", { class: "stack tight" }, h("h2", {}, "Real people, by link"), h("p", { class: "mute" }, "You get a link for each. They open it in a browser and answer by voice, as the place.")), added, addPerson,
      !status.share && h("p", { class: "note" }, "For now a link opens only on this computer. A phone needs the app to run on an https address.")),
    h("section", { class: "stack" }, h("div", { class: "stack tight" }, h("h2", {}, "Practice owners"), h("p", { class: "mute" }, "Played by AI. They answer in writing, not by voice, and their prices are made up. Use them to try your request out.")),
      h("ul", { class: "list" }, search.practice.map(p => h("li", {}, h("label", { class: "pick" }, h("input", { type: "checkbox", checked: picked.has(p.id), onchange: e => { e.target.checked ? picked.add(p.id) : picked.delete(p.id); count(); } }),
        h("span", { class: "grow stack tight" }, h("b", {}, p.name), h("span", { class: "small mute" }, `${p.language} · ${p.note}`)), h("span", { class: "tag" }, "AI")))))),
  ];
  const side = h("aside", { class: "side stack" });
  const draw = () => {
    body.replaceChildren(h("div", { class: "seg", role: "tablist" }, [["calls", "Calls in the app"], ["real", "Real places to ring yourself"]].map(([k, v]) => h("button", { type: "button", role: "tab", "aria-selected": String(tab === k), onclick: () => { tab = k; draw(); } }, v))),
      ...(tab === "calls" ? calls() : [realPlaces()]));
    side.replaceChildren(...(tab === "calls" ? [h("div", { class: "card stack" }, h("h2", {}, "On every call"), h("p", {}, "It is an AI, and says so whenever it is asked. The person reads that, and that the call is recorded, before they join."),
      h("p", {}, "Asks: ", search.plan.asks.map(a => a.label.toLowerCase()).join(", ") + "."), h("p", {}, search.plan.bargain_text), exactWords()),
      search.plan.left_out.length > 0 && h("div", { class: "note stack tight" }, h("b", {}, "Left out"), search.plan.left_out.map(x => h("p", {}, x.text ? `${x.label}: “${x.text}” ${x.why}` : `${x.label}: ${x.why}`))), wrong, h("div", { class: "dock" }, next)]
      : [h("div", { class: "card stack" }, h("h2", {}, "Why these are separate"), h("p", {}, "The app can’t phone real numbers yet. Save the places you like and ring them yourself. They are kept apart from practice prices."), search.saved.length > 0 && h("a", { class: "button", href: `#/s/${search.id}/places` }, `Saved places (${search.saved.length})`))].filter(Boolean)).filter(Boolean));
  };
  api("status").then(s => { if (status.share !== s.share) { status = s; if (tab === "calls") draw(); } status = s; }).catch(() => {});
  drawPeople(); count(); draw();
  main.replaceChildren(top(`#/s/${search.id}/details`, "Details", "Who should answer?", h("p", { class: "mute" }, search.title)), h("div", { class: "split" }, body, side));
}

function exactWords() {
  const p = search.plan, out = h("div", { class: "stack tight" });
  const show = lang => out.replaceChildren(...[{ text: p.opening }, ...p.asks].map(a => h("p", { lang: lang.slice(0, 2) }, a.text[lang])));
  const pick = h("select", { "aria-label": "Language", onchange: e => show(e.target.value) }, [["hi-IN", "Hindi"], ["te-IN", "Telugu"], ["en-IN", "English"]].map(([k, v]) => h("option", { value: k }, v)));
  show("hi-IN");
  return h("details", {}, h("summary", {}, "Read the exact words"), h("div", { class: "stack", style: "padding-top:12px" }, pick, out, h("p", { class: "small mute" }, "Translated by a model. If something is wrong, go back and put the details more simply.")));
}

function realPlaces() {
  const wrong = problem(), wrong2 = problem(), out = h("div", { class: "stack" }), picked = new Map(search.saved.map(p => [p.phone, p]));
  const want = input({ value: search.details.place_type || search.details.want, maxLength: 120 }), area = input({ value: search.details.area, maxLength: 80 });
  const find = h("button", { class: "main" }, icon("search"), h("span", {}, "Search places")), save = h("button", { type: "button", class: "main", hidden: true }, h("span", {}, "Save"));
  const count = () => { save.lastChild.textContent = `Save ${picked.size} place${picked.size === 1 ? "" : "s"}`; };
  const list = (rows, credit) => {
    save.hidden = false; count();
    out.replaceChildren(h("ul", { class: "list" }, rows.map(p => h("li", {}, h("label", { class: "pick" }, h("input", { type: "checkbox", checked: picked.has(p.phone), onchange: e => { e.target.checked ? picked.set(p.phone, p) : picked.delete(p.phone); count(); } }),
      h("span", { class: "grow stack tight" }, h("b", {}, p.name), h("span", { class: "small mute" }, [p.shown || p.phone.replace(/^(\+91)(\d{5})/, "$1 $2 "), p.km != null && `about ${p.km} km`, p.address].filter(Boolean).join(" · ")), p.note && h("span", { class: "small mute" }, p.note[0].toUpperCase() + p.note.slice(1))))))), credit && h("p", { class: "small mute" }, credit));
  };
  save.onclick = () => busy(save, wrong2, async () => {
    search = await api(`searches/${search.id}/saved`, "PUT", { places: [...picked.values()].map(p => ({ name: p.name, phone: p.phone, address: p.address || "", note: p.note || null, source: p.source || "" })) });
    toast("Saved"); go(`#/s/${search.id}/places`);
  });
  const paste = h("textarea", { id: "paste", rows: 3, maxLength: 5000, placeholder: "Lakshmi Tailors 98…\nOne place on each line" }), read = h("button", { type: "button" }, h("span", {}, "Read the numbers")), unread = h("div", { class: "note stack tight", hidden: true });
  read.onclick = () => busy(read, wrong2, async () => {
    const got = await api("pasted", "POST", { text: paste.value });
    unread.hidden = !got.unread.length;
    unread.replaceChildren(h("b", {}, "Could not read these. Please check them:"), ...got.unread.map(x => h("p", {}, x)));
    if (!got.places.length) { if (!got.unread.length) throw new Trouble("No phone number found. Put one place on each line."); return; }
    got.places.forEach(p => picked.set(p.phone, p)); list(got.places);
  });
  return h("div", { class: "stack big" },
    h("form", { class: "card stack", onsubmit: e => { e.preventDefault(); busy(find, wrong, async () => {
      const got = await api(`places?want=${encodeURIComponent(want.value)}&area=${encodeURIComponent(area.value)}`);
      if (got.places.length) list(got.places, got.credit); else { out.replaceChildren(h("p", { class: "note" }, "No places found. Try simpler words, such as “tailor”, or a bigger area.")); }
    }); } }, h("div", { class: "stack tight" }, h("h2", {}, "Search places"), h("p", { class: "small mute" }, "Hyderabad only. The numbers are not checked.")), h("div", { class: "two" }, field("Kind of place", want), field("Near", area)), h("div", {}, find), wrong),
    h("div", { class: "card stack" }, h("div", { class: "stack tight" }, h("label", { htmlFor: "paste" }, "Or paste your own numbers"), h("p", { class: "small mute" }, "Indian mobiles and Hyderabad landlines.")), paste, h("div", {}, read), unread),
    out, wrong2, h("div", {}, save));
}

function showPlaces() {
  const s = search, ask = s.plan ? s.plan.asks.map(a => a.text["en-IN"]) : s.details.questions;
  main.replaceChildren(top(`#/s/${s.id}`, s.title, "Places to ring yourself", h("p", { class: "mute" }, "The app has not called any of these.")),
    s.saved.length ? h("div", { class: "split" }, h("ul", { class: "list" }, s.saved.map(p => h("li", { class: "pick", style: "cursor:default;flex-wrap:wrap" }, h("span", { class: "grow stack tight", style: "min-width:180px" }, h("b", {}, p.name), h("span", { class: "small mute" }, [p.address, p.note].filter(Boolean).join(" · "))),
      h("a", { class: "button", href: "tel:" + p.phone }, p.phone.replace(/^(\+91)(\d{5})/, "$1 $2 ")),
      h("button", { type: "button", class: "icon plain", "aria-label": `Remove ${p.name}`, onclick: async () => { try { search = await api(`searches/${s.id}/saved`, "PUT", { places: s.saved.filter(x => x !== p) }); showPlaces(); } catch (e) { toast(e.message); } } }, icon("x"))))),
      h("aside", { class: "side card stack" }, h("h2", {}, "What to ask"), h("ul", { class: "stack tight", style: "padding-left:20px" }, ask.map(x => h("li", {}, x))), s.saved.some(p => p.source) && h("p", { class: "small mute" }, "Places from Overture Maps (" + [...new Set(s.saved.map(p => p.source).filter(Boolean))].join(", ") + "). Numbers are not checked.")))
    : h("div", { class: "card empty" }, h("h2", {}, "No saved places"), h("p", { class: "mute" }, "Search for places near you, or paste numbers you already have."), !s.rounds.length && h("a", { class: "button main", href: `#/s/${s.id}/who`, onclick: () => { tab = "real"; people.of = s.id; } }, "Find places")));
}

// ---- 4. calls ----

const STATE = { waiting: "Waiting for them to open the link", ringing: "Ringing", live: "On the call" };
const ENDED = { "price agreed": "Agreed on a price", "price not fixed": "Named a price, promised nothing", "not available": "Can’t do it", "answered": "Answered", "did not want to talk to an AI": "Didn’t want to talk to an AI", "asked us to stop": "Asked not to be called",
  "would not give a price": "Wouldn’t give a price", "would not say what it covers": "Wouldn’t say what the price covers", "would not say": "Wouldn’t say", "could not hear them": "Couldn’t hear them", "you stopped this call": "You stopped this call", "the call broke": "The call broke off", "in progress": "Ran out of time" };
const ended = text => ENDED[text] || text && text[0].toUpperCase() + text.slice(1) || "Ended";
const kindTag = kind => h("span", { class: "tag" + (kind === "person" ? " real" : "") }, kind === "person" ? "Real person" : "Practice, AI");
let player = null;
function playButton(clip, label = "Play") {
  const b = h("button", { type: "button" });
  const idle = () => b.replaceChildren(icon("play"), label); idle();
  b.onclick = () => {
    const same = player?.button === b; player?.end(); if (same) return;
    const sound = new Audio(clip);
    player = { button: b, end() { sound.pause(); player = null; idle(); } };
    sound.onended = sound.onerror = () => player?.button === b && player.end();
    b.replaceChildren(icon("stop"), "Stop"); sound.play().catch(() => { player?.end(); toast("Couldn’t play that."); });
  };
  return b;
}

const says = (l, now) => h("div", { class: "say" + (l.who === "us" ? " us" : "") + (now ? " now" : ""), lang: "mul" }, h("p", { class: "who" }, l.who === "us" ? "Call Around" : l.name), l.rival && h("p", { class: "used" }, `Using ${l.rival.amount_text}, said by ${l.rival.name}`), l.text, l.en && h("small", { lang: "en" }, l.en), l.clip && h("div", {}, playButton(l.clip)));
const price = (c, key) => c.facts?.amount_text && h("span", { class: "price" }, c.facts.first_amount > c.facts.amount && h("span", { class: "was" }, rupees(c.facts.first_amount)), " ", h("b", key ? { "data-roll": key } : {}, rupees(key ? rolled(key, c.facts.amount) : c.facts.amount)));

// Prices roll down to the new one instead of jumping. Kept outside the page, which is redrawn while they move.
const rolls = new Map(), calm = matchMedia("(prefers-reduced-motion:reduce)");
let rolling = 0;
function rolled(key, to) {
  const now = performance.now(), r = rolls.get(key);
  if (!r || calm.matches) { rolls.set(key, { from: to, to, at: now }); return to; }
  const at = Math.min(1, (now - r.at) / 900), shown = Math.round(r.from + (r.to - r.from) * (1 - (1 - at) ** 3));
  if (r.to !== to) { rolls.set(key, { from: shown, to, at: now }); rolling ||= requestAnimationFrame(roll); }
  return shown;
}
function roll() {
  rolling = 0;
  for (const el of document.querySelectorAll("[data-roll]")) { const r = rolls.get(el.dataset.roll); if (r) el.textContent = rupees(rolled(el.dataset.roll, r.to)); }
  if ([...rolls.values()].some(r => performance.now() - r.at < 950 && r.from !== r.to)) rolling = requestAnimationFrame(roll);
}

// What is happening on a call, in a few words.
const DOING = { open: "Saying hello", open_practice: "Saying hello", available: "Asking if they can", price: "Asking the price", covers: "Asking what it includes", item: "Asking what it includes", cost: "Asking about extras", all_in: "Asking for the full total", charge_amount: "Asking about extras", ask: "Asking your questions",
  reason: "Bargaining", counter: "Making a first offer", climb: "Going up a little", push: "Asking for less", rival: "Naming another price", budget: "Asking for your target", include: "Asking for something extra", went_up: "Asking why it went up", walk_over: "Leaving it", walk_less: "Leaving it", walk_same: "Leaving it", left: "Saying goodbye", waive: "Asking to drop the extra", ease: "Bargaining", confirm: "Reading the price back", confirm_extra: "Reading the price back", again: "Asking them to repeat", ai_reason: "Saying it is an AI", bye: "Saying goodbye", bye_none: "Saying goodbye", bye_stop: "Saying goodbye", bye_ai: "Saying goodbye" };
function doing(c) {
  const l = c.lines.findLast(l => l.who === "us");
  return !l ? null : l.rival ? `Mentioning another ${l.rival.amount_text.split(" ")[0]}` : DOING[(l.move || "").split(":")[0]];
}

// The lowest price so far, and where every place stands. Dots slide as prices come down.
function board() {
  const big = h("b", { class: "big", "data-roll": "low" }), where = h("p", {}), news = h("p", { class: "small mute", role: "status" }), track = h("div", { class: "track", "aria-hidden": "true" }), aim = h("i", { class: "aim" }, h("span", {}));
  const el = h("section", { class: "card board", hidden: true }, h("div", { class: "lead" }, h("div", {}, h("p", { class: "small mute" }, "Lowest so far"), big), where), h("div", { class: "grow" }, track, news)), dots = new Map(), was = {};
  const cost = c => c.facts.to_compare ?? c.facts.amount;
  let said = "";
  return { el, draw(calls, target) {
    const priced = calls.filter(c => c.facts?.amount && c.facts.available !== false), real = priced.filter(c => c.kind === "person"), set = real.length ? real : priced;      // practice prices never compete with a real one
    el.hidden = !set.length;
    if (!set.length) return;
    const best = [...set].sort((a, b) => cost(a) - cost(b))[0], first = c => Math.max(c.facts.first_amount || 0, cost(c));
    big.textContent = rupees(rolled("low", cost(best)));
    where.replaceChildren(h("b", {}, best.name), " ", kindTag(best.kind), h("span", { class: "small mute" }, best.outcome === "price agreed" ? "They said yes to it" : best.facts.charges_clear === false ? "Plus an extra, amount unclear" : best.state === "ended" ? "Not promised" : "Not promised yet"));
    for (const c of set) { const now = cost(c); if (was[c.id] > now) said = `${c.name} came down ${rupees(was[c.id] - now)}.`; was[c.id] = now; }
    news.textContent = said;
    const all = [...set.map(cost), ...set.map(first), target].filter(Boolean), low = Math.min(...all), high = Math.max(...all), room = Math.max(high - low, high * .04), x = n => 4 + (n - low) / room * 92;
    if (target) { aim.style.left = x(target) + "%"; aim.firstChild.textContent = `Your target ${rupees(target)}`; aim.className = "aim" + (x(target) > 60 ? " left" : ""); track.append(aim); } else aim.remove();
    const taken = [];
    for (const c of [...set].sort((a, b) => cost(a) - cost(b))) {
      let dot = dots.get(c.id);
      if (!dot) { dots.set(c.id, dot = h("span", { class: "dot" }, c.name[0].toUpperCase())); dot.style.left = x(first(c)) + "%"; track.append(dot); dot.getBoundingClientRect(); }
      const at = x(cost(c)); let level = 0;
      while (taken.some(t => t.level === level && Math.abs(t.at - at) < 9)) level++;
      taken.push({ at, level });
      dot.style.left = at + "%"; dot.style.bottom = 14 + level * 30 + "px"; dot.classList.toggle("low", c === best);
    }
    track.style.height = (target ? 72 : 50) + Math.max(...taken.map(t => t.level)) * 30 + "px";
  } };
}

function linkBox(c) {
  const box = h("input", { type: "text", readOnly: true, value: c.link, "aria-label": "Call link", onfocus: e => e.target.select() });
  return h("div", { class: "card stack" }, h("h2", {}, `Send this link to ${c.name}`), h("p", { class: "mute" }, `It works once, for one person, for ${search.minutes[0]} minutes. Before joining they are told that it is an AI and that the call is recorded.`),
    h("div", { class: "linkbox" }, box, h("button", { type: "button", class: "main", onclick: () => copy(c.link, "Link copied") }, icon("copy"), "Copy")),
    navigator.share && h("button", { type: "button", onclick: () => navigator.share({ title: "Call Around", text: "Please take this call for me:", url: c.link }).catch(() => {}) }, icon("share"), "Share"));
}

function showCalls(open, round) {
  const id = search.id, list = h("ul", { class: "list" }), talk = h("div", { class: "talk", tabindex: 0, "aria-label": "Transcript" }), head = h("div", { class: "stack tight" }), foot = h("div", { class: "row" }), links = h("div", { class: "stack narrow" });
  const line = h("p", { class: "mute", role: "status" }), actions = h("div", { class: "row" });
  const one = h("section", { class: "one card" }, h("div", {}, h("a", { class: "back shut", href: `#/s/${id}/calls` }, "‹ All calls"), head), talk, foot);
  const lead = board(), current = search.rounds[round] || search.rounds.at(-1), target = current.target || search.details.budget, dropped = {};
  rolls.clear();
  const page = h("div", { class: "calls" + (open ? " reading" : "") }, h("section", { class: "all stack" }, links, list), one);
  let chosen = open, amounts = {};
  const tick = setInterval(() => document.querySelectorAll("[data-since]").forEach(x => x.textContent = lasted(x.dataset.since)), 1000);
  const lasted = since => { const s = Math.max(0, Math.round(Date.now() / 1000 - since)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
  one.classList.toggle("open", !!open);
  const wide = matchMedia("(min-width:820px)").matches;

  const draw = what => {
    const now = search.rounds[round] || search.rounds.at(-1), calls = now.calls;
    if (!chosen || !calls.some(c => c.id === chosen)) chosen = (calls.find(c => c.state === "waiting") || calls[0]).id;
    const left = calls.filter(c => c.state !== "ended").length;
    line.textContent = left ? `${calls.length - left} of ${calls.length} finished` : "All calls finished";
    if (!what || what.type === "search") actions.replaceChildren(...[
      calls.some(c => c.state === "ended") && h("a", { class: "button" + (left ? "" : " main"), href: `#/s/${id}/result` }, left ? "Result so far" : "See the result"),
      left > 0 && h("button", { type: "button", class: "danger", onclick: async e => { if (await sure("Stop all calls?", "What has been said so far is kept.", "Stop all")) { e.target.disabled = true; api(`searches/${id}/stop`, "POST", {}).catch(x => toast(x.message)); } } }, "Stop all")].filter(Boolean));
    if (!what || what.type === "search" || what.call.kind === "person") links.replaceChildren(...calls.filter(c => c.link && c.state === "waiting").map(linkBox));
    lead.draw(calls, target); page.classList.toggle("priced", !lead.el.hidden);
    list.replaceChildren(...calls.map(c => {
      const text = c.state === "ended" ? ended(c.outcome) : c.state === "live" && doing(c) || STATE[c.state], cost = price(c, c.id), live = c.state === "live";
      if (cost && c.facts.amount < amounts[c.id]) dropped[c.id] = performance.now();
      const ago = performance.now() - dropped[c.id];
      if (cost && ago < 2400) { cost.classList.add("drop"); cost.style.setProperty("--ago", `${-Math.round(ago)}ms`); }
      if (c.facts?.amount) amounts[c.id] = c.facts.amount;
      return h("li", {}, h("a", { class: "call", href: `#/s/${id}/calls/${c.id}`, "aria-current": wide && c.id === chosen ? "true" : null, style: "text-decoration:none;color:inherit", onclick: e => { if (wide) { e.preventDefault(); chosen = c.id; draw(); talk.scrollTop = talk.scrollHeight; } } },
        h("span", { class: "face" + (c.kind === "person" ? " real" : "") }, c.name[0].toUpperCase()), h("span", { class: "grow" }, h("b", {}, c.name), h("span", { class: "small mute" + (live ? " on" : c.outcome === "price agreed" ? " agreed" : "") }, text, live && c.since && h("span", { class: cost ? "time" : "" }, " · ", h("span", { "data-since": c.since }, lasted(c.since))))), cost || (c.kind === "person" ? kindTag(c.kind) : null)));
    }));
    if (what?.type === "call" && what.call.id !== chosen) return;
    const c = calls.find(x => x.id === chosen), end = talk.scrollHeight - talk.scrollTop - talk.clientHeight < 60, down = innerHeight + scrollY > document.body.scrollHeight - 80;
    head.replaceChildren(h("div", { class: "row apart" }, h("h2", {}, c.name), price(c)), h("div", { class: "row" }, kindTag(c.kind), h("span", { class: "small mute" }, `${c.language} · ${c.state === "ended" ? ended(c.outcome) : STATE[c.state]}`)));
    const rows = c.lines.map(l => says({ ...l, name: c.name }));
    if (c.partial) rows.push(says({ who: "them", name: c.name, text: c.partial }, true));
    if (c.link && c.state === "waiting") rows.unshift(linkBox(c));
    if (!player || c.state === "ended" && !what) talk.replaceChildren(...(rows.length ? rows : [h("p", { class: "mute" }, c.state === "ended" ? "Nothing was said." : STATE[c.state] + "…")]));
    foot.replaceChildren(...[c.state !== "ended" && h("button", { type: "button", class: "danger", onclick: e => { e.target.disabled = true; api(`searches/${id}/stop`, "POST", { place: c.id }).catch(x => toast(x.message)); } }, c.state === "waiting" ? "Cancel this call" : "Stop this call")].filter(Boolean));
    if (end) talk.scrollTop = talk.scrollHeight;
    if (open && down && c.state === "live") scrollTo(0, document.body.scrollHeight);
  };
  const moved = e => draw(e.detail);
  addEventListener("moved", moved);
  leave = () => { removeEventListener("moved", moved); clearInterval(tick); player?.end(); };
  main.replaceChildren(...[top(search.rounds.length > 1 || !search.busy ? `#/s/${id}/result` : null, "Result", search.title, line, (search.rounds[round] || search.rounds.at(-1)).target && h("p", { class: "mute" }, `Bargaining again for ${rupees((search.rounds[round] || search.rounds.at(-1)).target)}`), h("div", { class: "acts", style: "margin-top:8px" }, actions)), !open && lead.el, page].filter(Boolean));
  main.firstChild.classList.add("act");
  draw(); talk.scrollTop = talk.scrollHeight;
}

// ---- 5. result ----

const UNSAID = "Not mentioned, confirm before paying";
const usual = r => [["included", "Included"], ["extra", "Extra"], ["none", "Not offered"], [null, UNSAID]].map(([k, name]) => [name, r.usual.filter(u => (u.state ?? null) === k).map(u => u.label.toLowerCase())]).filter(([, x]) => x.length).map(([name, x]) => `${name}: ${x.join(", ")}`).join(". ");
const extras = r => !r.amount ? "" : !r.other_charges ? UNSAID : /^none$/i.test(r.other_charges) ? "None" : r.other_charges[0].toUpperCase() + r.other_charges.slice(1);
function showResult() {
  const s = search, id = s.id, rows = s.results, best = s.best;
  const redraw = e => { if (e.detail.type === "search" && !main.querySelector("form")) showResult(); };
  leave?.(); addEventListener("moved", redraw); leave = () => { removeEventListener("moved", redraw); player?.end(); };
  if (!rows.length) return main.replaceChildren(top(`#/s/${id}/calls`, "Calls", s.title), h("div", { class: "card empty" }, h("h2", {}, "No call has finished yet"), h("a", { class: "button main", href: `#/s/${id}/calls` }, "Back to the calls")));
  const good = rows.filter(r => r.available && (r.amount || !s.plan.asks.some(a => a.label === "Price"))), rest = rows.filter(r => !good.includes(r)), won = rows.find(r => r.place.id === best.place);
  const labels = s.plan.asks.filter(a => a.optional).map(a => a.label), covers = s.details.must.length > 0, priced = good.some(r => r.amount);
  const callOf = r => `#/s/${id}/calls/${r.place.id}/${r.round}`, proof = won?.reply;
  const wrong = problem(), again = h("div", { class: "full" });
  const cheapest = Math.min(...rows.filter(r => r.to_compare).map(r => r.to_compare));

  const bargain = () => {
    const target = input({ type: "number", min: 1, inputMode: "numeric", required: true }), send = h("button", { class: "main" }, h("span", {}, "Ring them back"));
    const can = rows.filter(r => r.to_compare && r.available), chosen = new Set(can.map(r => r.place.id)), bad = problem(), limit = s.details.limit || Infinity;
    const box = field("New target price", target, " "), hint = box.querySelector("p, .small") || box.lastChild;
    const bound = () => {
      const low = Math.min(...can.filter(r => chosen.has(r.place.id)).map(r => r.to_compare)), most = Math.min(low, limit);
      if (isFinite(low)) target.max = most - 1;
      hint.textContent = !isFinite(low) ? "Choose at least one place." : `Below ${rupees(most)}${most === limit ? ", your private upper limit" : ""}. The places may be told the target.`;
    };
    again.replaceChildren(h("form", { class: "stack", onsubmit: e => {
      e.preventDefault();
      if (!chosen.size) { bad.textContent = "Choose at least one place."; bad.hidden = false; return; }
      busy(send, bad, async () => { search = await api(`searches/${id}/again`, "POST", { target: Math.round(+target.value), places: [...chosen] }); go(`#/s/${id}/calls`); });
    } }, h("hr", { style: "border:0;border-top:1px solid var(--line);width:100%" }), h("h2", {}, "Bargain again"), box,
      h("div", { class: "stack tight" }, can.map(r => h("label", { class: "row", style: "font-weight:400;min-height:40px" }, h("input", { type: "checkbox", checked: true, onchange: e => { e.target.checked ? chosen.add(r.place.id) : chosen.delete(r.place.id); bound(); } }), r.place.name, h("span", { class: "mute" }, r.amount_text)))),
      rows.some(r => r.kind === "person") && h("p", { class: "small mute" }, "Real people get a new link."), bad, h("div", { class: "row" }, send, h("button", { type: "button", onclick: () => again.replaceChildren() }, "Cancel"))));
    bound(); target.focus();
  };

  const top_ = h("section", { class: "card best" },
    h("div", { class: "stack" }, h("div", {}, kindTag(best.kind)), h("h1", {}, best.title), best.detail && h("p", {}, best.detail), best.kind === "practice" && h("p", { class: "small mute" }, "Practice owners are AI. This is not a real offer."), best.mixed && best.kind === "person" && h("p", { class: "small mute" }, "Only real people are compared here. Practice owners are listed below.")),
    proof && h("blockquote", {}, h("p", { class: "small mute" }, `What ${won.place.name} said to the final price`), h("p", { lang: "mul" }, `“${proof.said}”`), proof.en && h("p", { class: "mute" }, proof.en), h("div", { class: "row" }, proof.clip && playButton(proof.clip, "Play their answer"), h("a", { href: callOf(won) }, "Read the whole call"))),
    h("div", { class: "row full" }, h("button", { type: "button", class: "main", onclick: () => copy(s.summary, "Summary copied") }, icon("copy"), "Copy summary"), navigator.share && h("button", { type: "button", onclick: () => navigator.share({ title: s.title, text: s.summary }).catch(() => {}) }, icon("share"), "Share"),
      !s.busy && isFinite(cheapest) && status.live !== false && h("button", { type: "button", onclick: bargain }, "Bargain again")), again);

  const cells = r => [covers && good.some(x => x.covers_text) && ["Includes", r.covers_text ? r.covers_text[0].toUpperCase() + r.covers_text.slice(1) : ""], priced && ["Extra charges", extras(r)], good.some(x => x.usual?.length) && ["Usually in the price", r.usual?.length ? usual(r) : ""], ...labels.map(l => [l, r.answers[l] || (/deposit|advance|charge|fee/i.test(l) ? UNSAID : "Not mentioned")])].filter(Boolean);
  const cost = r => r.amount ? [r.came_down && h("span", { class: "was" }, r.first_text), r.came_down && h("br"), h("b", { style: "font-weight:600" }, r.amount_text), r.went_up_from && [h("br"), h("span", { class: "small up" }, `Went up from ${r.went_up_from}`)]] : "";
  const table = group => [
    h("div", { class: "card scroll wide" }, h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Place"), priced && h("th", {}, "Price"), priced && h("th", {}, "Promised"), cells(group[0]).map(([l]) => h("th", {}, l)), h("th", {}, ""))),
      h("tbody", {}, group.map(r => h("tr", { class: r === won ? "first" : "" }, h("th", { scope: "row" }, r.place.name), priced && h("td", { class: "n" }, cost(r)), priced && h("td", {}, r.firm ? "Yes" : "No"), cells(r).map(([, v]) => h("td", {}, v)), h("td", {}, h("a", { href: callOf(r) }, "Call"))))))),
    h("ul", { class: "list narrow" }, group.map(r => h("li", {}, h("details", { class: "place", open: r === won }, h("summary", {}, h("span", { class: "grow" }, h("b", { style: "font-weight:500" }, r.place.name), h("br"), h("span", { class: "small mute" }, priced ? r.firm ? "Promised this price" : "Not promised" : r.suits === false ? "Did not say yes" : "Said yes")), h("span", { class: "price" }, cost(r)), icon("next")),
      h("dl", {}, cells(r).map(([l, v]) => [h("dt", {}, l), h("dd", {}, v)]), h("dt", {}, "Call"), h("dd", {}, h("a", { href: callOf(r) }, "Read it")))))))];
  const groups = [["person", "Real people"], ["practice", "Practice owners"]].map(([k, name]) => [name, good.filter(r => r.kind === k)]).filter(g => g[1].length);
  const asked = rows.flatMap(r => r.asked_you.map(q => [r.place.name, q]));

  main.replaceChildren(top(`#/s/${id}/calls`, "Calls", s.title, s.busy && h("p", { class: "mute" }, "Some calls are still going, so this can change.")), h("div", { class: "stack big" }, top_, wrong,
    groups.map(([name, group]) => h("section", { class: "stack" }, h("h2", {}, groups.length > 1 || best.mixed ? name : "All offers"), table(group))),
    rest.length > 0 && h("section", { class: "stack" }, h("h2", {}, "No offer"), h("ul", { class: "list" }, rest.map(r => h("li", {}, h("a", { class: "call", href: callOf(r), style: "text-decoration:none;color:inherit" }, h("span", { class: "grow" }, h("b", {}, r.place.name), h("span", { class: "small mute" }, r.available === false && r.instead ? `Can’t, but offered ${r.instead}` : ended(r.outcome))), kindTag(r.kind)))))),
    asked.length > 0 && h("section", { class: "stack" }, h("h2", {}, "They asked, and it didn’t know"), h("ul", { class: "list" }, asked.map(([n, q]) => h("li", { class: "pick", style: "cursor:default" }, h("span", {}, h("b", {}, n + ": "), q))))),
    s.saved.length > 0 && h("a", { class: "button", style: "justify-self:start", href: `#/s/${id}/places` }, `Places to ring yourself (${s.saved.length})`)));
}

addEventListener("hashchange", route);
api("status").then(s => status = s).catch(() => {}).finally(route);
