// The board. Every place hangs from the telephone wire on its own line: the lower it hangs, the lower its price.
import { h, rupees, calm } from "./ui.js";
import { CALLER, face } from "./faces.js";

const HANG = { phone: 54, wide: 84 }, LOOSE = [.3, .72, .12, .56, .34];     // how low each one hangs while nothing is being compared

export class Stage {
  /** `el` holds the faces, `above` is the text they hang under. `onPick(id)` is called when one is tapped. */
  constructor(el, above, onPick) {
    this.el = el; this.above = above; this.onPick = onPick; this.spots = new Map(); this.mode = "peek"; this.target = null; this.slot = null; this.taken = [];
    this.wire = h("i", { class: "wire" }); this.aim = h("i", { class: "aim" }, h("span", {})); this.list = h("ul", { class: "spots" });
    el.append(this.wire, this.aim, this.list);
    const seen = new ResizeObserver(() => this.place(true)); seen.observe(el); seen.observe(above);
  }

  /** Who is on the board: [{ id, kind, name }]. Faces already there stay and move. */
  cast(people) {
    const keep = new Set(people.map(p => p.id));
    for (const [id, s] of this.spots) if (!keep.has(id)) { s.el.classList.add("gone"); setTimeout(() => s.el.remove(), 300); this.spots.delete(id); }
    for (const p of people) {
      let s = this.spots.get(p.id);
      if (s && s.kind !== p.kind) { s.el.remove(); this.spots.delete(p.id); s = null; }
      if (!s) {
        const f = face(p.id, p.kind, p.name), amount = h("b", { class: "amount" }), name = h("span", { class: "name" }), ours = h("span", { class: "ours" }, h("i", {}), h("b", {}));
        ours.firstChild.innerHTML = CALLER;
        const button = h("button", { type: "button", onclick: () => this.onPick(p.id) }, h("i", { class: "cord" }), f, amount, name);
        s = { el: h("li", { class: "spot" }, button, ours), ours, offer: null, button, face: f, amount, name, kind: p.kind, price: null, first: null, shown: null, mood: "" };
        this.spots.set(p.id, s); s.fresh = true;
      }
      s.name.textContent = p.name; s.full = p.name;
      this.list.append(s.el);
    }
    this.order = people.map(p => p.id);
    this.place();
  }

  setMode(mode, slot) { this.mode = mode; this.slot = slot; this.place(); }

  /** One place's state: mood, price now, first ask, a few words for a screen reader. */
  set(id, { mood, price, first, says, talk, chosen, low, unsure, offer = null }) {
    const s = this.spots.get(id); if (!s) return;
    if (mood !== s.mood) { s.mood = mood; s.el.dataset.mood = mood; }
    s.el.dataset.talk = talk || ""; s.el.classList.toggle("chosen", !!chosen); s.el.classList.toggle("low", !!low); s.el.classList.toggle("unsure", !!unsure);
    s.button.setAttribute("aria-label", [s.full, says, price && rupees(price) + (unsure ? ", being checked" : "")].filter(Boolean).join(", "));
    s.button.setAttribute("aria-pressed", String(!!chosen));
    if (offer !== s.offer) { s.offer = offer; if (offer) s.ours.lastChild.textContent = rupees(offer); }
    s.first = first || s.first;
    if (price !== s.price) { const was = s.price; s.price = price; this.roll(s, was, price); }
  }

  roll(s, from, to) {
    cancelAnimationFrame(s.raf);
    if (!to) { s.amount.textContent = ""; return; }
    if (!from || calm.matches) { s.amount.textContent = rupees(to); return; }
    const began = performance.now();
    const step = now => { const t = Math.min(1, (now - began) / 900); s.amount.textContent = rupees(Math.round(from + (to - from) * (1 - (1 - t) ** 3))); if (t < 1) s.raf = requestAnimationFrame(step); };
    s.raf = requestAnimationFrame(step);
  }

