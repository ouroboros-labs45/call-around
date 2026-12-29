import { h, api, rupees, Trouble, calm } from "./ui.js";

// The shopkeeper game: you rent out a room, she rings you and bargains. Typed, so nothing is spoken.
const QUICK = ["₹9,500 a month, food included.", "Not less than that.", "Okay, ₹8,500. Last.", "Fine. Final."];

const LIMIT = 90;   // seconds, from her first line; the server keeps the same clock

export function game(show, alive) {
  let id = null, next = 0, over = false, timer = null, tick = null, started = null;
  const clock = h("p", { class: "game-clock", "aria-live": "off", hidden: true }, "1:30");
  const latest = () => requestAnimationFrame(() => { lines.lastElementChild?.scrollIntoView({ block: "nearest" }); form.parentNode.scrollIntoView({ block: "end", behavior: calm.matches ? "auto" : "smooth" }); });
  const lines = h("ol", { class: "game-lines", "aria-live": "polite" });
  const box = h("input", { type: "text", maxlength: 300, placeholder: "Say something as the owner", "aria-label": "Your reply", enterkeyhint: "send" });
  const send = async words => {
    words = (words ?? box.value).trim();
    if (!words || over || !id || box.readOnly) return;
    box.readOnly = true;
    const before = status.textContent;
    try {
      await api("games/" + id, "POST", { words });
      if (status.textContent === before) status.textContent = "On the call. Your turn after each line.";
      box.value = ""; lines.append(h("li", { class: "you" }, h("span", { class: "who" }, "You"), h("p", {}, words))); latest();
    } catch (error) {
      if (!box.value) box.value = words;
      status.textContent = error.message;
    } finally { box.readOnly = false; }
  };
  const form = h("form", { class: "game-say", onsubmit: e => { e.preventDefault(); send(); } }, box, h("button", { type: "submit", class: "button main" }, "Say"));
  const quick = h("div", { class: "chips" }, QUICK.map(q => h("button", { type: "button", class: "chip", onclick: () => send(q) }, q)));
  const hang = h("button", { type: "button", class: "button quiet", onclick: () => id && !over && api("games/" + id, "POST", { hang_up: true }).catch(() => {}) }, "Hang up");
  const status = h("p", { class: "small", role: "status" }, "Ringing…");
  const unavailable = error => {
    over = true;
    status.textContent = error.message || "The game didn’t start.";
    form.hidden = quick.hidden = hang.hidden = true;
    status.after(h("a", { href: "#/" }, "Back"));
    clearInterval(tick);
  };

  const words = [h("p", { class: "label" }, "You be the owner"), h("h1", { class: "huge" }, h("span", {}, "Don’t let her "), h("span", {}, "bring you down."))];
  const card = h("p", {}, "You rent out a room in Ameerpet. She asks for a room with meals. Type what an owner would say. She’s an AI, and nothing here is a real call.");
  show(words, [h("section", { class: "game" }, card, h("div", { class: "game-top" }, status, clock), lines, h("div", { class: "game-dock" }, quick, form), hang)]);

  const startClock = () => {
    if (started) return;
    started = Date.now(); clock.hidden = false;
    tick = setInterval(() => {
      const left = Math.max(0, LIMIT - Math.floor((Date.now() - started) / 1000));
      clock.textContent = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
      clock.classList.toggle("late", left <= 15);
      if (!left) clearInterval(tick);
    }, 250);
  };
  const end = e => {
    over = true; clearTimeout(timer); clearInterval(tick);
    const off = e.got ? h("div", { class: "game-end" },
      h("p", { class: "label" }, !e.agreed ? "Time’s up. Her best so far" : e.off ? "She took" : "She got"),
      h("p", { class: "game-off" }, e.off ? [rupees(e.off), h("span", {}, " off")] : "Nothing off"),
      h("p", { class: "game-from" }, h("s", {}, rupees(e.first)), h("b", {}, rupees(e.got)), h("span", {}, (e.not_counted || []).length ? " a month" : " a month in all")),
      e.extra && e.price && h("p", { class: "game-parts" }, `That is ${rupees(e.price)} + ${e.extra}.`),
      (e.not_counted || []).length > 0 && h("p", { class: "game-parts" }, `Not in this price: ${e.not_counted.join(", ")}.`),
      !e.agreed && h("p", { class: "game-not" }, "Not agreed. The call ran out of time."),
      h("p", { class: "big2" }, e.agreed ? e.line : "Close."))
      : h("div", { class: "game-end" }, h("p", { class: "big2" }, e.line));
    const caught = (e.caught || []).length ? h("div", { class: "game-caught" }, e.caught.map(c => h("p", {}, c))) : null;
    show([h("p", { class: "label" }, "You be the owner"), h("h1", { class: "huge" }, e.got && e.off ? (e.agreed ? "She got you." : "Almost got you.") : "Call over.")],
      [h("section", { class: "game" }, caught, off, lines,
        h("div", { class: "row" }, h("a", { class: "button main", href: "#/game", onclick: e => { e.preventDefault(); game(show, alive); } }, "Play again"), h("a", { class: "button quiet", href: "#/" }, "Back")))]);
    requestAnimationFrame(() => { document.getElementById("work").scrollTop = 0; });
  };
  const seen = e => {
    if (e.type === "line" && e.who === "us") { lines.append(h("li", { class: "her" }, h("span", { class: "who" }, "Her"), h("p", {}, e.text))); startClock(); latest(); }
    if (e.type === "state" && e.state === "live") status.textContent = "On the call. Your turn after each line.";
    if (e.type === "end") end(e);
  };
  const poll = async () => {
    if (!alive() || over) return;
    try { const got = await api(`games/${id}?after=${next}`); got.events.forEach(seen); next = got.next; }
    catch (error) { if (error instanceof Trouble) return unavailable(error); }
    timer = setTimeout(poll, 700);
  };
  api("games", "POST").then(got => { id = got.id; got.events.forEach(seen); next = got.next; box.focus(); poll(); })
    .catch(unavailable);
  return () => { over = true; clearTimeout(timer); clearInterval(tick); };
}
