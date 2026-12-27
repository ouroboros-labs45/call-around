// The conversation of the call being watched, as it is spoken: the newest line is large, the ones before it step back.
import { words as message } from "./words.js";
import { h, icon, toast, panel, caption, code, spoken, fresh as isNew } from "./ui.js";
import { play } from "./sound.js";

export const tag = (kind, text) => h("span", { class: "tag " + kind }, text || (kind === "person" ? "Real person" : "Practice"));

const ENDED = { "price agreed": "Agreed on a price", "price not fixed": "Gave a price, promised nothing", "not available": "Can’t do it", "answered": "Answered", "did not want to talk to an AI": "Won’t talk to an AI", "asked us to stop": "Asked not to be called",
  "would not give a price": "Gave no price", "would not say what it covers": "Wouldn’t say what the price covers", "would not say": "Wouldn’t say", "could not hear them": "Couldn’t hear them", "you stopped this call": "You stopped this call", "the call broke": "The call broke off", "in progress": "Ran out of time", "they hung up": "Hung up", "too high, so we left it": "Too high, left it" };
const STATE = { waiting: "Waiting", ringing: "Connecting", live: "On the call" };
export const wire = {
  ended: text => ENDED[text] || text && text[0].toUpperCase() + text.slice(1) || "Ended",
  state: c => c.state === "ended" ? wire.ended(c.outcome) : STATE[c.state],
};

/** One line. `fresh`: its words arrive one after the other, as if spoken. */
function said(l, name, fresh, short = x => x) {
  return h("li", { class: "line-" + l.who + (fresh ? " fresh" : "") + (l.n === "partial" ? " partial" : "") }, l.turned && h("p", { class: "turned" }, h("span", {}, `Switched to ${l.turned}`)),
    h("p", { class: "by" }, l.who === "us" ? "Your caller" : name, l.rival && h("span", { class: "used" }, `Uses ${l.rival.amount_text} from ${short(l.rival.name)}`), l.asked && h("span", { class: "used" }, "You asked for this")),
    caption(l));
}

let parts, last = "", stick = true;
export const talk = {
  shell() {
    last = ""; stick = true;
    parts = { head: h("div", { class: "head" }), list: h("ol", { class: "lines", tabindex: 0, "aria-label": "What is being said" }), foot: h("div", { class: "foot" }), link: h("div", {}) };
    let by = 0; for (const e of ["wheel", "touchmove", "keydown", "pointerdown"]) parts.list.addEventListener(e, () => by = performance.now(), { passive: true });
    parts.list.onscroll = () => { if (performance.now() - by < 1500) stick = parts.list.scrollHeight - parts.list.scrollTop - parts.list.clientHeight < 50; };
    return [parts.head, parts.link, parts.list, parts.foot];
  },
  open(on) { talk.on = on; talk.everyone = true; talk.why = ""; talk.foot = ""; },
  turn() { stick = true; },

  draw(c, { heard, listening, behind, pinned, name, short, minutes }) {
    const scroll = () => {                      // the end of the talk, but never past the start of a long line
      const now = parts.list.lastElementChild; parts.list.scrollTop = parts.list.scrollHeight;
      if (now && now.offsetHeight > parts.list.clientHeight) parts.list.scrollTop = now.offsetTop - parts.list.offsetTop;
    };
    if (!parts) return;
    const live = c.state === "live";
    parts.head.classList.toggle("long", name.length > 18);
    parts.head.replaceChildren(h("div", { class: "grow" }, h("h2", {}, name), h("p", { class: "mute small" }, tag(c.kind), ` ${c.language.replace("Indian ", "")} `, isNew(c.lang), !(live && isNew(c.lang)) && ` · ${wire.state(c)}`)),
      ...[live && (c.kind === "practice" || listening || c.lines.some(l => l.clip)) && h("button", { type: "button", class: "listen", "aria-pressed": String(!!listening), onclick: talk.on.onListen }, icon(listening ? "mute" : "sound"), listening ? "Mute" : "Listen"),
        c.kind === "person" && c.state !== "ended" && h("button", { type: "button", class: "quiet", onclick: () => talk.on.onStop(c.id) }, c.state === "waiting" ? "Cancel" : "Stop")].filter(Boolean));

    const upto = heard ? c.lines.filter(l => l.n <= heard.n) : c.lines, rows = spoken(upto, c.lang).map(l => ({ ...l, asked: l.who === "us" && (c.nudges || []).some(n => l.move === `ask:${n.label}`) }));
    if (c.partial && !heard) rows.push({ who: "them", text: c.partial, n: "partial", code: code(c.lang) });
    const key = `${c.id}/${rows.at(-1)?.n}`, fresh = key !== last && last.startsWith(c.id + "/") && rows.at(-1)?.n !== "partial" && !last.endsWith("/partial");
    const same = key === last && parts.shown === JSON.stringify(rows);
    parts.shown = JSON.stringify(rows);
    if (!same) {
      parts.list.replaceChildren(...(rows.length ? rows.map((l, i) => said(l, name, fresh && i === rows.length - 1, short)) : [h("li", { class: "quietly" }, c.state === "ended" ? "Nothing was said." : c.link || c.state === "waiting" ? "" : "Ringing…")]));
    }
    last = key;

    const link = c.link && c.state === "waiting" ? c.link : "";
    if (parts.link.dataset.link !== link) { parts.link.dataset.link = link; parts.link.replaceChildren(...(link ? [invite(c)] : [])); }

    // the box is only built again when it has to be, so that typing is never lost
    const foot = `${live}|${pinned}|${talk.everyone}|${talk.why}|${listening ? behind : ""}`;
    const notes = (c.nudges || []).slice(-2).map(n => h("li", { class: n.state }, h("span", {}, n.label || n.text), h("small", {}, { waiting: "Waiting for the next turn", asked: "Asked", said: "Said", answered: n.answer ? n.answer[0].toUpperCase() + n.answer.slice(1) : "Answered", left_out: n.why || "Not said" }[n.state])));
    if (talk.foot !== foot) {
      talk.foot = foot;
      const typed = parts.foot.querySelector("input")?.value || "", had = parts.foot.contains(document.activeElement) && document.activeElement.tagName === "INPUT";
      const box = h("input", { type: "text", maxLength: 160, value: typed, placeholder: matchMedia("(min-width:900px)").matches ? "Tell your caller, “ask about parking”" : "Also ask…", "aria-label": "Tell your caller something", enterKeyHint: "send" }), send = h("button", { class: "round main", "aria-label": "Send" }, icon("up"));
      const all = h("button", { type: "button", class: "chip", "aria-label": talk.everyone ? "Goes to every call. Change to this call only" : `Goes to ${name} only. Change to every call`, onclick: () => { talk.everyone = !talk.everyone; talk.on.onAim(talk.everyone); } }, talk.everyone ? "To all" : "Only here");
      box.oninput = () => { if (talk.why) { talk.why = ""; parts.foot.querySelector(".error")?.remove(); } };
      parts.foot.replaceChildren(...[
        (pinned || listening && behind > 1) && h("div", { class: "row" }, pinned && h("button", { type: "button", class: "chip", onclick: () => talk.on.onFollow() }, "Follow all calls"), listening && behind > 1 && h("button", { type: "button", class: "chip", onclick: () => talk.on.onSkip?.() }, `${behind} lines behind, skip`)),
        h("ul", { class: "notes", "aria-live": "polite" }), talk.why && h("p", { class: "error", role: "alert" }, talk.why),
        live && talk.on.onNudge && h("form", { class: "tell", onsubmit: async e => { e.preventDefault(); const v = box.value.trim(); if (v.length < 2) return box.focus();
          send.disabled = true; send.setAttribute("aria-busy", "true"); let why = "";
          try { await talk.on.onNudge(v, talk.everyone); } catch (x) { why = x.message; }
          const now = parts?.foot.querySelector(".tell input"); if (now && !why && now.value.trim() === v) now.value = "";
          talk.why = why; talk.foot = ""; talk.on.onAim(talk.everyone); parts?.foot.querySelector(".tell input")?.focus(); } }, box, all, send),
      ].filter(Boolean));
      if (had) parts.foot.querySelector("input")?.focus();
    }
    parts.foot.querySelector(".notes").replaceChildren(...notes);
    if (stick) scroll();
  },
};

