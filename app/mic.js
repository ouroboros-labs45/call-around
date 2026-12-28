// Microphone in, speech out. Everything on the wire is 16 kHz, 16-bit, mono, whatever the phone itself uses.
const RATE = 16000;
const WORKLET = `registerProcessor("grab", class extends AudioWorkletProcessor {
  constructor() { super(); this.out = new Int16Array(1600); this.n = 0; this.sum = 0; this.count = 0; this.left = sampleRate / ${RATE}; this.step = this.left; }
  process(inputs) {
    const ch = inputs[0][0];
    if (ch) for (const s of ch) {
      this.sum += s; this.count++; this.left--;
      if (this.left <= 0) {
        this.out[this.n++] = Math.max(-1, Math.min(1, this.sum / this.count)) * 32767;
        this.sum = this.count = 0; this.left += this.step;
        if (this.n === 1600) { this.port.postMessage(this.out.slice().buffer); this.n = 0; }
      }
    }
    return true;
  }
});`;

export async function openMic(onChunk) {
  if (!navigator.mediaDevices?.getUserMedia) throw new Error("This page can’t use the microphone. It has to be opened on localhost or an https address.");
  const ctx = new (window.AudioContext || window.webkitAudioContext)();      // made during the tap, or phones keep it silent
  const resumed = ctx.resume();
  resumed.catch(() => {});
  const asking = navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } });
  let stream;
  try {
    stream = await asking;
  } catch (error) {
    if (ctx.state !== "closed") ctx.close();
    throw new Error({ NotAllowedError: "The microphone is blocked. Allow it for this page in your browser settings, then try again.", NotFoundError: "No microphone was found on this device.",
      NotReadableError: "Another app is using the microphone. Close it and try again." }[error.name] || "The microphone could not be opened.");
  }
  const url = URL.createObjectURL(new Blob([WORKLET], { type: "text/javascript" }));
  let node, source, meter, quiet;
  try {
    await resumed;
    if (ctx.state === "suspended") await ctx.resume();
    await ctx.audioWorklet.addModule(url);
    node = new AudioWorkletNode(ctx, "grab"); source = ctx.createMediaStreamSource(stream); meter = ctx.createAnalyser(); quiet = ctx.createGain();
  } catch (error) {
    stream.getTracks().forEach(t => t.stop());
    if (ctx.state !== "closed") ctx.close();
    throw error;
  } finally {
    URL.revokeObjectURL(url);
  }
  let muted = false;
  node.port.onmessage = e => onChunk(muted ? new ArrayBuffer(e.data.byteLength) : e.data);
  quiet.gain.value = 0;
  source.connect(node); node.connect(quiet); quiet.connect(ctx.destination); source.connect(meter);        // Safari only runs what is connected to an output
  const samples = new Float32Array(meter.fftSize);
  return {
    ctx, stream, echo: stream.getAudioTracks()[0].getSettings?.().echoCancellation === false,
    level() { meter.getFloatTimeDomainData(samples); return muted ? 0 : Math.min(1, 5 * Math.sqrt(samples.reduce((sum, x) => sum + x * x, 0) / samples.length)); },
    mute(on) { muted = on; },
    stop() { stream.getTracks().forEach(t => t.stop()); if (ctx.state !== "closed") ctx.close(); },
  };
}

export class Speaker {
  constructor(ctx, onQuiet) { this.ctx = ctx; this.onQuiet = onQuiet; this.at = 0; this.playing = new Set(); }
  push(buffer) {
    const pcm = new Int16Array(buffer);
    if (!pcm.length) return;
    const sound = this.ctx.createBuffer(1, pcm.length, RATE), out = sound.getChannelData(0);
    for (let i = 0; i < pcm.length; i++) out[i] = pcm[i] / 32768;
    const src = this.ctx.createBufferSource();
    src.buffer = sound; src.connect(this.ctx.destination);
    this.at = Math.max(this.at, this.ctx.currentTime + 0.05);
    src.start(this.at); this.at += sound.duration;
    this.playing.add(src); src.onended = () => { this.playing.delete(src); if (!this.playing.size) this.onQuiet?.(); };
  }
  hush() { const loud = this.playing.size; this.playing.forEach(s => { s.onended = null; s.stop(); }); this.playing.clear(); this.at = 0; if (loud) this.onQuiet?.(); }
}