  /** Works out where everyone goes. The scale is the same for all, so heights can be compared. */
  place(now) {
    const W = this.el.clientWidth, H = this.el.clientHeight, ids = this.order || []; if (!W || !ids.length) return;
    const wide = W > 520, n = ids.length, col = Math.max(wide ? 96 : 66, W / n);
    this.list.style.width = this.wire.style.width = this.aim.style.width = `${Math.max(W, col * n)}px`;
    const prices = ids.map(id => this.spots.get(id)).flatMap(s => s.price ? [s.price, s.first, wide && s.offer] : []).concat(this.target || []).filter(Boolean);
    const high = Math.max(...prices), low = Math.min(...prices), room = Math.max(high - low, high * 0.05);
    const priced = prices.length > (this.target ? 1 : 0), top = this.above.offsetTop + this.above.offsetHeight + (wide ? 44 : 30), space = H - top;
    // on a wide screen they hang from the wire from the start, loosely; when the calls begin they are level, until there are prices to compare
    const hang = wide && this.mode === "peek" && space > 260; this.el.dataset.mode = hang ? "hang" : this.mode; this.el.classList.toggle("sway", hang || wide && this.mode === "board" && !priced);
    const large = Math.min(150, col - 24, space * .45), size = hang || wide && this.mode === "board" && !priced ? large : this.mode === "board" ? Math.min(wide ? HANG.wide : HANG.phone, col - 12) : Math.min(wide ? 190 : 82, col * 0.97);
    const bottom = Math.max(top + 40, H - size - 100), level = top + (bottom - top) * .32, y = v => top + (high - v) / room * (bottom - top);
    this.el.classList.toggle("still", !!now); this.el.style.setProperty("--wire", `${top - 16}px`);
    ids.forEach((id, i) => {
      const s = this.spots.get(id); let x = col * (i + 0.5), at, k = size / 100, fade = 1;
      if (this.mode === "board") at = s.price ? y(s.price) : priced ? top : level;
      else if (hang) at = top + 24 + LOOSE[i % 5] * Math.max(0, H - size - 48 - top - 24);
      else if (this.mode === "peek" || wide && this.slot?.win !== id) at = H - size * (wide ? 0.8 : 0.72) + (i % 2 ? size * 0.09 : 0);
      else {
        const box = this.slot?.win === id && this.slot.el.getBoundingClientRect(), here = this.el.getBoundingClientRect();
        if (box) { x = box.left - here.left + box.width / 2; at = box.top - here.top; k = box.width / 100; } else { at = H + 20; fade = 0; }
      }
      s.el.style.setProperty("--x", `${x}px`); s.el.style.setProperty("--y", `${at}px`); s.el.style.setProperty("--k", k); s.el.style.setProperty("--size", `${k * 100}px`); s.el.style.setProperty("--col", `${col}px`);
      s.el.style.opacity = fade; s.el.style.visibility = fade ? "" : "hidden"; s.button.tabIndex = this.mode === "board" ? 0 : -1;
      // our own offer climbs from below to meet their price
      const show = this.mode === "board" && s.price && s.offer && s.offer < s.price; s.ours.classList.toggle("on", !!show);
      if (show) s.ours.style.setProperty("--gap", `${Math.max(size + (wide ? 84 : 72), y(s.offer) - at + size / 2 - 12)}px`);
      s.at = { x, y: at, size: k * 100 }; s.col = col;
      if (s.fresh) { s.fresh = false; s.el.getBoundingClientRect(); }
    });
    const showAim = this.mode === "board" && this.target && ids.some(id => this.spots.get(id).price);
    if (showAim && !this.aim.classList.contains("on")) { this.aim.style.transition = "opacity .4s"; requestAnimationFrame(() => requestAnimationFrame(() => this.aim.style.transition = "")); }   // it appears in its place
    this.aim.classList.toggle("on", !!showAim);
    if (showAim) {                       // its label goes in a column where nothing is in the way
      const line = y(this.target) + size / 2, clear = ids.map(id => this.spots.get(id)).findLast(s => line + 26 < s.at.y - 8 || line > s.at.y + size + (s.price ? wide ? 74 : 62 : 38) + (s.ours.classList.contains("on") ? 40 : 0));
      this.aim.firstChild.hidden = !clear; if (clear) this.aim.firstChild.style.left = `${clear.at.x}px`;
      this.aim.style.setProperty("--y", `${y(this.target) + size / 2}px`); this.aim.firstChild.textContent = `Your ${rupees(this.target)}`; }
  }

