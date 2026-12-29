// Only where the app is open to everyone: the check of the browser, what is left today, and "delete everything". At home this file is never loaded.
import { words as message } from "./words.js";
import { h, api, sure, toast, Trouble } from "./ui.js";

const app = document.getElementById("app"), sheet = document.getElementById("sheet");
let now = { human: false }, proof = null, working = false;

// ---- the check ----

const work = question => new Promise((resolve, reject) => {
  const worker = new Worker(new URL("./proof.js", import.meta.url), { type: "module" }), end = (say, value) => { worker.terminate(); say(value); };
  worker.onmessage = e => end(resolve, e.data); worker.onerror = () => end(reject, new Trouble(message("not_checked")));
  worker.postMessage(question);
});
async function prove() {
  for (let again = false; ; again = true) {
    const { challenge, bits } = await api("human");
    if (!challenge) return;
    const answer = await work({ challenge, bits });
    try { await api("human", "POST", { challenge, answer }); return; }
    catch { if (again) throw new Trouble(message("not_checked")); }        // a phone that slept may have come back too late: once more with a new question
  }
}

/** One check at a time, however many ask for it. `lost`: the server does not know us any more. */
export function check(lost = false) {
  if (lost && !working) proof = null;
  if (!proof) { working = true; proof = prove().then(() => { now.human = true; }, error => { proof = null; throw error; }).finally(() => { working = false; draw(); }); draw(); }
  return proof;
}
const start = () => { if (!now.human && !now.closed) check().catch(() => {}); };              // if it fails, the request itself says so
export const ready = () => proof?.catch(() => {});

document.addEventListener("input", e => { if (e.target.id === "need") start(); });
document.addEventListener("click", e => {
  const speak = e.target.closest?.(".speak"), example = e.target.closest?.(".try button");
  if (!speak && !example || speak?.classList.contains("live")) return;
  if (now.closed) { stop(e); return finished(now.closed); }
  if (example) return start();
  if (now.human) return;
  stop(e); if (speak.getAttribute("aria-busy")) return;               // listening opens a connection that cannot ask for the check itself, so it comes first
  speak.setAttribute("aria-busy", "true");
  check().then(() => { speak.removeAttribute("aria-busy"); if (speak.isConnected) speak.click(); }, error => { speak.removeAttribute("aria-busy"); toast(error.message); });
}, true);
document.addEventListener("submit", e => { if (now.closed && e.target.matches(".ask")) { stop(e); finished(now.closed); } }, true);
const stop = e => { e.preventDefault(); e.stopImmediatePropagation(); };

// ---- a limit is reached: a calm end, not an error ----

const TITLES = { off: "Calls are off for now", busy: "The lines are busy", daily_links: "One call link a day" };
const MORE = { daily_links: "Take the person off the list to go on with practice owners only.", busy: "What you asked for is still here." };

/** While calls go on, the sentence beside the button is enough. */
export function closed(limit, path) { if (!/\/(speech\/|nudge$|aloud$)/.test(path)) finished(limit); }

function finished({ code, detail, example }) {
  if (document.querySelector("dialog.finish")) return;
  document.querySelectorAll("dialog[open]").forEach(d => d.close());
  const title = TITLES[code] || "That’s it for today", wait = code === "busy", box = h("dialog", { class: "finish", "aria-label": title });
  const back = h("button", { type: "button", class: wait ? "main big" : "", onclick: () => box.close() }, "Back");
  const watch = h("a", { class: "button" + (wait ? "" : " main big"), href: example }, "Watch the recorded example");
  box.append(h("div", { class: "top" }, h("h1", {}, title)), h("div", { class: "under" }, h("p", {}, detail), MORE[code] && h("p", { class: "mute" }, MORE[code]), wait ? [back, watch] : [watch, back]));
  box.addEventListener("close", () => box.remove());
  document.body.append(box); box.showModal();
}

// ---- what is left today, on the first page ----

export function update(status) { now = status; draw(); }

function draw() {
  const phase = app.dataset.phase, wait = phase === "wait" && sheet.querySelector("p.mute");
  if (wait && !now.human) {
    if (working && !wait.dataset.said) { wait.dataset.said = wait.textContent; wait.textContent = "Checking your browser first. This takes a few seconds."; }
  } else if (wait && wait.dataset.said) { wait.textContent = wait.dataset.said; delete wait.dataset.said; }
  if (phase !== "home" || !sheet.querySelector(".ask") || now.searches_left == null) return;
  const left = now.searches_left, key = JSON.stringify([left, now.closed, now.keep_hours]), old = sheet.querySelector(".visitor");
  if (old?.dataset.key === key) return;
  old?.remove(); sheet.querySelector(".shut-today")?.remove();
  if (now.closed && now.closed.code !== "off") {
    const { example, detail } = now.closed;
    const link = example && h("a", { href: example }, "Watch the recorded example");
    const text = link ? detail.replace(/, or watch the recorded example\.$/i, ".") : detail;
    sheet.prepend(h("p", { class: "calm shut-today" }, text, " ", link));
  }
  const note = h("div", { class: "visitor small mute" }, h("p", {}, !now.closed && `${left} search${left === 1 ? "" : "es"} left today. `, `Searches are deleted after ${now.keep_hours} hours.`),
    h("button", { type: "button", class: "add", onclick: forget }, "Delete everything now"));
  note.dataset.key = key; sheet.append(note);
}
new MutationObserver(draw).observe(sheet, { childList: true });

async function forget() {
  if (!await sure("Delete everything?", message("delete_everything"), "Delete")) return;
  try { await api("me", "DELETE"); } catch (error) { return toast(error.message); }
  try { localStorage.removeItem("lang"); } catch {}
  history.replaceState(null, "", location.pathname); location.reload();
}
