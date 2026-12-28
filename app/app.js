import { words as message } from "./words.js";
import { h, icon, api, toast, panel, sure, busy, rupees, calm, Trouble, know, caption, code } from "./ui.js";
import { CALLER, face } from "./faces.js";
import { Stage } from "./stage.js";
import { Listener, hush } from "./sound.js";
import { dictation } from "./dictate.js";
import { sentence, change, unsure, PER, tap } from "./request.js";
import { result } from "./result.js";
import { talk, tag, wire, invitations } from "./talk.js";
import { romanise, rememberLetters } from "./roman.js";
import { game } from "./game.js";
import { placePicker, placesPage } from "./places.js";

const $ = id => document.getElementById(id), app = $("app"), say = $("say"), sheet = $("sheet"), tools = $("tools");
document.querySelector(".brand .o").innerHTML = CALLER;
romanise();

/** Everything the page knows. `prep`: whether what will be said on the calls is ready for the details on screen. */
export const state = { status: { live: true, languages: {}, owners: [] }, search: null, phase: "home", people: [], off: new Set(), prep: null, focus: null, pinned: false };
let socket = null, leave = null, going = 0;

const stage = new Stage($("board"), say, id => state.phase === "live" && look(id, true));
const ear = new Listener(line => { heard = line; if (state.phase === "live") drawLive(); }, () => state.phase === "live" && drawTalk());
let heard = null;
const problem = () => h("p", { class: "error", role: "alert", hidden: true });
const fail = (where, text) => { where.textContent = text; where.hidden = !text; };
export const short = name => { const type = state.search?.details.place_type; return type && name.toLowerCase().endsWith(" " + type.toLowerCase()) ? name.slice(0, -type.length - 1) : name; };

// ---- moving between phases ----

function show(phase, { words, body, bar = [] }) {
  const moved = state.phase !== phase, opened = !state.phase; state.phase = phase; app.dataset.phase = phase;
  for (const [el, kids] of [[say, words], [sheet, body], [tools, bar]]) el.replaceChildren(...[kids].flat(9).filter(Boolean));
  if (moved) { $("work").scrollTop = 0; app.classList.remove("in"); void app.offsetWidth; app.classList.add("in"); }
  navigation(phase);
  const title = say.querySelector("h1") || say.firstElementChild;                     // the button that was pressed is gone: a screen reader goes on from the title
  if (moved && !opened && title && document.activeElement === document.body) { title.tabIndex = -1; title.focus({ preventScroll: true }); }
}

async function route() {
  leave?.(); leave = null; hush(); ear.stop();
  $("news").textContent = "";
  const turn = ++going, [, a, id] = location.hash.split("/");
  try {
    if (a === "game") { disconnect(); state.search = null; leave = game((words, body) => show("game", { words, body }), () => turn === going); cast(); stage.setMode("peek"); return; }
    if (a !== "s") {
      disconnect(); state.search = null; state.people = []; state.off.clear(); state.prep = null;
      if (a === "searches") return show("searches", { words: h("h1", {}, "Searches"), body: historyList() });
      if (a === "places" && !state.status.public) return show("places", { words: h("h1", {}, "Places"), body: placesPage(state.status) });
      return await home(turn);
    }
    if (state.search?.id !== id) {
      disconnect(); state.people = []; state.off.clear(); state.prep = null; state.focus = null; state.pinned = false;
      waitFor("Opening it");
      const got = await api("searches/" + id); if (turn !== going) return;
      state.search = got;
      rememberLetters(got);
    }
    draw();
  } catch (error) {
    if (turn !== going) return;
    if (!(error instanceof Trouble)) console.error(error);
    show("home", { words: h("h1", {}, "This didn’t open"), body: h("div", { class: "stack" }, h("p", {}, error.message), h("a", { class: "button main", href: "#/" }, "Start again")) });
    cast(); stage.setMode("peek");
  }
}
const waitFor = text => { show("wait", { words: h("p", { class: "reading", role: "status" }, text), body: null }); cast(); stage.setMode("peek"); };

/** The phase follows the search: nothing called yet, calling, or done. */
function draw() {
  const s = state.search;
  if (!s.rounds.length) return check();
  connect(s.id);
  if (s.busy) return live();
  done();
}