export function whatsapp({ phone, link, notice }) {
  const number = phone?.replace(/^\+/, "") || "";
  return `https://wa.me/${number}?text=${encodeURIComponent(notice + "\n" + link)}`;
}

function invite(c) {
  const copied = h("button", { type: "button", class: "quiet", onclick: async () => {
    try {
      await navigator.clipboard.writeText(c.link);
      talk.sent = c.link;
      copied.textContent = "Copied";
      setTimeout(() => copied.textContent = "Copy link", 2000);
    } catch { box.select(); toast(message("no_copy")); }
  } }, "Copy link");
  const box = h("input", { type: "text", readOnly: true, value: c.link, "aria-label": "Call link", onfocus: e => e.target.select() });
  return h("div", { class: "invite" }, box,
    h("div", { class: "row" }, h("a", { class: "button main", href: whatsapp(c), target: "_blank", rel: "noopener noreferrer" }, "Send on WhatsApp"), copied));
}

export function invitations(calls, stop) {
  const people = calls.filter(c => c.kind === "person");
  if (!people.length) return;
  return h("section", { class: "stack invitations" }, h("h2", {}, "Call links"),
    people.some(c => c.state === "waiting") && h("p", { class: "small mute" }, "You send each link. It works once for 24 hours. Restarting the app ends waiting links."),
    people.map(c => {
      const waiting = c.state === "waiting";
      const status = waiting ? "Waiting" : c.state !== "ended" ? "Talking" : /expired/i.test(c.outcome) ? "Expired" : "Done";
      return h("div", { class: "stack" },
        h("div", { class: "row apart" }, h("b", { class: "grow" }, c.name),
          h("span", { class: "tag" }, status),
          waiting && h("button", { type: "button", class: "quiet", onclick: () => stop(c.id) }, "Cancel")),
        waiting ? invite(c) : h("p", { class: "small mute" }, wire.state(c)));
    }));
}

/** A finished call, to read or to hear. */
export function readCall(search, number, call, name) {
  panel(name, () => h("div", { class: "stack" }, h("p", { class: "mute" }, tag(call.kind), ` ${call.language.replace("Indian ", "")} `, isNew(call.lang), ` · ${wire.state(call)}`),
    h("ol", { class: "lines all" }, spoken(call.lines, call.lang).map(l => { const row = said(l, name); if (l.clip) row.append(hear(async () => l.clip)); return row; })), !call.lines.length && h("p", { class: "mute" }, "Nothing was said.")));
}

export function hear(get, label = "Play") {
  const b = h("button", { type: "button", class: "hear" }), idle = () => { b.replaceChildren(icon("play"), label); b.onclick = start; };
  const start = () => { b.replaceChildren(icon("stop"), "Stop"); let on = true; const done = () => { on = false; idle(); }; play(get, done); b.onclick = () => import("./sound.js").then(m => m.hush()); };
  idle(); return b;
}
