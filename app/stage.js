// Only an owner's reported price belongs on the board.
import { h, rupees, calm, icon } from "./ui.js";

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

// Keep the newest complete replies that fit in the space below the price.
function fit(exchange) {
  const earlier = exchange.firstChild;
  for (const line of earlier.children) line.hidden = false;
  for (const line of earlier.children) {
    if (exchange.scrollHeight <= exchange.clientHeight) break;
    line.hidden = true;
  }
}

function row(c, onPick) {
  const state = h("span", { class: "call-state" });
  const language = h("span", { class: "small mute" });
  const price = h("b"), first = h("s");
  const latest = h("span", { class: "latest" });
  const earlier = h("span", { class: "earlier" });
  const exchange = h("span", { class: "exchange" }, earlier, latest);
  const button = h("button", { class: "call-row", type: "button", onclick: () => onPick(c.id) },
    h("span", { class: "call-top sign" }, h("b", {}, c.name), language),
    h("span", { class: "shutter", "aria-hidden": "true" }),
    h("span", { class: "call-state-wrap" }, icon("phone"), state),
    h("span", { class: "call-price" }, first, price), exchange);
  return { button, state, language, price, first, latest, earlier, exchange };
}

function update(row, c, school, heard, mixed) {
  const { button, state, language, price, first, latest } = row;
  const label = status(c, school);
  if (state.textContent !== label) state.textContent = label;
  button.dataset.state = label;
  button.classList.toggle("open", c.state === "live" || c.state === "ended" && label !== "No deal");
  const lang = c.language.replace("Indian ", "") + (mixed && c.kind === "practice" ? " / Practice" : "");
  if (language.textContent !== lang) language.textContent = lang;
  const value = school ? null : amount(c);
  const initial = c.facts?.first_amount ?? c.lines.find(l => l.price)?.price;
  const was = value && initial > value ? rupees(initial) : "";
  if (first.textContent !== was) first.textContent = was;
  if (row.value !== value) {
    price.textContent = value ? rupees(value) : "";
    if (value && row.value > value && !calm.matches) {
      price.animate([{ clipPath: "inset(0 100% 0 0)" }, { clipPath: "inset(0)" }],
        { duration: 220, easing: "ease-out" });
    }
    row.value = value;
  }
  const line = heard || c.lines.at(-1);
  const partial = !heard && c.partial;
  const text = partial || line?.en || line?.text;
  const speaker = partial || line?.who !== "us" ? "Owner" : "AI";
  const upto = heard ? c.lines.filter(l => l.n <= heard.n) : c.lines;
  const previous = (partial ? upto : upto.slice(0, -1)).slice(-3);
  const key = JSON.stringify([previous, line?.n, text, speaker, c.state, !!heard, !!partial]);
  if (row.key === key) return;
  row.key = key;
  row.earlier.replaceChildren(...previous.map(l => h("span", {},
    h("b", {}, l.who === "us" ? "AI" : "Owner"), " ", l.en || l.text)));
  if (!text) {
    latest.textContent = "";
    return;
  }
  latest.replaceChildren(h("b", {}, speaker), " ", text);
  fit(row.exchange);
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

// Animate a copy of the quote only when both places are on screen.
function travel(board, from, to, price) {
  if (calm.matches || !board.clientWidth) return;
  const first = from.getBoundingClientRect(), last = to.getBoundingClientRect();
  const visible = rect => rect.top < innerHeight && rect.bottom > 0;
  if (!visible(first) || !visible(last)) return;
  const chip = h("span", { class: "in-flight", "aria-hidden": "true" }, price);
  const startX = first.left + first.width / 2, startY = first.top + first.height / 2;
  const dx = last.left + last.width / 2 - startX, dy = last.top + last.height / 2 - startY;
  chip.style.left = startX + "px";
  chip.style.top = startY + "px";
  board.append(chip);
  const motion = chip.animate([
    { transform: "translate(-50%, -50%) scale(.8)", opacity: 0 },
    { transform: "translate(-50%, -50%)", opacity: 1, offset: .12 },
    { transform: `translate(calc(-50% + ${dx}px), calc(-50% + ${dy}px))`, opacity: 1, offset: .85 },
    { transform: `translate(calc(-50% + ${dx}px), calc(-50% + ${dy}px)) scale(.8)`, opacity: 0 }
  ], { duration: 650, easing: "ease-in-out" });
  motion.onfinish = motion.oncancel = () => chip.remove();
}

export function callList(board, lead, onPick) {
  const rows = new Map(), seen = new Set();
  const resize = new ResizeObserver(entries => entries.forEach(({ target }) => fit(target)));
  const count = h("span"), lowest = h("b"), name = h("span");
  const summary = h("span", { class: "lowest" }, h("span", { class: "lowest-label" }, "Lowest so far "), h("span", { class: "amount-window" }, lowest), name);
  const link = h("span", { class: "quote-link" });
  let quoted = false, timer;
  lead.append(count, summary, link);
  return (calls, focus, school, heard) => {
    const done = calls.filter(c => c.state === "ended").length;
    const kind = calls.some(c => c.kind === "person") ? "person" : "practice";
    const mixed = kind === "person" && calls.some(c => c.kind === "practice");
    const heardPrices = school ? [] : calls.filter(c => amount(c) && c.kind === kind);
    // A price nobody stood by at the end is not the lowest, as in the answer, unless there is nothing better.
    const stands = heardPrices.filter(c => c.state !== "ended" || status(c) === "Agreed");
    const priced = stands.length ? stands : heardPrices;
    const best = priced.reduce((a, c) => !a || amount(c) < amount(a) ? c : a, null);
    board.style.setProperty("--places", calls.length);
    const progress = `${done} of ${calls.length} done`;
    if (count.textContent !== progress) count.textContent = progress;
    summary.hidden = school;
    const total = best ? rupees(amount(best)) : "";
    if (lowest.textContent !== total) lowest.textContent = total;
    const place = best ? " at " + best.name : "Waiting for the first price";
    if (name.textContent !== place) name.textContent = place;
    summary.classList.toggle("unpriced", !best);
    for (const c of calls) {
      if (!rows.has(c.id)) {
        const item = row(c, onPick);
        rows.set(c.id, item);
        board.append(item.button);
        resize.observe(item.exchange);
      }
      const item = rows.get(c.id);
      const selected = String(c.id === focus);
      if (item.button.getAttribute("aria-pressed") !== selected) item.button.setAttribute("aria-pressed", selected);
      item.button.classList.toggle("best", c === best);
      update(item, c, school, c.id === focus && heard, mixed);
    }
    const quote = usedQuote(calls, seen);
    if (!quoted && !quote) {
      const active = calls.filter(c => c.state === "live").length;
      const ringing = calls.filter(c => c.state === "ringing").length;
      const state = active ? `${active} on the call` : ringing ? `${ringing} ringing` : "";
      if (link.textContent !== state) link.textContent = state;
    }
    if (quote) {
      quoted = true;
      clearTimeout(timer);
      timer = setTimeout(() => {
        quoted = false;
        link.textContent = "";
        for (const { button } of rows.values()) button.classList.remove("quoted");
      }, 6000);
      const { from, to, amount } = quote;
      const shortPrice = amount.match(/^₹[\d,]+/)?.[0] || amount;
      link.textContent = `Using ${from.name}’s ${shortPrice} at ${to.name}`;
      for (const [id, { button }] of rows) {
        button.classList.toggle("quoted", id === from.id || id === to.id);
      }
      travel(board, rows.get(from.id).button, rows.get(to.id).button, shortPrice);
    }
  };
}