function cast() {
  const s = state.search, round = s?.rounds.at(-1);
  const practice = s?.practice.length ? s.practice : state.status.owners;
  const all = round ? round.calls : [...practice.filter(p => !state.off.has(p.id)).map(p => ({ ...p, kind: "practice" })), ...state.people.map((p, i) => ({ ...p, id: "link" + (i + 1), kind: "person" }))];
  stage.cast(all.map(c => ({ id: c.id, kind: c.kind, name: s ? short(c.name) : c.name })));
  if (state.phase !== "live") all.forEach(c => stage.set(c.id, { mood: "idle" }));
}

// ---- the live connection ----

function disconnect() { const old = socket; socket = null; old?.close(); }
function connect(id) {
  if (socket?.id === id && socket.readyState <= 1) return;
  const mine = socket = new WebSocket(new URL("ws/searches/" + id, location.href.split("#")[0]).href.replace(/^http/, "ws"));
  mine.id = id;
  mine.onmessage = event => {
    if (socket !== mine || state.search?.id !== id) return;
    lost(false);
    const m = JSON.parse(event.data), before = state.search;
    if (m.type === "search") {
      state.search = m.search;
      if (state.phase === "live") { m.search.rounds.at(-1).calls.forEach(c => changed(before.rounds.at(-1)?.calls.find(x => x.id === c.id), c)); m.search.busy ? drawLive() : finish(); }
      else if (state.phase === "done" && (m.search.busy || before.rounds.length !== m.search.rounds.length || round().calls.some(c => c.kind === "person" && c.state !== before.rounds.at(-1)?.calls.find(x => x.id === c.id)?.state))) draw();
      return;
    }
    const calls = state.search.rounds.at(-1).calls, i = calls.findIndex(c => c.id === m.call.id), old = calls[i];
    calls[i] = { ...m.call, link: old.link, notice: old.notice };
    if (state.phase === "live") { changed(old, calls[i]); ear.feed(calls[i]); drawLive(); }
  };
  const watching = () => state.search?.busy || state.search?.rounds.at(-1)?.calls.some(open);
  mine.onclose = () => { if (socket !== mine) return; if (watching()) lost(true); setTimeout(() => { if (socket === mine && watching()) { socket = null; connect(id); } }, 1200); };
}
function lost(yes) { app.classList.toggle("lost", yes); }

// ---- home ----

const TRY = [
  ["A PG room", " in Ameerpet with food from 5 January, around ₹7,500 a month. Ask about the deposit and night timing."],
  ["Geyser repair", " in Kukatpally today. It heats very slowly. Around ₹800, visit charge included."],
  ["School fees", " for class 1 in Kukatpally. Three AI practice schools with made-up fees.", "school"],
];

async function home(turn, text = "", trouble = "") {
  const wrong = problem(), on = state.status.live;
  const box = h("textarea", { id: "need", rows: 3, maxLength: 800, placeholder: "For example, a PG room in Ameerpet with food", "aria-label": "What do you need?", value: text });
  const send = h("button", { class: "send main", "aria-label": "Go" }, "Go", icon("up"));
  const grow = () => {
    box.style.height = "auto";
    box.style.height = box.scrollHeight + "px";
    send.disabled = !on || box.value.trim().length < 3;
  };
  const speak = dictation({ box, languages: state.status.languages, onText: grow, onTrouble: t => fail(wrong, t) });
  const form = h("form", { class: "ask", onsubmit: e => {
    e.preventDefault(); speak.stop();
    if (box.value.trim().length < 3) return box.focus();
    submit(box.value.trim());
  } }, box, h("div", { class: "keys" },
    h("div", { class: "voice" }, speak.button, h("label", {}, "Speaking only", speak.pick)), send));
  box.oninput = grow;
  box.onkeydown = e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); } };
  const examples = h("div", { class: "try" }, TRY.map(([a, b, example]) =>
    h("button", { type: "button", class: "chip", disabled: !on, onclick: () => submit(a + b, example) }, a)));
  speak.button.disabled = speak.pick.disabled = !on;
  let firstUse = true;
  try { firstUse = !localStorage.getItem("asked"); } catch {}
  const steps = firstUse && h("ol", { class: "steps" },
    [["mic", "Say what you need"], ["phone", "The AI calls several places"], ["tick", "Get one answer"]]
      .map(([symbol, text]) => h("li", {}, icon(symbol), text)));
  show("home", {
    words: h("h1", {}, "What do you need?"),
    body: [!on && h("p", { class: "calm" }, h("b", {}, "Calls are off. "), state.status.key ? message("calls_off_key") : message("calls_off_no_key")),
      form, wrong, on && examples, on && h("p", { class: "mute" }, "Practice owners are AI. Their prices are made up."),
      on && steps, h("div", { class: "home-links" }, h("a", { href: "example/" }, "Hear a recorded run"), on && h("a", { href: "#/game" }, "Play the owner"))],
  });
  fail(wrong, trouble); grow();
  leave = () => speak.stop();
  if (trouble) box.focus();
  const fresh = await api("status").catch(e => { if (turn === going) fail(wrong, e.message); return null; });
  if (fresh && turn === going) {
    const changed = fresh.live !== state.status.live;
    state.status = fresh;
    if (changed) home(turn, box.value);
  }
}

