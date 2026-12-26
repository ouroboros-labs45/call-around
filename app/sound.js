// Listening in on one call. A practice call is written, so its lines are spoken only while someone listens: nothing is made, or paid for, before that.
import { words as message } from "./words.js";
import { api, toast, Trouble } from "./ui.js";

export class Listener {
  /** `onLine(line | null)`: the line being heard now. `onChange()`: on, off, or how far behind it is. */
  constructor(onLine, onChange) { this.onLine = onLine; this.onChange = onChange; this.sound = new Audio(); this.id = null; this.queue = []; this.now = null; }

  get on() { return this.id !== null; }

  /** Has to be called from a tap, or the browser keeps it silent. */
  start(search, round, call) {
    this.stop();
    this.where = `searches/${search}/speech/${round}/${call.id}/`; this.id = call.id; this.queue = []; this.seen = new Set(); this.run = Symbol();
    call.lines.slice(0, -1).forEach(l => this.seen.add(l.n));             // from what is being said now
    this.feed(call); this.onChange();
  }

  feed(call) {
    if (call.id !== this.id) return;
    for (const l of call.lines) if (!this.seen.has(l.n) && (l.clip || call.kind !== "person")) { this.seen.add(l.n); this.queue.push(l); }
    if (!this.now) this.next();
    this.onChange();
  }

  /** Leave out what was missed. */
  skip() { this.queue = this.queue.slice(-1); this.sound.pause(); this.done(); }

  async next() {
    const line = this.now = this.queue.shift() || null, run = this.run;
    this.onLine(line); this.onChange();
    if (!line) return;
    try {
      const { clip } = line.clip ? line : await api(this.where + line.n, "POST");
      if (run !== this.run || this.now !== line) return;
      this.sound.src = clip; this.sound.onended = () => this.done(); this.sound.onerror = () => { if (run === this.run && this.now === line) { toast(message("no_sound")); this.done(); } };
      await this.sound.play();
    } catch (error) {
      if (run !== this.run || this.now !== line || error.name === "AbortError") return;
      toast(error instanceof Trouble ? error.message : error.name === "NotAllowedError" ? message("sound_blocked") : message("no_sound")); this.stop();
    }
  }
  done() { this.now = null; if (this.on) this.next(); }

  stop() { if (!this.on) return; this.run = null; this.sound.pause(); this.id = null; this.queue = []; this.now = null; this.onLine(null); this.onChange(); }
}

/** One recording or one spoken line, from a button. Starting another stops this one. */
let stop = null;
export async function play(get, onEnd) {
  hush();
  const sound = new Audio(); let over = false;
  const end = () => { if (over) return; over = true; sound.pause(); if (stop === end) stop = null; onEnd(); };
  const fail = error => { if (over) return; toast(error instanceof Trouble ? error.message : error?.name === "NotAllowedError" ? message("sound_blocked") : message("no_sound")); end(); };
  stop = end;
  try { sound.src = await get(); if (over) return; sound.onended = end; sound.onerror = () => fail(); await sound.play(); }
  catch (error) { if (error?.name !== "AbortError") fail(error); else end(); }
}
export const hush = () => stop?.();
