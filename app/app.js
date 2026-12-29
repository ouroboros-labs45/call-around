import { words as message } from "./words.js";
import { h, icon, api, toast, panel, sure, busy, rupees, calm, Trouble, know, caption, code } from "./ui.js";
import { CALLER } from "./faces.js";
import { callList } from "./stage.js";
import { Listener, hush } from "./sound.js";
import { dictation } from "./dictate.js";
import { summary, change, unsure } from "./request.js";
import { result } from "./result.js";
import { talk, wire, invitations } from "./talk.js";
import { romanise, rememberLetters } from "./roman.js";
import { game } from "./game.js";
import { placePicker, placesPage } from "./places.js";

const $ = id => document.getElementById(id), app = $("app"), say = $("say"), sheet = $("sheet"), tools = $("tools");
document.querySelector(".brand .o").innerHTML = CALLER;
romanise();

/** Everything the page knows. `prep`: whether what will be said on the calls is ready for the details on screen. */
export const state = { status: { live: true, languages: {}, owners: [] }, search: null, phase: "home", people: [], off: new Set(), prep: null, focus: null, pinned: false };
let socket = null, leave = null, going = 0;

let updateCalls;
const ear = new Listener(line => { heard = line; if (state.phase === "live") drawLive(); }, () => state.phase === "live" && drawTalk());
let heard = null;
const problem = () => h("p", { class: "error", role: "alert", hidden: true });
const fail = (where, text) => { where.textContent = text; where.hidden = !text; };
export const short = name => name;

// ---- moving between phases ----

function show(phase, { words, body, bar = [] }) {
  const moved = state.phase !== phase, opened = !state.phase; state.phase = phase; app.dataset.phase = phase;
  for (const [el, kids] of [[say, words], [sheet, body], [tools, bar]]) el.replaceChildren(...[kids].flat(9).filter(Boolean));
  if (!document.activeElement?.matches("input,textarea")) app.classList.remove("typing");      // the box that was typed in is gone
  if (moved) { $("work").scrollTop = 0; app.classList.remove("in"); void app.offsetWidth; app.classList.add("in"); }
  navigation(phase);
  $("action")?.replaceChildren();
  if (phase !== "live") { $("board").replaceChildren(); app.removeAttribute("data-transcript"); }
  if (phase !== "done" || !sheet.querySelector(".byg-flow")) say.classList.remove("byg-small");
  if (phase !== "done") say.classList.remove("won");
  const title = say.querySelector("h1") || say.firstElementChild;                     // the button that was pressed is gone: a screen reader goes on from the title
  if (moved && !opened && title && document.activeElement === document.body) { title.tabIndex = -1; title.focus({ preventScroll: true }); }
}

async function route() {
  leave?.(); leave = null; hush(); ear.stop();
  $("news").textContent = "";
  const turn = ++going, [, a, id, part, call] = location.hash.split("/");
  $("work").scrollTop = 0;
  try {
    if (a === "game") { disconnect(); state.search = null; leave = game((words, body) => show("game", { words, body }), () => turn === going); return; }
    if (a !== "s") {
      disconnect(); state.search = null; state.people = []; state.real = false; state.picker = null; state.off.clear(); state.prep = null;
      if (a === "searches") return show("searches", { words: h("h1", {}, "Searches"), body: historyList() });
      if (a === "places" && !state.status.public) return show("places", { words: h("h1", {}, "Places"), body: placesPage(state.status) });
      return await home(turn);
    }
    if (state.search?.id !== id) {
      disconnect(); state.people = []; state.real = false; state.picker = null; state.off.clear(); state.prep = null; state.focus = null; state.pinned = false;
      waitFor("Opening it");
      const got = await api("searches/" + id); if (turn !== going) return;
      state.search = got;
      rememberLetters(got);
    }
    if (state.search.busy) {
      state.focus = part === "call" ? call : null;
      state.pinned = !!state.focus;
      app.toggleAttribute("data-transcript", !!state.focus);
    }
    draw();
  } catch (error) {
    if (turn !== going) return;
    if (!(error instanceof Trouble)) console.error(error);
    show("home", { words: h("h1", {}, "This didn’t open"), body: h("div", { class: "stack" }, h("p", {}, error.message), h("a", { class: "button main", href: "#/" }, "Start again")) });

  }
}
const waitingRows = () => h("div", { class: "waiting-rows", "aria-hidden": "true" },
  h("span"), h("span"), h("span"));