async function submit(request, example) {
  leave?.(); leave = null;
  const turn = ++going;
  show("wait", { words: h("p", { class: "reading", role: "status", "aria-label": "Reading your request" }, h("span", {}, request)), body: h("p", { class: "mute" }, "Working out what to ask…"), bar: [] });
  stage.setMode("peek");
  try {
    const got = example === "school" ? await api("searches/school", "POST") : await api("searches", "POST", { request });
    if (turn !== going) return;
    try { localStorage.setItem("asked", "1"); } catch {}
    state.people = []; state.off.clear(); state.prep = null; state.focus = null; state.pinned = false; state.search = got;
    history.pushState(null, "", "#/s/" + got.id); check();
  } catch (error) { if (turn === going) home(turn, request, error.message || "Something went wrong. Please try again."); }
}

// ---- check: the request as one sentence ----

/** Works out the exact words for the calls while the user is still reading, so that calling starts at once. */
function prepare(wait = 700) {
  const s = state.search, turn = state.prep = { state: "working" };
  if (!s.details.area.trim() || unsure(s.details)) { state.prep = null; return; }
  clearTimeout(prepare.timer);
  turn.done = new Promise(resolve => prepare.timer = setTimeout(async () => {
    try {
      const { kind, ...details } = s.details, got = await api(`searches/${s.id}/details`, "PUT", details);
      if (state.prep !== turn || state.search?.id !== s.id) return resolve(false);
      state.search = got; turn.state = "ready";
    } catch (error) { turn.state = "wrong"; turn.why = error.message; }
    if (state.prep === turn && state.phase === "check") { cast(); check.more?.(); }
    resolve(turn.state === "ready");
  }, wait));
}

let skipped = new Set();
const schoolNote = "Practice schools are AI. Fees are made up.";

async function callFailed(s, error, wrong, go) {
  if (error.status === 409 && state.search === s) {
    try {
      const latest = await api("searches/" + s.id);
      if (state.search !== s) return;
      if (latest.rounds.length) { state.search = latest; draw(); return; }
    } catch (e) { error = e; }
  }
  fail(wrong, error.message); go.disabled = false;
}

function checkSchool(s) {
  const wrong = problem(), go = h("button", { type: "button", class: "main", disabled: !state.status.live, onclick: async () => {
    go.disabled = true;
    try {
      const next = await api(`searches/${s.id}/calls`, "POST", { practice: s.practice.map(p => p.id) });
      if (state.search === s) { state.search = next; draw(); }
    } catch (e) { await callFailed(s, e, wrong, go); }
  } }, "Call all three schools");
  show("check", { words: [h("h1", {}, "School fees"), h("p", {}, schoolNote)],
    body: [h("h2", {}, "Class 1 in Kukatpally"), h("p", {}, "We’ll ask each school these questions. No bargaining."),
      h("ol", { class: "stack school-asks" }, s.plan.asks.map(a => h("li", {}, a.text["en-IN"]))),
      wrong, h("div", { class: "dock" }, go)] });
  cast(); stage.setMode("peek");
}

