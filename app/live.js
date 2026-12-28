// Live talk: the microphone stays open, she answers out loud, and he can cut her off. We keep no audio.
import { openMic } from "./mic.js";

const RATE = 16000, $ = id => document.getElementById(id);
let mic, ws, player, timer, gone = false;

function micAlive(m) {
  return m && m.ctx.state !== "closed" && m.stream.getAudioTracks().some(t => t.readyState === "live");
}

// Her voice, with a volume knob: down at once when he starts to speak, off when he really does, back up if it was noise.
class Player {
  constructor(ctx, onEnded) {
    this.ctx = ctx; this.onEnded = onEnded; this.gain = ctx.createGain(); this.gain.connect(ctx.destination);
    this.at = 0; this.srcs = new Set(); this.id = 0; this.began = 0; this.flushed = false;
  }
  push(id, b64) {
    if (id !== this.id) { if (!this.flushed) this.stopAll(); else if (this.id) this.onEnded(this.id, this.heard(), true); this.id = id; this.began = 0; this.flushed = false; this.gain.gain.value = 1; }
    const bytes = Uint8Array.from(atob(b64), c => c.charCodeAt(0)), pcm = new Int16Array(bytes.buffer, 0, bytes.length >> 1);
    if (!pcm.length) return;
    const buf = this.ctx.createBuffer(1, pcm.length, RATE), out = buf.getChannelData(0);
    for (let i = 0; i < pcm.length; i++) out[i] = pcm[i] / 32768;
    const src = this.ctx.createBufferSource();
    src.buffer = buf; src.connect(this.gain);
    this.at = Math.max(this.at, this.ctx.currentTime + 0.03);
    if (!this.began) this.began = this.at;
    src.start(this.at); this.at += buf.duration;
    this.srcs.add(src);
    src.onended = () => { this.srcs.delete(src); if (!this.srcs.size && this.flushed) this.ended(true); };
  }
  flush(id) { if (id === this.id) { this.flushed = true; if (!this.srcs.size) this.ended(true); } }
  heard() { return this.began ? Math.max(0, Math.min(this.ctx.currentTime, this.at) - this.began) : 0; }
  ended(whole) { const s = this.heard(); if (this.id) this.onEnded(this.id, s, whole); this.id = 0; this.began = 0; }
  duck() { this.gain.gain.setTargetAtTime(0.18, this.ctx.currentTime, 0.02); }
  unduck() { this.gain.gain.setTargetAtTime(1, this.ctx.currentTime, 0.05); }
  stopAll() { this.srcs.forEach(s => { s.onended = null; try { s.stop(); } catch {} }); this.srcs.clear(); this.at = 0; }
  stop(id) { if (id && id !== this.id) return; const had = this.id; const s = this.heard(); this.stopAll(); if (had) this.onEnded(had, s, false); this.id = 0; this.began = 0; }
  get busy() { return this.srcs.size > 0; }
}

function say(cls, text, en, id) {
  let el = id && document.querySelector(`[data-id="${cls}${id}"]`);
  if (!el) { el = document.createElement("div"); el.className = `l ${cls}`; if (id) el.dataset.id = cls + id; $("lines").append(el); }
  el.innerHTML = "";
  el.append(text);
  if (en) { const s = document.createElement("small"); s.textContent = en; el.append(s); }
  $("lines").scrollTop = 1e9;
  return el;
}

let partial;
function him(text, final) {
  if (!partial) { partial = document.createElement("div"); partial.className = "l him partial"; $("lines").append(partial); }
  partial.textContent = text;
  if (final) { partial.classList.remove("partial"); partial = null; }
  $("lines").scrollTop = 1e9;
}

const NAMES = { rent: "Rent", room: "Room", food: "Food", electricity: "Electricity", water: "Water", gate: "Gate time", deposit: "Deposit", extras: "Other charges" };

// He hangs up: tell her, and wait a moment for what she found out before closing the line
function hangUp() {
  if (ws?.readyState !== 1) return finish("You ended the talk.");
  $("stop").disabled = true;
  ws.send(JSON.stringify({ type: "bye" }));
  setTimeout(() => { if (mic) finish("You ended the talk."); }, 2000);
}

function finish(why, score, found = []) {
  if (!mic && $("end").style.display === "flex") return;
  clearInterval(timer);
  try { ws?.close(); } catch {}
  player?.stopAll();
  mic?.stop(); mic = null;
  $("start").style.display = "none";
  $("talk").style.display = "none";
  const end = $("end");
  end.style.display = "flex";
  end.innerHTML = "";
  const b = document.createElement("b"); b.textContent = why || "The talk is over."; end.append(b);
  if (score) {
    const p = document.createElement("p");
    p.textContent = `She found out ${score.found} of ${score.of} things.`;
    end.append(p);
  }
  const rent = found.find(f => f.key === "rent");
  const price = document.createElement("p");
  price.innerHTML = "<b>Her price</b>";
  price.append(rent ? `What you told her: ${rent.said}` : "She didn't get your price.");
  if (found.length) {
    // What she had on him stays folded until he asks: his own words, shown only to him
    const more = document.createElement("details"); more.className = "had";
    const sum = document.createElement("summary"); sum.textContent = "See what she had on you";
    const ul = document.createElement("ul"); ul.className = "found";
    for (const f of found) { const li = document.createElement("li"); const k = document.createElement("b"); k.textContent = (NAMES[f.key] || f.key) + ": "; li.append(k, f.said); ul.append(li); }
    more.append(sum, price, ul);
    end.append(more);
  } else end.append(price);
  const left = score ? score.of - score.found : 0;
  if (left) { const p = document.createElement("p"); p.className = "role"; p.textContent = `You kept ${left} thing${left > 1 ? "s" : ""} from her.`; end.append(p); }
  const again = document.createElement("button"); again.className = "big"; again.textContent = "Play again"; again.onclick = () => location.reload();
  end.append(again);
}