const waitFor = text => show("wait", { words: h("p", { class: "reading", role: "status" }, text), body: waitingRows() });

/** The phase follows the search: nothing called yet, calling, or done. */
function draw() {
  const s = state.search;
  if (!s.rounds.length) return check();
  connect(s.id);
  if (s.busy) return live();
  done();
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
    if (!old) return;
    calls[i] = { ...m.call, link: old.link, notice: old.notice };
    if (state.phase === "live") { changed(old, calls[i]); ear.feed(calls[i]); drawLive(); }
  };
  const watching = () => state.search?.busy || state.search?.rounds.at(-1)?.calls.some(open);
  mine.onclose = () => { if (socket !== mine) return; if (watching()) lost(true); setTimeout(() => { if (socket === mine && watching()) { socket = null; connect(id); } }, 1200); };
}
function lost(yes) { app.classList.toggle("lost", yes); }

// ---- home ----

const TRY = [
  ["Movers", " for a 2BHK from Kondapur to Gachibowli on Saturday. Ask for the total with packing and unloading."],
  ["Cake", " by tomorrow evening in Jubilee Hills. Can they deliver a 1 kg eggless cake for ₹1,200?"],
  ["Cab", " for a day trip from Hyderabad to Warangal on Sunday. Fare for four, return with tolls?"],
  ["Laptop repair", " in Ameerpet. How much to replace a 14-inch Dell screen and can they finish by Friday?"],
  ["Geyser repair", " in Kukatpally today. It heats very slowly. Around ₹800, visit charge included."],
  ["In stock?", " Which shop in Begumpet has a 65W USB-C laptop charger in stock today? Just check stock, no bargaining."],
  ["Gym", " in Madhapur with a trainer after 7 pm. Ask for the monthly fee including training."],
  ["Tailor", " in Banjara Hills to stitch a lined blouse by Friday. Ask about fittings and the total cost."],
  ["Room to rent", " in Ameerpet with food for one person from next month. Ask about rent, deposit and night timings."],
  ["School fees", " for class 1 in Kukatpally. Ask about admission, tuition, books and bus fees.", "school"],
  ["Wedding photographer", " in Hyderabad for a wedding next month. Ask about a full day of photos and video for ₹40,000."],
  ["Function hall", " in Secunderabad for 100 guests next Saturday evening. Ask if the price includes chairs and cleaning."],
];

// A silent, shortened view of the actual recording. Only use prices already heard at each point.
function preview() {
  const link = h("a", { class: "preview", href: "example/#/s/recorded", "aria-label": "Watch recorded run, AI owners, made-up prices" });
  let timer, request = 0;
  const stop = () => { clearInterval(timer); request++; };
  async function load() {
    stop();
    if (!wide.matches || !link.isConnected) return;
    const current = request;
    try {
      const response = await fetch("example/replays/latest/replay.json");
      if (!response.ok) return;
      const rec = await response.json();
      if (current !== request || !link.isConnected || !wide.matches) return;
      const calls = rec.search.rounds[0].calls;
      const prices = rec.events.filter(e => e.facts?.to_compare || e.facts?.available === false);
      if (!prices.some(e => e.facts.to_compare)) return;
      const rows = calls.map(c => h("span", { class: "preview-row" },
        h("span", {}, c.name), h("b")));
      const lowest = h("b");
      const story = rec.story[0];
      const start = prices.find(e => e.facts.to_compare).at;
      const frames = story ? [start, story.dropped, story.used, story.answered, rec.seconds] :
        [start, rec.seconds];
      const caption = h("span", { class: "preview-caption" });
      link.replaceChildren(
        h("span", { class: "row apart" }, h("b", {}, "Recorded run, AI owners"), icon("play")),
        h("span", { class: "preview-title" }, rec.search.title),
        h("span", { class: "preview-prices" }, rows),
        h("span", { class: "preview-low" }, "Lowest so far", lowest),
        caption, h("span", { class: "small" }, "Made-up prices · Watch the run"));
      let index = 0;
      const showFrame = () => {
        const time = frames[index];
        const amounts = calls.map(c => {
          const facts = prices.findLast(e => e.place === c.id && e.at <= time)?.facts;
          return facts?.available === false ? null : facts?.to_compare;
        });
        rows.forEach((row, i) => {
          const value = amounts[i] ? rupees(amounts[i]) : "—";
          row.lastChild.textContent = value;
          row.classList.toggle("quoted", !!story && time >= story.used && time <= story.answered &&
            [story.from, story.to].includes(calls[i].id));
        });
        const offered = amounts.filter(Boolean);
        lowest.textContent = offered.length ? rupees(Math.min(...offered)) : "—";
        caption.textContent = story && time >= story.used
          ? `${calls.find(c => c.id === story.from).name}’s ${rupees(story.amount)} → ${calls.find(c => c.id === story.to).name}`
          : `${calls.length} calls at the same time`;
        index = (index + 1) % frames.length;
      };
      showFrame();
      if (!calm.matches) timer = setInterval(showFrame, 2600);
    } catch {
      // The regular recording link still works when the preview is unavailable.
    }
  }
  wide.addEventListener("change", load);
  calm.addEventListener("change", load);
  return { link, load, stop() {
    stop();
    wide.removeEventListener("change", load);
    calm.removeEventListener("change", load);
  } };
}