function check() {
  if (state.search.find_out) return checkSchool(state.search);
  const s = state.search, d = s.details, edit = key => change(key, state.search.details, next => { Object.assign(state.search.details, next); prepare(); check(); });
  const go = h("button", { type: "button", class: "main big", id: "go" }), wrong = problem(), more = h("div", { class: "more" });
  const count = () => (s.practice.length || state.status.owners.length) - state.off.size + state.people.length;
  if (!state.prep && d.area && !unsure(d)) { if (s.plan) state.prep = { state: "ready", done: Promise.resolve(true) }; else prepare(0); }

  const label = text => go.replaceChildren(h("span", {}, text));
  check.more = () => {
    const p = state.prep, n = count();
    const links = state.people.length;
    label(state.people[0]?.dialled ? "Call for real" : !n ? "Choose who to call" : n === links ? `Make ${links} call link${links > 1 ? "s" : ""}` : links ? "Call and make links" : `Call ${n} place${n > 1 ? "s" : ""}`); go.disabled = !d.area || unsure(d) || p?.state === "wrong";
    fail(wrong, p?.state === "wrong" ? p.why : "");
    const out = state.search.plan && p?.state === "ready" ? state.search.plan.left_out : [];
    more.replaceChildren(...[out.length > 0 && h("div", { class: "calm" }, h("b", {}, "Will not be said"), out.map(x => h("p", {}, x.text ? `“${x.text}” ${x.why}` : `${x.label}: ${x.why}`)))].filter(Boolean));
  };
  go.onclick = async () => {
    if (!count()) return who();
    const seen = state.search.plan && state.prep?.state === "ready";
    go.disabled = true; go.setAttribute("aria-busy", "true"); label("Finding the numbers");
    const ok = await state.prep?.done;
    go.removeAttribute("aria-busy");
    if (!ok) return check.more();
    if (!seen && state.search.plan.left_out.length) return check.more();       // the user has not seen this yet
    const current = state.search;
    try {
      const body = { practice: state.search.practice.map(p => p.id).filter(id => !state.off.has(id)), people: state.people };
      let next;
      if (state.people[0]?.dialled) {
        const places = state.people.map(({ name, phone, lang }) => ({ name, phone, lang }));
        const maximum = places.length * state.status.phone.cost;
        const detail = h("span", {}, places.map(p => h("span", {}, p.name, " · ", p.phone, h("br"))),
          h("b", {}, `Up to ₹${maximum} for these calls.`), h("br"), "The AI will record each call. Only call people who agreed.");
        if (!await sure("Call these places?", detail, "Call now") || state.search !== current) return check.more();
        next = await api(`searches/${current.id}/phone`, "POST", { places, maximum, confirmed: true });
      } else {
        next = await api(`searches/${current.id}/calls`, "POST", body);
      }
      if (state.search === current) { state.search = next; state.people = []; draw(); }
    } catch (error) { if (state.search === current) { check.more(); await callFailed(current, error, wrong, go); } }
  };

  // One question at a time, and never in the way
  const open = d.basics.find((b, i) => !b.answer && !skipped.has(s.id + i)), at = d.basics.indexOf(open);
  const answer = h("input", { type: "text", maxLength: 160, "aria-label": open?.ask, placeholder: "Answer, or skip", enterKeyHint: "done" });
  const question = !d.area ? h("form", { class: "one", onsubmit: e => { e.preventDefault(); if (!where.value.trim()) return where.focus(); d.area = where.value.trim(); prepare(0); check(); } }, h("label", { htmlFor: "where" }, "Which area should it call in?"), h("div", { class: "line" }, h("input", { id: "where", type: "text", maxLength: 80, placeholder: "Ameerpet" }), h("button", { class: "main" }, "Set")))
    : unsure(d) ? h("div", { class: "one" }, h("p", {}, "Is ", h("b", {}, `₹${d.budget.toLocaleString("en-IN")}`), ` for each, or for all ${d.count} together?`), h("div", { class: "line" }, [[false, "For each"], [true, `For all ${d.count}`]].map(([all, text]) => h("button", { type: "button", class: "chip", onclick: () => { d.budget_for_all = all; prepare(0); check(); } }, text))))
    : open && h("form", { class: "one", onsubmit: e => { e.preventDefault(); if (!answer.value.trim()) return answer.focus(); open.answer = answer.value.trim(); prepare(); check(); } },
      h("p", {}, "They may ask: ", h("b", {}, open.ask)), h("div", { class: "line" }, answer, h("button", { class: "quiet", type: "submit" }, "Add"), h("button", { type: "button", class: "quiet mute", onclick: () => { skipped.add(s.id + at); check(); } }, "Skip")));
  const where = question && question.querySelector("#where");

  const adds = [!d.when && ["when", "a day"], d.ask_price && !d.budget && ["price", "a price"], d.ask_price && d.budget && !d.limit && ["price", "a top price"], d.ask_price && !d.must.length && ["must", "a must-have"], d.ask_price && !d.count && state.status.groups && ["count", "how many"], ["questions", "a question"], ["about", d.about || d.who ? null : "about you"]].filter(x => x && x[1]);
  show("check", {
    words: sentence(d, edit),
    body: [question, h("div", { class: "adds" }, h("span", { class: "mute" }, "Add"), adds.map(([key, text]) => h("button", { type: "button", class: "add", onclick: () => edit(key) }, text))),
      h("button", { type: "button", class: "whom", onclick: who }, h("span", {}, whoText(), h("small", {}, state.off.size === state.status.owners.length ? "" : state.people.length ? "Practice owners are AI, with made-up prices" : "Played by AI, with made-up prices")), h("span", { class: "change" }, "Change")),
      h("button", { type: "button", class: "add read", onclick: words }, "Read what it will say"), more, wrong, h("div", { class: "dock" }, go)],
  });
  cast(); stage.setMode("peek"); check.more();
}
function whoText() {
  if (state.people[0]?.dialled) return h("b", {}, state.people.map(p => p.name).join(", ") + " by phone");
  const n = (state.search.practice.length || state.status.owners.length) - state.off.size, p = state.people.length;
  return h("b", {}, [n && `${n} practice owner${n > 1 ? "s" : ""}`, p && `${p} ${p > 1 ? "people" : "person"}, by link`].filter(Boolean).join(" and ") || "Nobody yet");
}

