// "Before you go": what to see, what to skip, and what to check yourself. Only what the calls stored.
// One thing per screen: verdict → a place's file (tea, Prove it) → side by side → what a month costs. The rest is behind a tap.
// Shown as "Confirmed on the call" (tea in the data) and "Check this yourself" (leaves in the data). The user's own target comes from the search details, never from the page data.
import { h, api, rupees, spoken, calm } from "./ui.js";
import { hear } from "./talk.js";

const TEA = "Confirmed on the call", LEAF = "Check this yourself", NOBODY = "Didn’t say";
const TICKS = [["yes", "True"], ["no", "Not true"], ["cant", "Can’t tell"]], ASKED = [["yes", "Fine"], ["no", "Not fine"], ["cant", "Can’t tell"]];
const per = r => (r.amount_text || "").replace(/^[^\d₹]*₹?[\d,]+\s*/, "");      // "a month each": a group price never reads as one person's
const beside = r => (r.not_counted || []).join("; ");      // what their price leaves out: electricity by the meter, a joining fee, parts if needed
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

/** The words at the top: the verdict, said once. */
// The final price is available to screen readers throughout the animation.
const shown = new Set();
function agreedPrice(s, top, price) {
  const amount = h("span", { class: "agreed-price" }, rupees(price));
  const first = top.first_amount;
  const key = [s.id, top.place.id, top.round, price].join("/");
  if (calm.matches || !top.firm || !(first > price) || shown.has(key)) return amount;
  shown.add(key);
  const digits = h("span", { "aria-hidden": "true" }, rupees(first));
  amount.replaceChildren(h("span", { class: "unseen" }, rupees(price)), digits);
  const start = performance.now();
  function tick(now) {
    if (!amount.isConnected) return;
    const progress = Math.min(1, Math.max(0, (now - start) / 550));
    if (progress === 1 || calm.matches) {
      amount.textContent = rupees(price);
      return;
    }
    digits.textContent = rupees(Math.round(price + (first - price) * (1 - progress) ** 3));
    requestAnimationFrame(tick);
  }
  requestAnimationFrame(tick);
  return amount;
}

export function verdictWords(s, short) {
  if (s.before?.mode === "find_out")
    return [h("h1", {}, "School fees"), h("p", {}, "Practice schools are AI. Fees are made up."),
      h("p", { class: "below" }, "Class 1 in Kukatpally")];
  const b = s.before, top = s.results.find(r => r.place.id === b?.see[0]);
  const practice = s.results.some(r => r.kind === "practice");
  const note = practice && h("p", { class: "practice-note" }, "Practice owners are AI. Their prices are made up.");
  if (!top) return [
    h("h1", {}, s.best?.title || "No call was finished."),
    s.best?.detail && h("p", { class: "below" }, s.best.detail), note];
  const price = top.to_compare ?? top.amount;
  const pc = top.period_cost;
  const others = b.see.length > 1;
  const reason = pc ? "Lowest total cost for what you asked for." : others ? "Lowest agreed price for what you asked for." : "Agreed to cover what you asked for.";
  const quote = s.details.own_quote && /[^.]*quote you already have[^.]*\./.exec(s.best?.detail || "")?.[0];
  const totalAmount = pc ? pc.total : price;
  const totalUnit = pc ? ` for ${pc.label}` + (pc.fee_names?.length ? `, with the ${pc.fee_names.join(" and ")}` : "") : per(top) + (top.count > 1 && !/each/.test(per(top)) ? " each" : "");
  return [h("p", { class: "kick" }, "Best answer"),
    h("h1", {}, short(top.place.name)),
    h("p", { class: "total" }, pc ? rupees(totalAmount) : agreedPrice(s, top, price), h("small", {}, totalUnit)),
    pc && h("p", { class: "below" }, `${rupees(pc.monthly)} a month × ${pc.months}` + (pc.fees?.length ? " + " + pc.fees.map(f => `${rupees(f.amount)} ${f.name}`).join(" + ") : "")),
    pc?.deposit && h("p", { class: "below" }, `Refundable deposit (not counted): ${pc.deposit}`),
    !pc && top.first_amount && h("p", { class: "below" }, "First asked ", rupees(top.first_amount),
      top.first_amount > price && h("span", { class: "difference" }, `${rupees(top.first_amount - price)} less than first asked`)),
    h("p", { class: "reason" }, reason),
    !pc && beside(top) && h("p", { class: "below" }, `Not in this price: ${beside(top)}`),
    top.count > 1 && top.for_all_text && h("p", { class: "below" }, top.for_all_text),
    quote && h("p", { class: "below" }, quote),
    s.best?.lower && h("p", { class: "below lower-note" }, s.best.lower), note];
}

