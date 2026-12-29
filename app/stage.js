// Only an owner's reported price belongs on the board.
import { h, rupees, calm } from "./ui.js";

function status(c, school) {
  if (c.state === "ended") {
    if (c.outcome === "price agreed") return "Agreed";
    if (school || c.outcome === "answered") return "Done";
    return c.outcome === "price not fixed" ? "Not fixed" : "No deal";
  }
  if (c.state === "waiting") return "Waiting";
  if (c.state === "ringing") return "Ringing";
  const line = c.lines.findLast(l => l.who === "us");
  if (line?.offer || line?.rival) return "Bargaining";
  if (line?.move === "price") return "Asking price";
  if (/^(confirm|check|all_in|for_one|clarify)/.test(line?.move || "")) return "Checking";
  return "Talking";
}

function amount(c) {
  if (c.facts?.available === false) return null;
  return c.facts?.to_compare ?? c.facts?.amount ?? null;
}

function wave() {
  return h("span", { class: "wave", "aria-hidden": "true" }, Array.from({ length: 5 }, () => h("i")));
}

function row(c, onPick) {
  const state = h("span", { class: "call-state" });
  const language = h("span", { class: "small mute" });
  const price = h("b"), first = h("s");
  const latest = h("span", { class: "latest" });
  const button = h("button", { class: "call-row", type: "button", onclick: () => onPick(c.id) },
    h("span", { class: "call-top" }, h("b", {}, c.name), state),
    language, h("span", { class: "call-price" }, price, first),
    latest);
  return { button, state, language, price, first, latest };
}

function update(row, c, school, heard) {
  const { button, state, language, price, first, latest } = row;
  const label = status(c, school);
  if (state.textContent !== label) state.textContent = label;
  button.dataset.state = label;
  const lang = c.language.replace("Indian ", "") + (c.kind === "practice" ? " · Practice" : "");
  if (language.textContent !== lang) language.textContent = lang;
  const value = school ? null : amount(c);
  const initial = c.facts?.first_amount ?? c.lines.find(l => l.price)?.price;
  const was = value && initial > value ? rupees(initial) : "";
  if (first.textContent !== was) first.textContent = was;
  if (row.value !== value) {
    price.textContent = value ? rupees(value) : "";
    if (value && row.value > value && !calm.matches) {
      price.animate([{ transform: "translateY(-.7em)" }, { transform: "none" }],
        { duration: 220, easing: "ease-out" });
    }
    row.value = value;
  }
  const line = heard || c.lines.at(-1);
  const partial = !heard && c.partial;
  const text = partial || line?.en || line?.text;
  const speaker = partial || line?.who !== "us" ? "Owner" : "AI";
  const key = JSON.stringify([line?.n, text, speaker, c.state, !!heard, !!partial]);
  if (row.key === key) return;
  row.key = key;
  if (!text) {
    latest.textContent = c.state === "ringing" ? "Calling…" : "";
    return;
  }
  latest.replaceChildren(h("b", {}, speaker), ...(c.state === "live" ? [wave()] : []), " ", text);
}

// A rival is attached to the actual line that used it. Never guess from matching prices.
function usedQuote(calls, seen) {
  let quote;
  for (const to of calls) {
    for (const line of to.lines) {
      if (!line.rival) continue;
      const id = to.id + "/" + line.n;
      if (seen.has(id)) continue;
      seen.add(id);
      const from = calls.filter(c => c.name === line.rival.name && c.kind === to.kind && c.id !== to.id);
      if (from.length === 1) quote = { from: from[0], to, amount: line.rival.amount_text };
    }
  }
  return quote;
}

export function callList(board, lead, onPick) {
  const rows = new Map(), seen = new Set();
  const count = h("span"), lowest = h("b"), name = h("span");
  const summary = h("span", { class: "lowest" }, "Lowest so far ", lowest, name);
  const link = h("span", { class: "quote-link" });
  lead.append(count, summary, link);
  return (calls, focus, school, heard) => {
    const done = calls.filter(c => c.state === "ended").length;
    const kind = calls.some(c => c.kind === "person") ? "person" : "practice";
    const priced = school ? [] : calls.filter(c => amount(c) && c.kind === kind);
    const best = priced.reduce((a, c) => !a || amount(c) < amount(a) ? c : a, null);
    const progress = `${done} of ${calls.length} done`;
    if (count.textContent !== progress) count.textContent = progress;
    summary.hidden = school;
    const total = best ? rupees(amount(best)) : "—";
    if (lowest.textContent !== total) lowest.textContent = total;
    const place = best ? " at " + best.name : " Waiting for a price";
    if (name.textContent !== place) name.textContent = place;
    for (const c of calls) {
      if (!rows.has(c.id)) {
        const item = row(c, onPick);
        rows.set(c.id, item);
        board.append(item.button);
      }
      const item = rows.get(c.id);
      const selected = String(c.id === focus);
      if (item.button.getAttribute("aria-pressed") !== selected) item.button.setAttribute("aria-pressed", selected);
      update(item, c, school, c.id === focus && heard);
    }
    const quote = usedQuote(calls, seen);
    if (quote) {
      const { from, to, amount } = quote;
      const shortPrice = amount.match(/^₹[\d,]+/)?.[0] || amount;
      link.textContent = `${from.name}’s ${shortPrice} → ${to.name}`;
      for (const [id, { button }] of rows) {
        button.classList.toggle("quoted", id === from.id || id === to.id);
      }
      if (!calm.matches) link.animate([{ transform: "translateY(5px)" }, { transform: "none" }], 180);
    }
  };
}