async function words() {
  const box = h("div", { class: "stack" }, h("p", { class: "mute", role: "status" }, "Writing it out…"));
  panel("What it will say", () => box);
  if (!await state.prep?.done || !state.search?.plan) return box.replaceChildren(h("p", {}, state.prep?.why || "Set the area first."));
  const p = state.search.plan, out = h("div", { class: "stack script" }), langs = Object.keys(p.opening);
  const draw = lang => { out.replaceChildren(...[{ text: p.opening }, ...p.asks].map(a => caption({ text: a.text[lang], en: a.text["en-IN"], code: code(lang) }))); picks.forEach(b => b.setAttribute("aria-pressed", String(b.value === lang))); };
  const picks = langs.map(l => h("button", { type: "button", class: "chip", value: l, onclick: () => draw(l) }, state.status.languages[l] || l));
  box.replaceChildren(h("div", { class: "row" }, picks), out, h("p", { class: "mute" }, p.bargain_text), p.shares && h("p", { class: "mute" }, "It may also tell them: " + [p.shares].flat().join(" ")), h("p", { class: "small mute" }, "Translated by a model. It says it is an AI whenever it is asked."));
  draw("en-IN");
}

// ---- who to call ----

function who() {
  let start = false;
  panel("Who to call", close => {
    const s = state.search, all = s.practice.length ? s.practice : state.status.owners;
    const phone = state.status.phone;
    const picker = placePicker(s, state.status, state.people, places => {
      state.people = places;
      all.forEach(p => state.off.add(p.id));
      start = true;
      close();
    });
    return h("div", { class: "stack loose" },
      h("section", { class: "stack" }, h("h3", {}, "Practice owners"), h("p", { class: "mute" }, "Played by AI. Their prices are made up."),
        h("ul", { class: "people" }, all.map(p => h("li", {}, h("label", {}, face(p.id, "practice"), h("span", { class: "grow" }, h("b", {}, short(p.name)), h("small", {}, `${p.language.replace("Indian ", "")} · ${p.note}`)),
          h("input", { type: "checkbox", class: "switch", checked: !state.off.has(p.id), onchange: e => { e.target.checked ? state.off.delete(p.id) : state.off.add(p.id); } })))))),
      h("button", { type: "button", class: "quiet", onclick: () => {
        state.people = [];
        close();
      } }, "Use practice owners"),
      h("section", { class: "stack" }, h("h3", {}, "Real places"),
        h("p", { class: "mute" }, phone ? "Call Indian mobiles from 10 am to 7 pm. The AI call is recorded." : "Send a link on WhatsApp. They answer by voice. The AI call is recorded."),
        picker, !state.status.share && h("p", { class: "small mute" }, message("link_here_only"))));
  }, { onclose: () => {
    if (state.phase !== "check") return;
    check();
    if (start) document.querySelector("#go").click();
  } });
}