async function home(turn, text = "", trouble = "") {
  const wrong = problem(), on = state.status.live;
  const box = h("textarea", { id: "need", rows: 3, maxLength: 800, placeholder: TRY[0].join(""), "aria-label": "What do you need?", value: text });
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
    submit(box.value.trim(), schoolExample === box.value ? "school" : null);
  } }, box, h("div", { class: "keys" },
    h("div", { class: "voice" }, speak.button, h("label", {}, "Dictate in", speak.pick)), send));
  box.oninput = grow;
  box.onkeydown = e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); } };
  let schoolExample;
  const ideas = group => h("div", { class: "try" }, group.map(([a, b, example]) =>
    h("button", { type: "button", class: "chip", title: a + b, disabled: !on, onclick: () => {
      speak.stop();
      box.value = a + b;
      schoolExample = example === "school" ? box.value : null;
      grow();
      send.focus();
    } }, a)));
  const examples = h("div", { class: "stack" }, ideas(TRY.slice(0, 6)),
    h("details", { class: "fold" }, h("summary", {}, "More ideas"), ideas(TRY.slice(6))));
  let example = 0;
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  const rotate = setInterval(() => {
    if (!motion.matches && !box.value && document.activeElement !== box)
      box.placeholder = TRY[++example % 3].join("");
  }, 7000);
  speak.button.disabled = speak.pick.disabled = !on;
  let firstUse = true;
  try { firstUse = !localStorage.getItem("asked"); } catch {}
  const steps = firstUse && h("ol", { class: "steps" },
    [["mic", "Say what you need"], ["phone", "Compare replies"], ["tick", "Get one answer"]]
      .map(([symbol, text]) => h("li", {}, icon(symbol), text)));
  const rec = $("navigation") && preview();
  show("home", {
    words: [h("h1", {}, "What do you need?"), h("p", {}, "It phones several places at the same time. Ask a question or get the AI to bargain for you.")],
    body: [!on && h("p", { class: "calm" }, h("b", {}, "Calls are off. "), state.status.key ? message("calls_off_key") : message("calls_off_no_key")),
      form, wrong, on && examples, on && h("p", { class: "mute" }, "Practice owners are AI. Their prices are made up."),
      on && steps, h("div", { class: "home-links" }, h("a", { href: "example/" }, "Hear a recorded run"), on && h("a", { href: "#/game" }, "Play the owner")), rec?.link],
  });
  fail(wrong, trouble); grow();
  rec?.load();
  leave = () => { clearInterval(rotate); speak.stop(); rec?.stop(); };
  if (trouble) box.focus();
  const fresh = await api("status").catch(e => { if (turn === going) fail(wrong, e.message); return null; });
  if (fresh && turn === going) {
    const changed = fresh.live !== state.status.live;
    state.status = fresh;
    if (changed) { leave(); home(turn, box.value); }
  }
}