  /** Waits until nothing else is flying or shown between these two points, so that a price and a drop are never on top of each other.
      False when that would take so long that it is no longer news. */
  async room(x1, x2, time) {
    const now = performance.now(), [from, to] = [Math.min(x1, x2), Math.max(x1, x2)]; this.taken = this.taken.filter(t => t.end > now);
    let start = now; for (const t of [...this.taken].sort((a, b) => a.start - b.start)) if (t.from < to && t.to > from && t.start < start + time && t.end > start) start = t.end;
    if (start - now > 3000) return false;
    this.taken.push({ from, to, start, end: start + time });
    if (start > now) await new Promise(ok => setTimeout(ok, start - now));
    return this.mode === "board";
  }

  /** The big moment: how much just came off. */
  drop(id, by) { return this.flag(id, `−${rupees(by)}`, "fell"); }

  /** A word over a face, such as the language the call has just changed to. */
  note(id, text) { return this.flag(id, text, "hit"); }

  async flag(id, text, move) {
    const s = this.spots.get(id); if (!s?.at) return;
    const half = Math.min(50, s.col * .48); if (!await this.room(s.at.x - half, s.at.x + half, 1900) || this.spots.get(id) !== s) return;
    const tag = h("span", { class: "off" }, text); s.el.append(tag);
    tag.style.left = `${Math.max(0, tag.offsetWidth / 2 + 6 - s.at.x)}px`;      // never cut off by the edge
    s.el.classList.remove("fell", "hit"); void s.el.offsetWidth; s.el.classList.add(move);
    setTimeout(() => tag.remove(), 2200);
  }

  /** One place's price, carried across the board to be used on another. */
  async carry(from, to, text) {
    const s1 = this.spots.get(from), s2 = this.spots.get(to); if (!s1?.at || !s2?.at || this.mode !== "board") return;
    const half = Math.min(50, s1.col * .48), way = Math.sign(s2.at.x - s1.at.x); if (!await this.room(s1.at.x - way * half, s2.at.x + way * half, 1700)) return;
    const a = s1.at, b = s2.at;
    const chip = h("span", { class: "carry" }, text); this.list.append(chip);
    const up = Math.min(a.y, b.y) - 26, mid = (a.x + b.x) / 2, p = (x, y) => `translate(${x}px, ${y}px) translate(-50%, 0)`;
    const y1 = a.y + a.size * .3, y2 = b.y + b.size * .3;
    const moves = calm.matches ? [{ transform: p(b.x, b.y - 8), opacity: 1 }, { transform: p(b.x, b.y - 8), opacity: 1 }]
      : [{ transform: p(a.x, y1) + " scale(.6)", opacity: 0 }, { transform: p(a.x, y1 - 14) + " scale(1.1)", opacity: 1, offset: .14, easing: "cubic-bezier(.4,0,.3,1)" }, { transform: p(mid, Math.max(4, up)) + " scale(1.15)", offset: .52, easing: "cubic-bezier(.5,0,.6,1)" }, { transform: p(b.x, y2) + " scale(1)", opacity: 1, offset: .9 }, { transform: p(b.x, y2) + " scale(.4)", opacity: 0 }];
    chip.animate(moves, { duration: 1700, fill: "forwards" }).finished.finally(() => { chip.remove(); const s = this.spots.get(to); if (s) { s.el.classList.remove("hit"); void s.el.offsetWidth; s.el.classList.add("hit"); } });
  }
}