// The browser check the public app asks for (a few seconds of work in a worker). At home the server asks for nothing.
async function human() {
  for (let again = 0; again < 2; again++) {
    const q = await fetch("api/human", { credentials: "same-origin" }).then(r => r.ok ? r.json() : { challenge: null });
    if (!q.challenge) return;
    const answer = await new Promise((ok, no) => {
      const w = new Worker(new URL("./proof.js", import.meta.url), { type: "module" });
      w.onmessage = e => { w.terminate(); ok(e.data); }; w.onerror = () => { w.terminate(); no(new Error("The browser check didn't work.")); };
      w.postMessage(q);
    });
    const r = await fetch("api/human", { method: "POST", credentials: "same-origin", headers: { "content-type": "application/json" },
                                         body: JSON.stringify({ challenge: q.challenge, answer }) });
    if (r.ok) return;
  }
  throw new Error("The browser check didn't work. Reload and try again.");
}

async function start() {
  $("go").disabled = true;
  $("why").textContent = "";
  let opening, resumed;
  if (micAlive(mic)) {
    resumed = mic.ctx.resume();
    resumed.catch(() => {});
  } else {
    mic?.stop(); mic = null;
    opening = openMic(chunk => { if (ws?.readyState === 1) ws.send(chunk); });
  }
  try {
    if (opening) {
      const opened = await opening;
      if (gone) { opened.stop(); return; }
      mic = opened;
    } else {
      await resumed;
    }
  } catch (e) {
    if (!opening) { mic?.stop(); mic = null; }
    $("why").textContent = e.message; $("go").disabled = false; return;
  }
  $("why").textContent = "One moment, checking your browser…";
  try { await human(); } catch (e) {
    if (gone) { mic?.stop(); mic = null; return; }
    $("why").textContent = e.message; $("go").disabled = false; return;
  }
  if (gone) { mic?.stop(); mic = null; return; }
  $("why").textContent = "";
  try {
    if (mic.ctx.state === "suspended") await mic.ctx.resume();
    player = new Player(mic.ctx, (id, s, whole) => {
      ws?.readyState === 1 && ws.send(JSON.stringify({ type: "played", id, s, ended: whole }));
      $("orb").style.opacity = 0.75; $("state").textContent = "Listening…";
    });
    $("start").style.display = "none"; $("talk").style.display = "flex";
    const u = new URL("live/ws", location.href); u.protocol = location.protocol === "https:" ? "wss:" : "ws:"; ws = new WebSocket(u);
  } catch (e) {
    mic?.stop(); mic = null;
    $("talk").style.display = "none"; $("start").style.display = "";
    $("why").textContent = e.message || "Could not start the talk."; $("go").disabled = false; return;
  }
  ws.onmessage = e => {
    const m = JSON.parse(e.data);
    if (m.type === "ready") $("state").textContent = "She's calling…";
    else if (m.type === "her") { if (m.kind !== "fill") say("her", m.text, m.en, m.id); $("state").textContent = "She's talking. Speak to cut in."; $("orb").style.opacity = 1; }
    else if (m.type === "audio") player.push(m.id, m.pcm);
    else if (m.type === "flush") player.flush(m.id);
    else if (m.type === "duck") player.duck();
    else if (m.type === "unduck") player.unduck();
    else if (m.type === "stop") { player.stop(m.id); document.querySelector(`[data-id="her${m.id}"]`)?.classList.add("cut"); }
    else if (m.type === "him") him(m.text, m.final);
    else if (m.type === "end") finish(m.why, m.score, m.found);
  };
  ws.onerror = () => { if (mic) finish("The line dropped."); };
  ws.onclose = () => { if (mic) finish("The line dropped."); };
  timer = setInterval(() => { if (mic) $("orb").style.transform = `scale(${1 + 0.25 * mic.level()})`; }, 60);
}

$("go").onclick = start;
$("orb").onclick = () => { if (player?.busy) ws?.send(JSON.stringify({ type: "tap" })); };
$("stop").onclick = hangUp;
document.addEventListener("visibilitychange", () => { if (!document.hidden && mic && mic.ctx.state === "suspended") mic.ctx.resume().catch(() => {}); });
addEventListener("pagehide", () => { gone = true; try { ws?.close(); } catch {} mic?.stop(); mic = null; });