async function submit(request, example) {
  leave?.(); leave = null;
  const turn = ++going;
  show("wait", {
    words: h("h1", {}, "Check your request"),
    body: h("section", { class: "pending-request", "aria-busy": "true" },
      h("p", { class: "reading" }, request), waitingRows(),
      h("p", { class: "small", role: "status" }, "Working out what to ask…"))
  });
  try {
    const got = example === "school" ? await api("searches/school", "POST") : await api("searches", "POST", { request });
    if (turn !== going) return;
    try { localStorage.setItem("asked", "1"); } catch {}
    state.people = []; state.real = false; state.picker = null; state.off.clear(); state.prep = null; state.focus = null; state.pinned = false; state.search = got;
    history.pushState(null, "", "#/s/" + got.id); check();
  } catch (error) { if (turn === going) home(turn, request, error.message || "Something went wrong. Please try again."); }
}

// ---- check the request and choose who to call ----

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
    if (state.prep === turn && state.phase === "check") check.more?.();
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
  wrong.scrollIntoView?.({ block: "nearest" });
}

function checkSchool(s) {
  const wrong = problem(), go = h("button", { type: "button", class: "main", disabled: !state.status.live, onclick: async () => {
    go.disabled = true;
    go.setAttribute("aria-busy", "true");
    try {
      const next = await api(`searches/${s.id}/calls`, "POST", { practice: s.practice.map(p => p.id) });
      if (state.search === s) { state.search = next; draw(); }
    } catch (e) { await callFailed(s, e, wrong, go); }
    finally { go.removeAttribute("aria-busy"); }
  } }, "Call all three schools");
  show("check", { words: [h("h1", {}, "School fees"), h("p", {}, schoolNote)],
    body: [h("h2", {}, "Class 1 in Kukatpally"), h("p", {}, "We’ll ask each school these questions. No bargaining."),
      h("ol", { class: "stack school-asks" }, s.plan.asks.map(a => h("li", {}, a.text["en-IN"]))),
      wrong, h("div", { class: "dock" }, go)] });

}

