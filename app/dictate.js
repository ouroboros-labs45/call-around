// Speak the request instead of typing it.
import { words as message } from "./words.js";
import { h, icon, unchecked } from "./ui.js";
import { openMic } from "./mic.js";

export function dictation({ box, languages, onText, onTrouble }) {
  const codes = Object.entries(languages).sort(([a], [b]) => (a === "en-IN") - (b === "en-IN"));
  const pick = h("select", { class: "lang", "aria-label": "Language you will speak" }, codes.map(([k, v]) => h("option", { value: k }, unchecked(k) ? `${v} (new)` : v)));
  try { if (languages[localStorage.lang]) pick.value = localStorage.lang; } catch {}
  pick.onchange = () => { try { localStorage.lang = pick.value; } catch {} };
  const button = h("button", { type: "button", class: "speak" });
  let end = null;
  const idle = () => { button.classList.remove("live"); button.setAttribute("aria-label", "Speak"); button.replaceChildren(icon("mic")); };
  idle();
  button.onclick = async () => {
    if (end) return end();
    onTrouble(""); button.disabled = true;
    let mic, ear, over = false, frame, shown = box.value;
    const before = box.value.trim();
    end = () => { if (over) return; over = true; cancelAnimationFrame(frame); mic?.stop(); end = null; if (ear?.readyState === 1) { ear.send("end"); setTimeout(() => ear.close(), 7000); } else ear?.close(); idle(); box.focus(); };        // the last words are still on their way, and the server closes when they are here
    const fail = text => { end?.(); onTrouble(text); };
    try {
      ear = new WebSocket(new URL("ws/dictate/" + pick.value, location.href.split("#")[0]).href.replace(/^http/, "ws"));
      ear.onmessage = e => { if (box.value !== shown) return; box.value = shown = [before, JSON.parse(e.data).text].filter(Boolean).join(" "); onText(); };      // once it has been edited by hand, it is left alone
      ear.onclose = e => { if (!over) fail(e.code === 4402 ? message("limit_speaking") : message("listening_stopped")); };
      const opened = await openMic(pcm => ear.readyState === 1 && ear.send(pcm));
      if (over) return opened.stop();                // they left while the permission question was open
      mic = opened; button.classList.add("live"); button.setAttribute("aria-label", "Stop listening"); button.replaceChildren(icon("stop"));
      const level = () => { button.style.setProperty("--level", mic.level()); frame = requestAnimationFrame(level); }; level();
    } catch (error) { fail(error.message); }
    finally { button.disabled = false; }
  };
  return { pick, button, stop: () => end?.() };
}
