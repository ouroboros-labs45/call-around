import { h, icon } from "./ui.js";
import { openMic, Speaker } from "./mic.js";

const main = document.getElementById("main"), base = location.pathname.replace(/\/$/, "");
const seat = (() => { try { return sessionStorage[base] ||= crypto.randomUUID(); } catch { return crypto.randomUUID?.() || String(Math.random()) + Math.random(); } })();
const LANGS = { "hi-IN": "Hindi", "te-IN": "Telugu", "en-IN": "English" };
let info, mic, speaker, socket, over = false, left = false, ending = false, tries = 0, timer, retry, awake;

const page = (...kids) => main.replaceChildren(...kids.flat().filter(Boolean));
const closed = (title, text) => page(h("h1", {}, title), h("p", { class: "mute" }, text));

async function open() {
  let response;
  try { response = await fetch(base + "/info"); } catch { return closed("Couldn’t open this call", "Check your internet connection, then reload the page."); }
  if (!response.ok) return closed("This call is over", "The link works once and for a short time. Ask for a new one.");
  info = await response.json();
  before();
}

function before(trouble) {
  const wrong = h("p", { class: "error", role: "alert", hidden: !trouble }, trouble || "");
  const join = h("button", { type: "button", class: "main" }, icon("mic"), "Take the call"), no = h("button", { type: "button" }, "Not now");
  join.onclick = async () => {
    join.disabled = no.disabled = true; wrong.hidden = true;
    try { mic = await openMic(pcm => socket?.readyState === 1 && socket.send(pcm)); }
    catch (error) { wrong.textContent = error.message; wrong.hidden = false; join.disabled = no.disabled = false; return; }
    if (left) return mic.stop();
    speaker = new Speaker(mic.ctx, () => socket?.readyState === 1 && socket.send("quiet"));
    during(); connect();
  };
  no.onclick = async () => { await fetch(base + "/decline", { method: "POST" }).catch(() => {}); closed("No problem", "They will see that you didn’t take the call."); };
  page(h("div", { class: "stack tight" }, h("p", { class: "mute" }, "You answer as"), h("h1", {}, info.place)),
    h("div", { class: "card stack" }, h("p", {}, info.again ? "They are calling back to ask for a better price on " : "Someone will ask you about ", h("b", { style: "font-weight:600" }, [info.want, info.area && "in " + info.area, info.when].filter(Boolean).join(", ")), "."),
      h("p", {}, "Have a price in mind, and the lowest you would take. Keep that one to yourself."), h("p", { class: "mute" }, `The call is in ${LANGS[info.lang]} and takes about two minutes.`)),
    h("div", { class: "note stack tight" }, h("b", {}, "The caller is an AI, and the call is recorded."), h("p", {}, "Your voice goes to Sarvam, a speech service, to be turned into text. The recording and the text stay with the person who sent you this link, on their computer, until they delete them.")),
    h("p", {}, h("b", {}, "Please use earphones."), " On a loudspeaker the caller hears its own voice and has to ask again."),
    wrong, h("div", { class: "two" }, join, no), h("p", { class: "small mute" }, "Your browser will ask to use the microphone."));
}

const state = h("p", { class: "mute", role: "status" }, "Connecting…"), words = h("div", { class: "stack", id: "words", "aria-live": "polite" }), clock = h("span", { id: "time", class: "mute" }, "0:00"), bar = h("i");
function during() {
  let muted = false;
  const mute = h("button", { type: "button", "aria-pressed": "false", onclick: () => { muted = !muted; mic.mute(muted); mute.textContent = muted ? "Unmute" : "Mute"; mute.setAttribute("aria-pressed", muted); } }, "Mute");
  page(h("div", { class: "row apart" }, h("h1", {}, info.place), clock), state, h("div", { class: "card stack" }, words, h("div", { class: "level", "aria-hidden": "true" }, bar)),
    h("div", { class: "two" }, mute, h("button", { type: "button", class: "danger", onclick: () => { fetch(base + "/hangup?seat=" + encodeURIComponent(seat), { method: "POST", keepalive: true }).catch(() => {}); end("You hung up", "Thank you for taking the call."); } }, "Hang up")));
  const began = Date.now();
  timer = setInterval(() => { bar.style.width = mic.level() * 100 + "%"; const s = Math.floor((Date.now() - began) / 1000); clock.textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; }, 120);
  navigator.wakeLock?.request("screen").then(x => awake = x).catch(() => {});
  mic.stream.getTracks()[0].onended = () => { state.textContent = "The microphone stopped. Hang up and ask for a new link."; };
}
document.addEventListener("visibilitychange", () => { if (!document.hidden && mic && !over) mic.ctx.resume(); });

function connect() {
  if (over || ending) return;
  const mine = socket = new WebSocket((location.origin + base + "/ws?told=ai-recorded&seat=" + encodeURIComponent(seat)).replace(/^http/, "ws"));
  mine.binaryType = "arraybuffer";
  mine.onopen = () => { tries = 0; state.textContent = mic.echo ? "Connected. This browser can’t remove echo, so please use earphones." : "Connected. Answer when the caller has finished speaking."; };
  mine.onmessage = event => {
    if (typeof event.data !== "string") return speaker.push(event.data);
    const m = JSON.parse(event.data);
    if (m.type === "say") { speaker.hush(); words.replaceChildren(h("p", { class: "small mute" }, "The AI is saying"), h("p", { lang: info.lang, style: "font-size:1.15rem" }, m.text)); }
    if (m.type === "hush") speaker.hush();
    if (m.type === "ended") { ending = true; setTimeout(() => end("Call over", "Thank you. You can close this page."), Math.max(0, (speaker.at - mic.ctx.currentTime) * 1000)); }
  };
  mine.onclose = event => {
    if (over || ending || socket !== mine) return;
    if (event.code === 4404) return end("Call over", "You can close this page.");
    if (++tries > 8) return end("The connection was lost", "Check your internet connection. If the call is still open, reload this page to join again.");
    state.textContent = "Connection lost. Trying again…"; speaker.hush();
    clearTimeout(retry); retry = setTimeout(connect, Math.min(4000, 400 * 2 ** tries));
  };
}

function end(title, text) {
  if (over) return;
  over = true; clearInterval(timer); clearTimeout(retry); speaker?.hush(); mic?.stop(); awake?.release().catch(() => {}); socket?.close();
  closed(title, text);
}
addEventListener("pageshow", e => { if (e.persisted) location.reload(); });
addEventListener("pagehide", () => { left = true; mic?.stop(); });
open();