function check() {
  if (state.search.find_out) return checkSchool(state.search);
  const s = state.search, d = s.details, edit = key => change(key, state.search.details, next => {
    Object.assign(state.search.details, next);
    state.picker = null;
    prepare(); check();
  });
  const go = h("button", { type: "button", class: "main big", id: "go" }), wrong = problem(), more = h("div", { class: "more" });
  const notice = h("p", { class: "practice-notice" }, "Practice owners are AI. Their prices are made up.");
  const owners = s.practice.length ? s.practice : state.status.owners;
  const count = () => state.real ? state.people.length : owners.length - state.off.size;
  if (!state.prep && d.area && !unsure(d)) { if (s.plan) state.prep = { state: "ready", done: Promise.resolve(true) }; else prepare(0); }

  const label = text => go.replaceChildren(h("span", {}, text));
  check.more = () => {
    const p = state.prep, n = count();
    const plural = n === 1 ? "" : "s";
    label(!n ? "Choose who to call" : !state.real ? `Call ${n} practice owner${plural}` :
      state.status.phone ? `Call ${n} number${plural}` : "See call options");
    go.disabled = !state.status.live || !n || !d.area?.trim() || unsure(d) || p?.state === "wrong" || go.hasAttribute("aria-busy");
    fail(wrong, p?.state === "wrong" ? p.why : "");
    const out = state.search.plan && p?.state === "ready" ? state.search.plan.left_out : [];
    more.replaceChildren(...[p?.state === "working" && h("p", { class: "small mute", role: "status" }, "Preparing what to say…"),
      p?.state === "wrong" && h("button", { onclick: () => { prepare(0); check.more(); } }, "Try again"),
      p?.state === "ready" && state.search.own_quote_note && h("p", { class: "mute small" }, state.search.own_quote_note),
      out.length > 0 && h("div", { class: "calm" }, h("b", {}, "Will not be said"), out.map(x => h("p", {}, x.text ? `“${x.text}” ${x.why}` : `${x.label}: ${x.why}`)))].filter(Boolean));
    if (p?.state === "wrong" && wrong.isConnected) wrong.scrollIntoView({ block: "center" });
  };
  go.onclick = async () => {
    if (!count()) return;
    const seen = state.search.plan && state.prep?.state === "ready";
    go.disabled = true; go.setAttribute("aria-busy", "true"); label("Preparing the calls…");
    const ok = await state.prep?.done;
    go.removeAttribute("aria-busy");
    if (!go.isConnected || state.search?.id !== s.id) return;
    if (!ok) return check.more();
    if (!seen && state.search.plan.left_out.length) {
      check.more();
      more.scrollIntoView({ block: "center" });
      return;
    }
    const current = state.search;
    if (state.real && !state.status.phone) {
      check.more();
      const choice = await phoneOptions(current, state.people);
      if (!go.isConnected || state.search !== current) return;
      if (choice === "practice") return pick(false);
      if (choice !== "link") return;
      go.disabled = true;
      label("Preparing the links…");
    }
    go.setAttribute("aria-busy", "true");
    try {
      const body = { practice: state.real ? [] : state.search.practice.map(p => p.id).filter(id => !state.off.has(id)), people: state.real ? state.people : [] };
      let next;
      if (state.real && state.status.phone) {
        const places = state.people.map(({ name, phone, lang }) => ({ name, phone, lang }));
        const maximum = places.length * state.status.phone.cost;
        const detail = h("span", {}, places.map(p => h("span", {}, p.name, " · ", p.phone, h("br"))),
          h("b", {}, `Up to ₹${maximum} for these calls.`), h("br"), "The AI will record each call. Only call people who agreed.");
        if (!await sure("Call these places?", detail, "Call now") || state.search !== current) {
          go.removeAttribute("aria-busy");
          return check.more();
        }
        next = await api(`searches/${current.id}/phone`, "POST", { places, maximum, confirmed: true });
      } else {
        next = await api(`searches/${current.id}/calls`, "POST", body);
      }
      if (state.search === current) { state.search = next; state.people = []; draw(); }
    } catch (error) { if (state.search === current) { check.more(); await callFailed(current, error, wrong, go); } }
    finally { go.removeAttribute("aria-busy"); }
  };

  // One question at a time, and never in the way
  const open = d.basics.find((b, i) => !b.answer && !skipped.has(s.id + i)), at = d.basics.indexOf(open);
  const answer = h("input", { type: "text", maxLength: 160, "aria-label": open?.ask, placeholder: "Answer, or skip", enterKeyHint: "done" });
  const question = !d.area?.trim() ? h("p", { class: "calm" }, "Set the area before calling.")
    : unsure(d) ? h("div", { class: "one" }, h("p", {}, "Is ", h("b", {}, `₹${d.budget.toLocaleString("en-IN")}`), ` for each, or for all ${d.count} together?`), h("div", { class: "line" }, [[false, "For each"], [true, `For all ${d.count}`]].map(([all, text]) => h("button", { type: "button", class: "chip", onclick: () => { d.budget_for_all = all; prepare(0); check(); } }, text))))
    : open && h("form", { class: "one", onsubmit: e => { e.preventDefault(); if (!answer.value.trim()) return answer.focus(); open.answer = answer.value.trim(); prepare(); check(); } },
      h("p", {}, "They may ask: ", h("b", {}, open.ask)), h("div", { class: "line" }, answer, h("button", { class: "quiet", type: "submit" }, "Add"), h("button", { type: "button", class: "quiet mute", onclick: () => { skipped.add(s.id + at); check(); } }, "Skip")));
  const choices = h("div", { class: "choices", role: "group", "aria-label": "Who to call" });
  const people = h("div", { class: "stack" });
  const pick = real => {
    state.real = real;
    notice.hidden = real;
    for (const button of choices.children) button.setAttribute("aria-pressed", String(button === choices.children[Number(real)]));
    if (real) {
      state.picker ||= placePicker(s, state.status, state.people, selected => {
        state.people = selected;
        check.more();
      });
      people.replaceChildren(state.picker);
    } else {
      people.replaceChildren(h("details", { class: "fold" }, h("summary", {}, "Choose practice owners"),
          h("ul", { class: "people" }, owners.map(p => h("li", {},
            h("label", {}, h("span", { class: "grow" }, h("b", {}, p.name), h("small", {}, p.language.replace("Indian ", "") + " · " + p.note)),
              h("input", { type: "checkbox", class: "switch", checked: !state.off.has(p.id), onchange: e => {
                e.target.checked ? state.off.delete(p.id) : state.off.add(p.id);
                check.more();
              } })))))));
    }
    check.more();
  };
  choices.append(h("button", { type: "button", onclick: () => pick(false) }, "Practice owners (AI, free to try)"),
    h("button", { type: "button", onclick: () => pick(true) }, "Real places"));
  show("check", {
    words: h("h1", {}, "Check your request"),
    body: [h("div", { class: "review" },
      summary(d, edit), h("section", { class: "call-choice stack" }, h("h2", {}, "Who to call"), choices, people, question,
        h("button", { type: "button", class: "add read", onclick: words }, "Read what it will say"),
        more, wrong, notice, go))],
  });
  pick(!!state.real);
  setAction();
}