// ---- live ----

const settled = c => c.facts?.available !== false && (c.facts?.to_compare ?? c.facts?.amount) || null;
/** While a total is being asked about again, the last one they gave stays on the board, marked as not sure. */
const cost = c => state.search.find_out ? null : settled(c) || c.state === "live" && c.facts?.available !== false && c.lines.findLast(l => l.price)?.price || null;
const first = c => cost(c) ? Math.max(c.facts.first_amount || 0, cost(c) || 0) : null;
const round = () => state.search.rounds.at(-1);
const reacting = new Map();              // a face that just heard something: until when, and how it looks
let since = 0, weight = 0, over = null;                  // `over`: the call being followed has just ended

function live() {
  since = weight = 0; over = null; reacting.clear();
  if (!round().calls.some(c => c.id === state.focus)) state.focus = null;
  const stop = h("button", { type: "button", class: "tool", onclick: async () => { if (await sure("Stop all calls?", "You keep what has been said so far.", "Stop all")) api(`searches/${state.search.id}/stop`, "POST", {}).catch(e => toast(e.message)); } }, "Stop all");
  show("live", { words: [h("p", { class: "label", id: "leadline" }), h("p", { class: "lead", id: "lead" }), h("p", { class: "offline" }, message("connection_lost"))], bar: [stop], body: talk.shell() });
  talk.open({ onListen: listen, onNudge: state.search.find_out ? null : nudge, onAim: all => { if (!all) state.pinned = true; drawTalk(); }, onStop: id => api(`searches/${state.search.id}/stop`, "POST", { place: id }).catch(e => toast(e.message)), onSkip: () => ear.skip(), onFollow: () => { state.pinned = false; ear.stop(); drawLive(); } });
  cast(); stage.target = round().target || (state.search.details.ask_price ? state.search.plan?.budget ?? state.search.details.budget : null); stage.setMode("board");
  const tick = setInterval(() => { for (const [k, r] of reacting) if (performance.now() > r.until) { reacting.delete(k); drawBoard(); }
    if (over && performance.now() - over.at > 3500 && !(ear.id === over.id && ear.now) && round().calls.some(c => c.state === "live")) { over = null; state.pinned = false; ear.stop(); look(round().calls.find(c => c.state === "live").id, false, 9); drawLive(); } }, 300);
  leave = () => clearInterval(tick);
  drawLive();
}

/** Something happened on a call: move prices, and look where it matters unless the user is already looking at one. */
function changed(old, c) {
  if (!old || round().calls.length === 0) return;
  const was = cost(old), now = cost(c), line = c.lines.at(-1), fresh = c.lines.length > old.lines.length;
  if (was && now && now < was) { stage.drop(c.id, was - now); react(c.id, "gave", 2000); $("news").textContent = `${short(c.name)} came down ${rupees(was - now)}, to ${rupees(now)}.`; look(c.id, false, 3); }
  else if (was && now && now > was) react(c.id, "cross", 2500);
  else if (!was && now) look(c.id, false, 2);
  if (fresh && line.rival) { const from = round().calls.find(x => x.name === line.rival.name); if (from) stage.carry(from.id, c.id, line.rival.amount_text.split(" ")[0].replace(/[^\d₹,]/g, "") || line.rival.amount_text); react(c.id, "shock", 3200); look(c.id, false, 3); }
  else if (fresh) look(c.id, false, 1);
  if (old.lang !== c.lang) { const name = c.language.replace("Indian ", ""); stage.note(c.id, name); look(c.id, false, 3); $("news").textContent = `${short(c.name)}: switched to ${name}.`; }
  if (old.state !== c.state && c.state === "ended") { if (state.pinned && state.focus === c.id) over = { id: c.id, at: performance.now() }; look(c.id, false, 2); $("news").textContent = `${short(c.name)}: ${wire.ended(c.outcome)}.`; }
}
const react = (id, mood, ms) => reacting.set(id, { mood, until: performance.now() + ms });

