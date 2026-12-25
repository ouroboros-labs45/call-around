// Microphone in, speech out: 16 kHz, 16-bit, mono.
const RATE = 16000;
const WORKLET = `registerProcessor("grab", class extends AudioWorkletProcessor {
  constructor() { super(); this.buf = new Int16Array(1600); this.n = 0; }
  process(inputs) {
    const ch = inputs[0][0];
    if (ch) for (const s of ch) {
      this.buf[this.n++] = Math.max(-1, Math.min(1, s)) * 32767;
      if (this.n === 1600) { this.port.postMessage(this.buf.slice().buffer); this.n = 0; }
    }
    return true;
  }
});`;

export async function openMic(onChunk) {
  if (!navigator.mediaDevices) throw new Error("The microphone only works on localhost or an https address.");
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 } });
  const ctx = new AudioContext({ sampleRate: RATE });
  await ctx.audioWorklet.addModule(URL.createObjectURL(new Blob([WORKLET], { type: "text/javascript" })));
  const node = new AudioWorkletNode(ctx, "grab");
  node.port.onmessage = (e) => onChunk(e.data);
  const source = ctx.createMediaStreamSource(stream);
  source.connect(node);
  const meter = ctx.createAnalyser();
  source.connect(meter);
  const samples = new Float32Array(meter.fftSize);
  function level() {
    meter.getFloatTimeDomainData(samples);
    return Math.min(1, 5 * Math.sqrt(samples.reduce((sum, x) => sum + x * x, 0) / samples.length));
  }
  return { ctx, level, stop() { stream.getTracks().forEach((t) => t.stop()); ctx.close(); } };
}

export class Speaker {
  constructor(ctx) { this.ctx = ctx; this.at = 0; this.playing = new Set(); }
  push(buffer) {
    const pcm = new Int16Array(buffer);
    const sound = this.ctx.createBuffer(1, pcm.length, RATE);
    const out = sound.getChannelData(0);
    for (let i = 0; i < pcm.length; i++) out[i] = pcm[i] / 32768;
    const src = this.ctx.createBufferSource();
    src.buffer = sound; src.connect(this.ctx.destination);
    this.at = Math.max(this.at, this.ctx.currentTime + 0.05);
    src.start(this.at); this.at += sound.duration;
    this.playing.add(src); src.onended = () => this.playing.delete(src);
  }
  hush() { this.playing.forEach((s) => s.stop()); this.playing.clear(); this.at = 0; }
}