export function beforeYouGo(s, { short, callOf, acts, extra }) {
  if (s.before?.mode === "find_out") return findOut(s, { short, acts, extra });
  const b = s.before, rows = Object.fromEntries(s.results.map(r => [r.place.id, r])), files = Object.fromEntries(b.places.map(p => [p.id, p]));
  const name = id => short(rows[id].place.name), price = r => r.to_compare ?? r.amount, ticks = store(s.id), go = b.mode === "go";
  const box = h("div", { class: "byg-flow" });
  const open = (screen, ...args) => {
    if (box.isConnected && document.getElementById("navigation")) {
      const path = screen === home ? "" : screen === file ? "/place/" + args[0] : screen === compare ? "/compare" : "/costs";
      const hash = "#/s/" + s.id + path;
      if (location.hash !== hash) { location.hash = hash; return; }
    }
    document.getElementById("say")?.classList.toggle("byg-small", screen !== home);
    box.replaceChildren(...screen(...args).filter(Boolean));
    if (box.isConnected) {
      box.querySelector("button")?.focus({ preventScroll: true });
      document.getElementById("work").scrollTop = 0;
    }
  };
  const back = () => h("button", { type: "button", class: "quiet back", onclick: () => open(home) }, "‹ All places");
  const voice = r => {
    if (!r.firm) return "Price not promised.";
    if (!r.first_amount || r.first_amount === price(r)) return "Agreed at their first price.";
    return `First asked ${rupees(r.first_amount)}.`;
  };
  const scale = kind => Math.max(1, ...s.results.filter(r => r.kind === kind && r.amount)
    .map(r => Math.max(r.first_amount || 0, price(r))));
  const scales = { practice: scale("practice"), person: scale("person") };
  const placeRow = (id, why, desktop = false) => {
    const r = rows[id], f = files[id], top = rows[b.see[0]];
    const included = f.tea.filter(t => /^included$/i.test(t.text)).map(t => t.label);
    const detail = included.length ? "Includes " + included.map(t => t.toLowerCase()).join(", ") : r.covers_text;
    const reason = why
      ? (s.details.ask_price ? `Skip · ${why}` : r.suits && r.available ? "Answered" : r.outcome)
      : (top && id !== b.see[0] && r.amount && top.amount
        ? (price(r) > price(top) ? "Also agreed · costs more" : "Also agreed · same price")
        : r.firm ? "Agreed" : "");
    const first = r.first_amount, final = price(r);
    const bar = r.amount && first && h("span", {
      class: "price-bar", role: "img",
      "aria-label": `First asked ${rupees(first)}, last price ${rupees(final)}`,
      style: `--first:${100 * first / scales[r.kind]}%;--final:${100 * final / scales[r.kind]}%`
    });
    const answers = Object.entries(r.answers || {}).slice(0, 3)
      .map(([ask, said]) => h("small", { class: "said" }, `${cap(ask)}: ${said}`));
    const kind = r.kind === "practice" ? "Practice" : "Real person";
    if (desktop) {
      const show = () => open(file, id);
      return h("tr", { class: id === b.see[0] ? "best-row" : "", onclick: show },
        h("th", { scope: "row" }, h("button", { type: "button", class: "quiet" }, name(id)), h("small", {}, kind)),
        h("td", {}, first ? rupees(first) : "—"),
        h("td", {}, r.amount ? h("b", {}, rupees(final), r.count > 1 && " each") : "—", bar),
        h("td", {}, detail || "—", beside(r) && h("small", {}, `Not in it: ${beside(r)}`)),
        h("td", {}, answers.length ? answers : "—"),
        h("td", {}, reason || "Done"));
    }
    return h("button", { type: "button", class: "pick", onclick: () => open(file, id) },
      h("b", {}, name(id)),
      r.amount && h("span", { class: "num" }, rupees(final), r.count > 1 && h("small", {}, " each")),
      h("span", { class: "next", "aria-hidden": "true" }, "›"),
      bar,
      h("span", { class: "grow" }, h("small", { class: "place-status" }, kind,
        reason && " · " + reason),
        detail && h("small", {}, detail),
        answers,
        beside(r) && h("small", {}, `Not in it: ${beside(r)}`)));
  };
  const home = () => {
    const hasPeriod = b.see.some(id => rows[id]?.period_cost);
    const costsLabel = hasPeriod ? "What it really costs" : "What a month really costs";
    const places = desktop => [...b.see.map(id => placeRow(id, null, desktop)), ...b.skip.map(x => placeRow(x.id, x.why, desktop))];
    return [
      acts,
      h("section", { class: "byg comparison" }, h("div", { class: "row apart" }, h("h2", {}, "All places"),
        s.results.some(r => r.amount && r.first_amount) && h("span", { class: "bar-key" },
          h("span", {}, "First"), h("span", {}, "Last"))),
        places(false),
        h("table", { class: "place-table", "aria-label": "All places" },
          h("thead", {}, h("tr", {}, ["Place", "First asked", "Last price", "Included", "Answers", "Status"]
            .map(label => h("th", { scope: "col" }, label)))),
          h("tbody", {}, places(true)))),
      h("details", { class: "more-actions fold" }, h("summary", {}, "More options"),
        h("div", { class: "byg-more" },
          b.places.filter(p => rows[p.id].amount && rows[p.id].kind === (b.practice ? "practice" : "person")).length > 1 &&
            h("button", { type: "button", onclick: () => open(compare) }, "Side by side"),
          go && b.see.length > 0 && h("button", { type: "button", onclick: () => open(costs) }, costsLabel)),
        ...extra)];
  };

  // one place: its price in that voice, tea with the line it was said in, then Prove it
  const file = id => { const f = files[id], r = rows[id];
    const tea = f.tea.map(t => h("li", {}, play(s, t.line) || h("i", { class: "dot" }), h("span", {}, cap(t.label)), h("b", {}, cap(t.text))));
    const checks = [...f.leaves.map(l => ({ ...l, level: LEAF })), ...f.nobody.map(x => ({ ...x, level: NOBODY, why: "" }))].slice(0, 5);
    const check = c => { const k = `${id}:${c.label}`, ticksBox = h("div", { class: "tick" }), note = h("p", { class: "small" });
      const draw = () => { const v = ticks.get(k); ticksBox.replaceChildren(...(c.level === NOBODY ? ASKED : TICKS).map(([val, t]) => h("button", { type: "button", "aria-pressed": String(v === val), onclick: () => { ticks.set(k, v === val ? null : val); draw(); } }, t)));
        note.textContent = c.level === LEAF && v === "yes" ? "You checked. Now it’s confirmed." : c.level === LEAF && v === "no" ? "You checked. We were wrong about this one." : ""; };
      draw(); return h("li", {}, h("span", { class: "lv" + (c.level === NOBODY ? " none" : "") }, c.level), h("p", { class: "q" }, cap(c.label)), c.why && h("p", { class: "small" }, c.why),
        (c.lines || []).length > 0 && h("div", { class: "heard" }, c.lines.map((at, i) => { const b = play(s, at); return b && h("span", {}, b, c.lines.length > 1 ? (i ? "Later" : "First") : "Hear it"); })), h("p", { class: "small" }, h("b", {}, "Check: "), c.test), ticksBox, note); };
    return [back(),
      h("section", { class: "byg ink" }, h("h2", { class: "big2" }, name(id)), r.kind === "practice" && h("p", { class: "practice-note" }, "Practice owner. Prices are made up by AI."), r.amount && h("p", { class: "num huge2" }, rupees(price(r))), r.amount && h("p", { class: "soft" }, cap(per(r))), r.amount && h("p", { class: "soft" }, voice(r)), r.amount && beside(r) && h("p", { class: "soft" }, `Not in this price: ${beside(r)}`)),
      tea.length > 0 && h("section", { class: "byg" }, h("p", { class: "kick" }, TEA), h("ul", { class: "tea" }, tea)),
      checks.length > 0 && h("section", { class: "byg sun" }, h("h3", { class: "big2" }, "Check this yourself"), h("p", { class: "small" }, `${checks.length} ${checks.length === 1 ? "thing" : "things"} the phone couldn’t settle.`),
        h("ul", { class: "checks" }, checks.map(check)), h("p", { class: "small" }, "Visit as a normal customer. No recording, no going where you’re not let in, no pretending to be someone else.")),
      mine(s, r), h("button", { type: "button", class: "quiet", onclick: callOf(r) }, "Read the call")]; };

  // one detail across every place that gave a price: fits a phone, no wide table
  const compare = (label = "Price") => { const kind = b.practice ? "practice" : "person", places = b.places.filter(p => rows[p.id].amount && rows[p.id].kind === kind);
    const labels = ["Price", ...new Set(places.flatMap(p => p.tea.map(t => cap(t.label))).values())].filter(l => l !== "Visit time");
    const value = (p, l) => { if (l === "Price") { const r = rows[p.id]; return rupees(price(r)) + (r.count > 1 ? " each" : "") + (r.firm ? "" : ", not promised"); }
      const t = p.tea.find(x => cap(x.label) === l); return t ? cap(t.text) : p.leaves.some(x => cap(x.label) === l) ? "Said two things" : "Didn’t say"; };
    return [back(), h("section", { class: "byg" }, h("h2", { class: "big2" }, "Side by side"),
      b.practice && h("p", { class: "practice-note" }, "Practice owners are AI. Their prices are made up."),
      h("div", { class: "chips", role: "group", "aria-label": "Detail" }, labels.map(l => h("button", { type: "button", "aria-pressed": String(l === label), onclick: () => open(compare, l) }, l))),
      h("ul", { class: "across" }, places.map(p => { const v = value(p, label); return h("li", {}, h("span", {}, name(p.id)), h("b", { class: v === "Didn’t say" ? "mute" : "" }, v), label === "Price" && beside(rows[p.id]) && h("small", {}, `Not in it: ${beside(rows[p.id])}`)); })))]; };

  // a month really costs: what they said it covers, what is on top, and your own travel if you type it. Nothing guessed, empty is not counted
  const costs = () => { const travel = store(s.id + ":travel"), picks = b.see.map(id => rows[id]), sum = picks.map(() => h("b", { class: "num huge2" })), notes = picks.map(() => h("p", { class: "small" }));
    const said = (id, l) => files[id].tea.find(t => cap(t.label) === l);
    const unsaid = r => ["Food", "Electricity", "Water", "Other charges"].filter(l => !said(r.place.id, l));
    const onTop = r => ["Food", "Electricity", "Water", "Other charges"].filter(l => said(r.place.id, l) && /extra|meter|separate|alag/i.test(said(r.place.id, l).text) && !/₹\s?\d/.test(said(r.place.id, l).text));
    const open_ = r => [...unsaid(r), ...onTop(r), ...(r.not_counted || [])];
    const draw = () => picks.forEach((r, i) => { const t = +(travel.get(r.place.id) || 0); sum[i].textContent = rupees(price(r) + t) + (open_(r).length || !t ? "+" : "");
      const out = [...unsaid(r).map(l => l.toLowerCase()), ...(t ? [] : ["your travel"])];
      notes[i].textContent = out.length ? "Not in the total: " + out.join(", ") + "." + (unsaid(r).length ? " They didn’t say" + (t ? "." : ", and you haven’t typed your travel.") : "") : ""; notes[i].hidden = !out.length; });
    const card = (r, i) => { const id = r.place.id, parts = [["Rent they agreed", rupees(r.amount ?? price(r)) + (r.count > 1 ? " each" : "")],
        ...["Food", "Electricity", "Water", "Other charges"].map(l => [l, said(id, l) ? cap(said(id, l).text) : "Didn’t say"])];
      return h("div", { class: "cost-card" }, h("h3", { class: "big2" }, name(id)),
        h("ul", { class: "parts" }, parts.map(([l, v]) => h("li", { class: "line" }, h("span", {}, l), h("b", { class: v === "Didn’t say" ? "mute" : "" }, v)))),
        h("label", { class: "line" }, h("span", {}, "Your travel a month"), h("input", { type: "number", inputmode: "numeric", min: 0, placeholder: "₹", value: travel.get(id) || "", oninput: e => { travel.set(id, e.target.value); draw(); } })),
        sum[i], notes[i],
        (beside(r) || onTop(r).length > 0) && h("p", { class: "small" }, "Also not in the total: " + (beside(r) || onTop(r).join(", ").toLowerCase() + ", extra, amount not said") + ".")); };
    if (b.see.some(id => rows[id]?.period_cost)) {
      const pCards = picks.map(r => {
        const pc = r.period_cost;
        if (!pc) return null;
        const parts = [
          [`Monthly price (× ${pc.months})`, `${rupees(pc.monthly)} × ${pc.months} = ${rupees(pc.monthly * pc.months)}`],
          ...(pc.fees || []).map(f => [cap(f.name), rupees(f.amount)]),
        ];
        return h("div", { class: "cost-card" }, h("h3", { class: "big2" }, name(r.place.id)),
          h("ul", { class: "parts" }, parts.map(([l, v]) => h("li", { class: "line" }, h("span", {}, l), h("b", {}, v)))),
          h("b", { class: "num huge2" }, rupees(pc.total)),
          h("p", { class: "small" }, `For ${pc.label}` + (pc.fee_names?.length ? `, with the ${pc.fee_names.join(" and ")}` : "")),
          pc.deposit && h("p", { class: "small" }, `Refundable deposit (not counted): ${pc.deposit}`));
      }).filter(Boolean);
      return [back(), h("section", { class: "byg pink" }, h("h2", { class: "huge" }, "What it really costs"), b.practice && h("p", { class: "practice-note" }, "Practice owners are AI. Their prices are made up."), pCards,
        h("p", { class: "small" }, "Only what they said on the call. A refundable deposit is shown apart and never counted as cost."))];
    }
    const cards = picks.map(card); draw();
    return [back(), h("section", { class: "byg pink" }, h("h2", { class: "huge" }, "What a month really costs"), b.practice && h("p", { class: "practice-note" }, "Practice owners are AI. Their prices are made up."), cards,
      h("p", { class: "small" }, "Only what they said on the call, plus the travel you type. Anything they didn’t say is left out of the total, not guessed. Your travel stays on this phone."))]; };

  const [, , , screen, id] = location.hash.split("/");
  if (screen === "place" && files[id]) open(file, id);
  else if (screen === "compare") open(compare);
  else if (screen === "costs" && go && b.see.length) open(costs);
  else open(home);
  return box;
}