/** A link nobody has sent yet stays in view. */
const open = c => c.link && c.state === "waiting";
const held = () => { const c = round().calls.find(c => c.id === state.focus); return c?.link && open(c) && talk.sent !== c.link; };

function look(id, pinned, w = 9) {
  const now = performance.now();
  if (pinned) { over = null; if (ear.on && ear.id !== id) ear.stop(); state.pinned = true; }
  else if (state.pinned || held() || state.focus === id && w <= weight || state.focus && state.focus !== id && now - since < (w > weight ? 1800 : 4500)) return;
  if (state.focus !== id) talk.turn();
  state.focus = id; since = now; weight = w;
  if (pinned) drawLive();
}

function mood(c) {
  const r = reacting.get(c.id); if (r && performance.now() < r.until) return r.mood;
  if (c.state === "waiting") return "waiting"; if (c.state === "ringing") return "ringing";
  if (c.state === "ended") return c.outcome === "price agreed" || c.outcome === "answered" ? "happy" : /AI|stop|broke|not available|hung|limit|link|closed/.test(c.outcome || "") ? "out" : "flat";
  return "idle";
}

function drawBoard() {
  const calls = round().calls, priced = state.search.find_out ? [] : calls.filter(cost), real = priced.filter(c => c.kind === "person"), set = real.length ? real : priced;      // a practice price never competes with a real one
  const best = [...set].sort((a, b) => cost(a) - cost(b))[0];
  for (const c of calls) {
    const last = ear.id === c.id && heard ? heard : c.lines.at(-1);
    stage.set(c.id, { mood: mood(c), price: cost(c), unsure: !!cost(c) && !settled(c), first: first(c), talk: c.state !== "live" ? "" : c.partial ? "them" : last?.who || "", offer: !state.search.find_out && c.state === "live" ? c.lines.findLast(l => l.offer)?.offer : null, chosen: c.id === state.focus, low: c === best, says: wire.state(c) });
  }
  stage.place();
  const lead = $("lead"), line = $("leadline"); if (!lead) return;
  const left = calls.filter(c => c.state !== "ended").length;
  if (state.search.find_out) {
    line.textContent = schoolNote;
    lead.textContent = left === calls.length ? "School fees" : `${calls.length - left} of ${calls.length} finished`;
    return;
  }
  if (best) { if (+lead.dataset.n !== cost(best)) { lead.textContent = rupees(cost(best)); lead.dataset.n = cost(best); } line.replaceChildren("Lowest so far, ", h("b", {}, short(best.name)), " ", tag(best.kind)); }
  else { lead.textContent = calls.some(c => c.state === "live") ? "On the line" : calls.every(c => c.state === "waiting") ? "Waiting for them" : `Calling ${calls.length} place${calls.length > 1 ? "s" : ""}`; line.textContent = left < calls.length ? `${calls.length - left} of ${calls.length} finished` : state.search.title; }
}

function drawTalk() {
  const c = round().calls.find(c => c.id === state.focus); if (!c) return;
  talk.draw(c, { heard: ear.id === c.id ? heard : null, listening: ear.id === c.id, behind: ear.queue.length, pinned: state.pinned, name: short(c.name), short, minutes: state.search.minutes });
}
function drawLive() {
  if (!state.focus) {
    const calls = round().calls;
    const active = calls.find(c => c.kind === "person" && ["ringing", "live"].includes(c.state));
    state.focus = (active || calls.find(open) || calls.find(c => c.state === "live") || calls[0]).id;
  }
  drawBoard(); drawTalk();
}

function listen() {
  if (ear.on) { state.pinned = false; ear.stop(); return drawLive(); }
  const c = round().calls.find(c => c.id === state.focus);
  state.pinned = true; ear.start(state.search.id, state.search.rounds.length - 1, c); drawLive();
}
async function nudge(text, everyone) { await api(`searches/${state.search.id}/nudge`, "POST", { text, place: everyone ? null : state.focus }); }

