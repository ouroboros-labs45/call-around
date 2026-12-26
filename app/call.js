import { h, icon } from "./ui.js";
import { openMic, Speaker } from "./mic.js";
import { CALLER } from "./faces.js";

const say = document.getElementById("say"), sheet = document.getElementById("sheet"), clock = document.getElementById("time"), base = location.pathname.replace(/\/$/, "");
const seat = (() => { try { return sessionStorage[base] ||= crypto.randomUUID(); } catch { return crypto.randomUUID?.() || String(Math.random()) + Math.random(); } })();
const LANGS = { "hi-IN": "Hindi", "te-IN": "Telugu", "en-IN": "English" };
let info, mic, speaker, socket, over = false, left = false, ending = false, tries = 0, timer, retry, awake;

document.querySelector(".brand .o").innerHTML = CALLER;
const asker = h("span", { class: "asker" }); asker.innerHTML = CALLER;
const page = (words, ...body) => { say.replaceChildren(...words.filter(Boolean)); sheet.replaceChildren(...body.filter(Boolean)); sheet.hidden = !body.length; };
const closed = (title, text) => { clock.textContent = ""; asker.classList.remove("talking"); page([asker, h("h1", {}, title), h("p", {}, text)]); };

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
  const what = [info.want, info.area && "in " + info.area, info.when].filter(Boolean).join(", ");
  page([asker, h("h1", {}, info.again ? "A second call for " : "A call for ", info.place), h("p", {}, info.again ? "They want a better price on " : "Someone needs ", h("b", {}, what), ".")],
    h("div", { class: "notice" }, h("b", {}, "The caller is an AI, and the call is recorded."), h("p", {}, "Your voice goes to Sarvam, a speech service, to be turned into text. The recording and the text stay with the person who sent you this link, on their computer, until they delete them.")),
    h("p", {}, `You answer as ${info.place}, in ${LANGS[info.lang] || info.lang}, for about two minutes. Have a price in mind, and keep the lowest you would take to yourself.`),
    h("p", {}, h("b", {}, "Please use earphones."), " On a loudspeaker the caller hears its own voice and has to ask again."),
    wrong, h("div", { class: "pair" }, no, join), h("p", { class: "small mute" }, "Your browser will ask to use the microphone."));
}

const state = h("p", { class: "mute", role: "status" }, "Connecting…"), words = h("div", { id: "words", "aria-live": "polite" }, h("p", {}, "")), bar = h("i");
function during() {
  let muted = false;
  const mute = h("button", { type: "button", "aria-pressed": "false", onclick: () => { muted = !muted; mic.mute(muted); mute.textContent = muted ? "Unmute" : "Mute"; mute.setAttribute("aria-pressed", muted); } }, "Mute");
  page([asker, words], state, h("div", { class: "meter", "aria-hidden": "true" }, bar),
    h("div", { class: "pair" }, mute, h("button", { type: "button", class: "main", onclick: () => { fetch(base + "/hangup?seat=" + encodeURIComponent(seat), { method: "POST", keepalive: true }).catch(() => {}); end("You hung up", "Thank you for taking the call."); } }, "Hang up")));
  const began = Date.now();
  timer = setInterval(() => { bar.style.width = mic.level() * 100 + "%"; asker.classList.toggle("talking", speaker.playing.size > 0); const s = Math.floor((Date.now() - began) / 1000); clock.textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; }, 120);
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
    if (m.type === "say") { speaker.hush(); words.replaceChildren(h("p", { lang: info.lang }, m.text)); }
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
