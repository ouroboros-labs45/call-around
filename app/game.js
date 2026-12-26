import { h, api, rupees, Trouble } from "./ui.js";

// The shopkeeper game: you own the PG, she rings you and bargains. Typed, so nothing is spoken.
const QUICK = ["₹9,500 a month, food included.", "Not less than that.", "Okay, ₹8,500. Last.", "Fine. Final."];

export function game(show, alive) {
  let id = null, next = 0, over = false, timer = null;
  const lines = h("ol", { class: "game-lines", "aria-live": "polite" });
  const box = h("input", { type: "text", maxlength: 300, placeholder: "Say something as the owner", "aria-label": "Your reply", enterkeyhint: "send" });
  const send = async words => {
    words = (words ?? box.value).trim();
    if (!words || over || !id) return;
    box.value = ""; lines.append(h("li", { class: "you" }, h("span", { class: "who" }, "You"), h("p", {}, words)));
    await api("games/" + id, "POST", { words }).catch(() => {});
  };
  const form = h("form", { class: "game-say", onsubmit: e => { e.preventDefault(); send(); } }, box, h("button", { type: "submit", class: "button main" }, "Say"));
  const quick = h("div", { class: "chips" }, QUICK.map(q => h("button", { type: "button", class: "chip", onclick: () => send(q) }, q)));
  const hang = h("button", { type: "button", class: "button quiet", onclick: () => id && !over && api("games/" + id, "POST", { hang_up: true }).catch(() => {}) }, "Hang up");
  const status = h("p", { class: "small", role: "status" }, "Ringing…");

  const words = [h("p", { class: "label" }, "You be the owner"), h("h1", { class: "huge" }, h("span", {}, "Don’t let her "), h("span", {}, "bring you down."))];
  const card = h("p", {}, "You own a PG room in Ameerpet with food. She calls for a room. Type what an owner would say. She’s an AI, and nothing here is a real call.");
  show(words, [h("section", { class: "game" }, card, status, lines, quick, form, hang)]);

  const end = e => {
    over = true; clearTimeout(timer);
    const off = e.got ? h("div", { class: "game-end" },
      h("p", { class: "label" }, "She took"),
      h("p", { class: "num huge2" }, rupees(e.off) + " off."),
      h("p", {}, h("s", {}, rupees(e.first)), " → ", h("b", {}, rupees(e.got) + " a month")),
      h("p", { class: "big2" }, e.line))
      : h("div", { class: "game-end" }, h("p", { class: "big2" }, e.line));
    show([h("p", { class: "label" }, "You be the owner"), h("h1", { class: "huge" }, e.got && e.off ? "She got you." : "Call over.")],
      [h("section", { class: "game" }, off, lines,
        h("div", { class: "row" }, h("a", { class: "button main", href: "#/game", onclick: e => { e.preventDefault(); game(show, alive); } }, "Play again"), h("a", { class: "button quiet", href: "#/" }, "Back")))]);
  };
  const seen = e => {
    if (e.type === "line" && e.who === "us") lines.append(h("li", { class: "her" }, h("span", { class: "who" }, "Her"), h("p", {}, e.text)));
    if (e.type === "state" && e.state === "live") status.textContent = "On the call. Your turn after each line.";
    if (e.type === "end") end(e);
  };
  const poll = async () => {
    if (!alive() || over) return;
    try { const got = await api(`games/${id}?after=${next}`); got.events.forEach(seen); next = got.next; }
    catch (error) { if (error instanceof Trouble) { status.textContent = error.message; over = true; return; } }
    timer = setTimeout(poll, 700);
  };
  api("games", "POST").then(got => { id = got.id; got.events.forEach(seen); next = got.next; box.focus(); poll(); })
    .catch(error => { status.textContent = error.message || "The game didn’t start."; over = true; });
  return () => { over = true; clearTimeout(timer); };
}
