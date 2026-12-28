// Small helpers. Text always goes in as text, never as HTML.
import { words as message } from "./words.js";

export function h(tag, props, ...kids) {
  const el = tag === "svg" ? null : document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else if (k in el && !["list", "form", "type"].includes(k)) el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...kids.flat(9).filter(x => x != null && x !== false));
  return el;
}

const PATHS = {
  mic: "M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM5 11v1a7 7 0 0 0 14 0v-1M12 19v3",
  stop: "M7 7h10v10H7z", x: "M6 6l12 12M18 6L6 18", next: "M9 5l7 7-7 7", back: "M15 5l-7 7 7 7", play: "M8 5l11 7-11 7z", plus: "M12 5v14M5 12h14",
  copy: "M9 9h11v11H9zM5 15H4V4h11v1", share: "M12 15V3M8 7l4-4 4 4M5 12v8h14v-8", bin: "M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13", lock: "M6 11h12v9H6zM8 11V8a4 4 0 0 1 8 0v3", phone: "M6 3h4l2 5-3 2a12 12 0 0 0 5 5l2-3 5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 4 5a2 2 0 0 1 2-2z", sound: "M4 10v4h4l5 4V6l-5 4zM16 9a4 4 0 0 1 0 6M18.500 6.500a8 8 0 0 1 0 11", mute: "M4 10v4h4l5 4V6l-5 4zM17 10l5 5M22 10l-5 5", up: "M12 20V5M6 11l6-6 6 6", tick: "M5 13l4 4L19 7", ask: "M9 9a3 3 0 1 1 4 3c-1 .5-1 1-1 2M12 18v.01", clock: "M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM12 8v4l3 2",
  search: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM20 20l-4-4",
};
export function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"), path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  svg.setAttribute("class", "i"); svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("aria-hidden", "true"); path.setAttribute("d", PATHS[name]); svg.append(path);
  return svg;
}

export class Trouble extends Error {
  constructor(message, status) { super(message); this.status = status; }
}

let guard = null;                        // public.js: loaded only where the app is open to everyone

export async function api(path, method = "GET", body, retried = false) {
  if (guard && method !== "GET" && path !== "human") await guard.ready();
  let response;
  try {
    const file = body instanceof Blob;              // a photo or PDF goes as it is
    response = await fetch("api/" + path, { method, headers: body ? { "Content-Type": file ? body.type || "application/octet-stream" : "application/json" } : {}, body: file ? body : body && JSON.stringify(body) });
  } catch {
    throw new Trouble(message("no_answer"));
  }
  const data = await response.json().catch(() => ({}));
  if (response.status === 429 && data.code) {              // only a server open to everyone sends a code
    guard ||= await import("./public.js");
    if (data.code !== "human") guard.closed(data, path);
    else if (retried) throw new Trouble(message("not_checked"));
    else { await guard.check(true); return api(path, method, body, true); }
  }
  if (!response.ok) throw new Trouble(typeof data.detail === "string" ? data.detail : message("form_wrong"), response.status);
  if (path === "status" && data.public) (guard ||= await import("./public.js")).update(data.public);
  return data;
}

export const calm = matchMedia("(prefers-reduced-motion:reduce)");

let timer;
export function toast(text) {
  const el = document.getElementById("toast");
  el.textContent = text;
  if (!el.hasAttribute("popover") && el.showPopover) el.setAttribute("popover", "manual");
  if (el.showPopover) { try { el.hidePopover(); el.showPopover(); } catch {} }
  el.classList.add("show");
  clearTimeout(timer); timer = setTimeout(() => { el.classList.remove("show"); try { el.hidePopover?.(); } catch {} }, 2600);
}

export async function copy(text, done = "Copied") {
  try { await navigator.clipboard.writeText(text); toast(done); }
  catch { toast(message("no_copy")); }
}

// A panel over the page: from the bottom on a phone, in the middle on a wide screen. Escape and a tap outside close it.
export function panel(title, body, { onclose } = {}) {
  const box = h("dialog", { class: "panel", "aria-label": title }), close = () => box.close();
  box.append(h("div", { class: "inside" }, h("header", {}, h("h2", {}, title), h("button", { type: "button", class: "round quiet", "aria-label": "Close", onclick: close }, icon("x"))), body(close)));
  box.addEventListener("close", () => { removeEventListener("hashchange", close); box.remove(); onclose?.(); });
  box.addEventListener("pointerdown", e => { if (e.target === box) close(); });
  addEventListener("hashchange", close);
  document.body.append(box); box.showModal();
  return { close, box };
}

export function sure(title, detail, yes) {
  return new Promise(resolve => {
    let answer = false;
    panel(title, close => h("div", { class: "stack" }, h("p", { class: "mute" }, detail), h("div", { class: "row end" },
      h("button", { type: "button", onclick: close }, "Cancel"), h("button", { type: "button", class: "main", onclick: () => { answer = true; close(); } }, yes))), { onclose: () => resolve(answer) });
  });
}

// Runs `work` with the button showing that it is busy, and any problem written into `where`.
export async function busy(button, where, work) {
  const before = button.lastChild?.textContent;
  button.disabled = true; button.setAttribute("aria-busy", "true"); where.hidden = true;
  try { return await work(); }
  catch (error) {
    if (!(error instanceof Trouble)) console.error(error);
    where.textContent = error instanceof Trouble ? error.message : message("went_wrong");
    where.hidden = false; where.scrollIntoView({ block: "center", behavior: "smooth" });
  } finally { button.disabled = false; button.removeAttribute("aria-busy"); }
}

export const rupees = n => "₹" + Number(n).toLocaleString("en-IN");
export function ago(seconds) {
  const d = new Date(seconds * 1000), today = new Date().toDateString() === d.toDateString();
  return today ? d.toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" }) : d.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

/** What the server knows about languages: their names, and the ones nobody who grew up with them has checked yet. */
export const languages = { names: {}, unchecked: [] };
export const know = status => { languages.names = status.languages; languages.unchecked = status.new || []; };
export const code = lang => lang === "od-IN" ? "or" : lang.slice(0, 2);
export const unchecked = lang => languages.unchecked.includes(lang);
export const fresh = lang => unchecked(lang) && h("span", { class: "tag new", title: "Nobody who grew up speaking it has checked it yet" }, "New");
/** Each line with the language it is in, for a screen reader, and `turned`: the caller goes on in a new one here. */
export function caption({ text, en, code, n }) {
  const native = /[\u0900-\u0DFF]/.test(text);
  const translated = en?.trim() && en.trim() !== text.trim();
  if (!native && !translated) return h("p", { class: "words", lang: code }, text);
  // Until the English is there, what they said stands alone
  return h("div", { class: "caption-line" },
    h("p", { class: "words", lang: translated ? "en" : code }, translated ? en : text),
    translated && h("p", { class: "original", lang: code }, text),
    native && n !== "partial" && h("span", { class: "letters-box", lang: "en" }));
}

export function spoken(lines, known) {
  let now = "";
  return lines.map(l => { const own = l.lang || known, turned = l.who === "us" && now && own !== now ? languages.names[own] : ""; if (l.who === "us") now = own; return { ...l, code: code(own), turned }; });
}