/** The last call ended. Hold for a moment, so the board is seen as it finished. */
function finish() {
  drawLive(); leave?.();
  const id = state.search.id, wait = setTimeout(() => { if (state.search?.id === id && state.phase === "live") { ear.stop(); done(); } }, calm.matches ? 0 : 1600);
  leave = () => clearTimeout(wait);
}

// ---- done ----

function done() {
  const view = result(state.search, { short, live: state.status.live, onSaved: next => state.search = next, onCalls: next => { state.search = next; state.focus = null; state.pinned = false; draw(); } });
  const links = invitations(round().calls, id => api(`searches/${state.search.id}/stop`, "POST", { place: id }).catch(e => toast(e.message)));
  if (links && !state.status.share && round().calls.some(open)) links.prepend(h("p", { class: "calm" }, message("link_here_only")));
  const waiting = round().calls.some(open);
  const onlyLinks = waiting && !state.search.results.length;
  show("done", { words: onlyLinks ? h("h1", {}, "Send your call links") : view.words,
    body: onlyLinks ? [links] : [links, ...view.body], bar: [] });
  cast(); stage.target = null;
  if (view.win) stage.set(view.win, { mood: view.happy ? "happy" : "flat" });
  stage.setMode("answer", { win: view.win, el: view.slot });
}

// ---- earlier searches ----

const HOW = { details: "Not called yet", who: "Not called yet", calls: "Calling now", result: "Finished" };
function historyList(compact = false) {
  const box = h("div", { class: "history" }, h("p", { class: "mute", role: "status" }, "Loading searches…"));
  async function load() {
    try {
      const past = await api("searches");
      const rows = past.map(p => h("li", {},
        h("a", { href: "#/s/" + p.id, "aria-current": p.id === state.search?.id ? "page" : null },
          h("b", {}, p.title), h("span", {}, p.answer || HOW[p.step]),
          h("small", {}, new Date(p.created * 1000).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }),
            p.kind && (p.kind === "person" ? " · Real person" : " · Practice"))),
        !compact && h("button", { type: "button", class: "round quiet", "aria-label": `Delete ${p.title}`, onclick: async () => {
          if (!await sure("Delete this?", message("delete"), "Delete")) return;
          try { await api("searches/" + p.id, "DELETE"); load(); refreshHistory(); } catch (e) { toast(e.message); }
        } }, icon("bin"))));
      box.replaceChildren(rows.length ? h("ul", { class: "past" }, rows) :
        h("div", { class: "stack" }, h("p", { class: "mute" }, message("nothing_yet")),
          !compact && h("a", { class: "button main", href: "#/" }, "New search")));
    } catch (e) {
      box.replaceChildren(h("p", { class: "error" }, e.message), h("button", { onclick: load }, "Try again"));
    }
  }
  load();
  return box;
}

function refreshHistory() {
  const sidebar = $("recent");
  if (sidebar) sidebar.replaceChildren(h("h2", {}, "Past searches"), historyList(true));
}

const wide = matchMedia("(min-width:900px)");
wide.addEventListener("change", () => navigation(state.phase));

function navigation(phase) {
  const nav = $("navigation");
  if (!nav) return;
  if (!nav.children.length) {
    const pages = [["home", "#/", "plus", "New"], ["searches", "#/searches", "clock", "Searches"]];
    if (!state.status.public) pages.push(["places", "#/places", "search", "Places"]);
    nav.replaceChildren(...pages.map(([key, href, symbol, text]) =>
      h("a", { href, "data-page": key }, icon(symbol), text)), h("aside", { id: "recent" }));
  }
  nav.hidden = phase === "live" || phase === "error";
  for (const link of nav.querySelectorAll(":scope > a")) {
    if (link.dataset.page === phase) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  if (phase !== "live" && wide.matches) refreshHistory();
}

addEventListener("hashchange", route);
$("skip").onclick = e => { e.preventDefault(); sheet.focus(); };
api("status").then(s => { know(state.status = s); route(); }).catch(error => {
  show("error", { words: h("h1", {}, "Can’t open Call Around"),
    body: [h("p", { class: "error" }, error.message), h("button", { class: "main", onclick: () => location.reload() }, "Try again")] });
});