const compact = matchMedia("(max-width:759px)");
function setAction() {
  const go = $("go"), action = $("action");
  if (!go || !action) return;
  const target = compact.matches ? action : sheet.querySelector(".call-choice");
  target.append(document.querySelector(".practice-notice"), go);
}
compact.addEventListener("change", setAction);

function phoneOptions(s, people) {
  return new Promise(resolve => {
    let choice;
    const best = s.results.find(r => r.place.id === s.best?.place && r.kind === "person" && r.firm && r.amount);
    const questions = s.plan.asks.map(a => h("li", {}, a.text["en-IN"]));
    panel("Phone calls", close => {
      const choose = value => () => { choice = value; close(); };
      return h("div", { class: "stack" },
        h("p", {}, "Phone calls aren’t connected here. Nothing was called."),
        h("button", { class: "main", onclick: choose("practice") }, "Try it with practice owners"),
        h("details", { class: "fold" }, h("summary", {}, "Call them yourself"),
          h("div", { class: "stack" },
            people.map(p => h("a", { href: "tel:" + p.phone }, p.name, " · ", p.phone)),
            best && h("p", {}, "Best price so far ", best.amount_text),
            h("p", {}, "Ask about ", s.title), h("ol", { class: "stack school-asks" }, questions))),
        !state.status.share && h("p", { class: "small mute" }, message("link_here_only")),
        h("button", { class: "quiet small mute", onclick: choose("link") }, "Send a call link instead"));
    }, { onclose: () => resolve(choice) });
  });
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

// ---- live ----

const round = () => state.search.rounds.at(-1);
const open = c => c.link && c.state === "waiting";
const sideBySide = matchMedia("(min-width:800px)");

function live() {
  const s = state.search;
  if (!round().calls.some(c => c.id === state.focus)) state.focus = null;
  const stop = h("button", { type: "button", class: "tool", onclick: async () => {
    if (await sure("Stop all calls?", "You keep what has been said so far.", "Stop all") && state.search?.id === s.id)
      api(`searches/${s.id}/stop`, "POST", {}).catch(e => toast(e.message));
  } }, "Stop all");
  const back = h("button", { class: "quiet show-list", onclick: () => {
    if ($("navigation")) history.replaceState(null, "", "#/s/" + s.id);
    ear.stop();
    app.removeAttribute("data-transcript");
    state.pinned = false;
    $("work").scrollTop = 0;
    $("board").querySelector('[aria-pressed="true"]')?.focus();
  } }, "‹ All places");
  show("live", { words: [h("h1", {}, s.title), h("div", { id: "lead", role: "status" }),
    round().calls.some(c => c.kind === "practice") && h("p", { class: "mute small" },
      s.find_out ? schoolNote : "Practice owners are AI. Their prices are made up."),
    h("p", { class: "offline" }, message("connection_lost"))], bar: [stop], body: [back, ...talk.shell()] });
  $("board").replaceChildren();
  updateCalls = callList($("board"), $("lead"), id => {
    if (ear.on && ear.id !== id) ear.stop();
    state.focus = id;
    state.pinned = true;
    talk.turn();
    app.dataset.transcript = "open";
    if ($("navigation") && !sideBySide.matches) {
      const change = location.hash.includes("/call/") ? "replaceState" : "pushState";
      history[change](null, "", "#/s/" + s.id + "/call/" + id);
    }
    drawLive();
    if (!sideBySide.matches) { $("work").scrollTop = 0; back.focus({ preventScroll: true }); }
  });
  talk.open({ onListen: listen, onNudge: s.find_out ? null : nudge,
    onAim: all => { if (!all) state.pinned = true; drawTalk(); },
    onStop: id => api(`searches/${s.id}/stop`, "POST", { place: id }).catch(e => toast(e.message)),
    onSkip: () => ear.skip(), onFollow: () => { state.pinned = false; ear.stop(); drawLive(); } });
  drawLive();
}

function changed(old, c) {
  if (!old) return;
  if (!state.pinned && c.state === "live" && (old.state !== c.state || c.lines.length > old.lines.length)) {
    state.focus = c.id;
    talk.turn();
  }
  if (old.lang !== c.lang) $("news").textContent = `${c.name}: switched to ${c.language}.`;
  if (old.state !== c.state && c.state === "ended") $("news").textContent = `${c.name}: ${wire.ended(c.outcome)}.`;
}

function drawBoard() {
  const lead = $("lead");
  if (!lead) return;
  updateCalls(round().calls, state.focus, state.search.find_out, ear.id === state.focus && heard);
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

async function findReal(s) {
  leave?.(); leave = null;
  const turn = ++going, request = s.details.request || s.title;
  show("wait", { words: h("p", { class: "reading", role: "status" }, h("span", {}, request)), body: h("p", { class: "mute" }, "Opening your request…"), bar: [] });
  try {
    const got = await api("searches", "POST", { request });
    if (turn !== going) return;
    state.people = []; state.real = true; state.picker = null; state.off.clear(); state.prep = null; state.focus = null; state.pinned = false; state.search = got;
    history.pushState(null, "", "#/s/" + got.id); check();
  } catch (error) { if (turn === going) home(turn, request, error.message || "Something went wrong. Please try again."); }
}

function done() {
  if (location.hash.includes("/call/")) history.replaceState(null, "", "#/s/" + state.search.id);
  const links = invitations(round().calls, id => api(`searches/${state.search.id}/stop`, "POST", { place: id }).catch(e => toast(e.message)));
  if (links && !state.status.share && round().calls.some(open)) links.prepend(h("p", { class: "calm" }, message("link_here_only")));
  const waiting = round().calls.some(open);
  const onlyLinks = waiting && !state.search.results.length;
  const hasWinner = !onlyLinks && !!state.search.best && state.search.before?.mode !== "find_out" &&
    state.search.results.some(r => r.place.id === (state.search.before ? state.search.before.see[0] : state.search.best?.place));
  const view = !onlyLinks && result(state.search, { short, live: state.status.live, isPublic: !!state.status.public,
    onFindReal: findReal,
    onCalls: next => { state.search = next; state.focus = null; state.pinned = false; draw(); } });
  show("done", { words: onlyLinks ? h("h1", {}, "Waiting for replies") : view.words,
    body: onlyLinks ? [links] : [links, ...view.body], bar: [] });
  say.classList.toggle("won", hasWinner);
}

// ---- earlier searches ----

const HOW = { details: "Not called yet", who: "Not called yet", calls: "Calling now", result: "Finished" };
function pastAnswer(p, compact) {
  const text = p.answer || HOW[p.step];
  const match = !compact && text.match(/^(.+?): (₹[\d,]+)(.*)$/);
  if (!match) return h("span", {}, text);
  return [h("span", {}, match[1]), h("b", { class: "past-price" }, match[2], h("small", {}, match[3].trim()))];
}

function historyList(compact = false) {
  const box = h("div", { class: "history" }, h("p", { class: "mute", role: "status" }, "Loading searches…"), waitingRows());
  async function load() {
    try {
      const past = await api("searches");
      const rows = past.map(p => h("li", {},
        h("a", { href: "#/s/" + p.id, "aria-current": p.id === state.search?.id ? "page" : null },
          h("b", {}, p.title), pastAnswer(p, compact),
          h("small", {}, new Date(p.created * 1000).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }),
            p.kind && (p.kind === "person" ? " · Real person" : " · Practice"))),
        !compact && h("button", { type: "button", class: "round quiet", "aria-label": `Delete ${p.title}`, onclick: async () => {
          if (!await sure("Delete this?", message("delete"), "Delete")) return;
          try { await api("searches/" + p.id, "DELETE"); load(); refreshHistory(); } catch (e) { toast(e.message); }
        } }, icon("bin"))));
      box.replaceChildren(rows.length ? h("ul", { class: "past" }, rows) :
        h("div", { class: "stack empty-searches" }, !compact && icon("clock"), h("p", { class: "mute" }, message("nothing_yet")),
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

// The bottom bar makes room for the keyboard. It returns a moment late, so that it never moves what is being tapped.
let settle;
addEventListener("focusin", e => { if (e.target.matches("input[type=text],input[type=number],textarea")) { clearTimeout(settle); app.classList.add("typing"); } });
addEventListener("focusout", () => { clearTimeout(settle); settle = setTimeout(() => app.classList.remove("typing"), 300); });