/** Only you see this: your own starting number, read from what you typed, hidden once their price is already at or below it. Never shared. */
function mine(s, r) {
  const aim = s.details.budget;
  if (!aim || !r.amount || (r.to_compare ?? r.amount) <= aim) return null;
  return h("div", { class: "mine" }, h("p", { class: "kick" }, "Only you see this"), h("p", { class: "line" }, h("span", {}, "Start at"), h("b", {}, rupees(aim))));
}

/** Find out only (school fees): what each place answered, put off or changed. A yearly total only when every fee was said clearly. */
const STATE = { answered: "", dodged: "Didn't say", changed: "Changed", unclear: "Not clear", "not said": "Didn't say" };
export function findOut(s, { acts, extra = [] }) {
  const b = s.before, names = Object.fromEntries(b.files.map(f => [f.id, f.name])), box = h("div", { class: "byg-flow school" });
  const open = (screen, ...a) => {
    box.replaceChildren(...screen(...a).filter(Boolean));
    if (box.isConnected) box.querySelector("button")?.focus({ preventScroll: true });
    box.scrollIntoView({ block: "start" });
  };
  const back = () => h("button", { type: "button", class: "quiet back", onclick: () => open(home) }, "‹ All places");
  const period = { once: "once", year: "a year", month: "a month", term: "a term" };
  const fee = (amount, per) => amount ? `${rupees(amount)} ${period[per]}` : "None";
  const said = i => {
    if (i.state === "changed") return h("b", {}, `First said ${fee(...i.first_fee)}, later said ${fee(...i.last_fee)}`);
    if (i.amount != null) return h("b", {}, fee(i.amount, i.per));
    return h("b", {}, i.english || "");
  };
  const outcomes = { "in progress": "Call cut off", "the call broke": "Call failed", "they hung up": "They hung up",
    "the app was closed during this call": "Call cut off when the app closed", "would not say": "Didn't say" };
  const status = f => f.outcome && f.outcome !== "answered" && h("small", {}, outcomes[f.outcome] || cap(f.outcome));
  const item = i => h("li", {}, h("span", {}, i.label), STATE[i.state] && h("span", { class: "lv" + (i.state === "not said" ? " none" : "") }, STATE[i.state]), said(i));
  const home = () => [
    b.totals.length > 0 && h("section", { class: "byg ink" }, h("p", { class: "kick" }, "First year, every fee said"),
      b.totals.map(t => h("button", { type: "button", class: "pick", onclick: () => open(file, t.id) }, h("span", { class: "grow" }, h("b", {}, names[t.id]), status(b.files.find(f => f.id === t.id))), h("span", { class: "num" }, rupees(t.first_year))))),
    b.no_total.length > 0 && h("section", { class: "byg sun" }, h("p", { class: "kick" }, "No total: a fee wasn’t clear"),
      b.no_total.map(x => h("button", { type: "button", class: "line", onclick: () => open(file, x.id) }, h("span", {}, h("b", {}, names[x.id]), status(b.files.find(f => f.id === x.id))), h("span", {}, x.missing.join(", "))))),
    h("div", { class: "byg-more" }, b.files.length > 1 && h("button", { type: "button", onclick: () => open(side) }, "Side by side")),
    acts, ...extra];
  const file = id => { const f = b.files.find(x => x.id === id);
    return [back(), h("section", { class: "byg ink" }, h("h2", { class: "big2" }, names[id]), status(f), h("p", { class: "soft" }, `Answered ${f.answered} of ${f.of}`),
      f.first_year != null && h("p", { class: "num huge2" }, rupees(f.first_year)), f.first_year != null && h("p", { class: "soft" }, "First year, one-time fees included")),
      h("section", { class: "byg" }, h("ul", { class: "tea" }, f.items.map(item))),
      f.missing.length > 0 && h("section", { class: "byg sun" }, h("p", { class: "kick" }, "Ask at the visit"), h("ul", { class: "tea" }, f.missing.map(m => h("li", {}, h("span", {}, m)))))]; };
  const side = () => [back(), ...b.side_by_side.map(row => h("section", { class: "byg" }, h("p", { class: "kick" }, row.label),
    h("ul", { class: "tea" }, Object.entries(row.by).map(([id, i]) => h("li", {}, h("span", {}, names[id]), STATE[i.state] && h("span", { class: "lv" }, STATE[i.state]), said(i))))))];
  open(home);
  return box;
}
