// The call list uses only the last price reported by each owner.
import { h, icon, rupees } from "./ui.js";

function status(c) {
  if (c.state === "ended") return "Done";
  if (c.state === "waiting") return "Waiting for them";
  if (c.state === "ringing") return "Ringing";
  const line = c.lines.findLast(l => l.who === "us");
  if (line?.offer || line?.rival) return "Bargaining";
  if (line?.move === "price") return "Asking the price";
  if (/^(confirm|check|all_in|for_one|clarify)/.test(line?.move || "")) return "Checking";
  return "On the call";
}

function amount(c) {
  if (c.facts?.available === false) return null;
  return c.facts?.to_compare ?? c.facts?.amount ?? null;
}

export function callList(board, onPick) {
  const buttons = new Map();
  const markEdge = () => {
    const more = board.scrollHeight - board.scrollTop - board.clientHeight > 4;
    board.classList.toggle("more-below", more);
  };
  board.onscroll = markEdge;
  return (calls, focus, school) => {
    const done = calls.filter(c => c.state === "ended").length;
    const kind = calls.some(c => c.kind === "person") ? "person" : "practice";
    const priced = school ? [] : calls.filter(c => amount(c) && c.kind === kind);
    const best = priced.reduce((a, c) => !a || amount(c) < amount(a) ? c : a, null);
    for (const c of calls) {
      let button = buttons.get(c.id);
      if (!button) {
        button = h("button", { class: "call-row", type: "button", onclick: () => onPick(c.id) });
        buttons.set(c.id, button);
        board.append(button);
      }
      button.setAttribute("aria-pressed", String(c.id === focus));
      const price = school ? null : amount(c), first = c.facts?.first_amount ?? c.lines.find(l => l.price)?.price;
      const line = c.lines.at(-1), latest = c.partial || line?.en || line?.text;
      const text = JSON.stringify([status(c), price, first, latest, c.language, line?.who, c.partial, c.outcome]);
      if (button.dataset.text === text) continue;
      button.dataset.text = text;
      button.replaceChildren(
        h("span", { class: "call-top" }, h("b", {}, c.name), h("span", { class: "call-state" }, status(c))),
        h("span", { class: "small mute" }, c.language.replace("Indian ", ""), c.kind === "practice" && " · Practice"),
        price ? h("span", { class: "call-price" }, first && h("span", {}, "First ", rupees(first)),
          h("b", {}, c.outcome === "price agreed" ? "Agreed " : "Now ", rupees(price))) : "",
        latest ? h("span", { class: "latest" }, h("b", {}, c.partial || line.who !== "us" ? "Owner " : "AI "), latest) : "",
        h("span", { class: "open-call" }, "Transcript", icon("next")));
    }
    markEdge();
    return `${done} of ${calls.length} done` + (best ? ` · Lowest so far ${rupees(amount(best))} at ${best.name}` : "");
  };
}
