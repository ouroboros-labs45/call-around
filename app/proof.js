// The work of the human check, in a worker so that the page stays quick: find n for which sha256(challenge + ":" + n) begins with `bits` zero bits.
// SHA-256 is written out here because crypto.subtle answers one promise at a time, which is many times slower for thousands of tiny messages.
const K = new Int32Array(64), H = new Int32Array(8);
for (let n = 2, i = 0; i < 64; n++) {
  let prime = true; for (let d = 2; d * d <= n; d++) if (n % d === 0) prime = false;
  if (!prime) continue;
  const part = x => (x - Math.floor(x)) * 2 ** 32 | 0;
  if (i < 8) H[i] = part(Math.sqrt(n));
  K[i++] = part(Math.cbrt(n));
}

const W = new Int32Array(64), S = new Int32Array(8);
export function sha256(text) {                 // letters, digits and signs only
  const bytes = new Uint8Array((text.length + 72) >> 6 << 6), view = new DataView(bytes.buffer);
  for (let i = 0; i < text.length; i++) bytes[i] = text.charCodeAt(i);
  bytes[text.length] = 128; view.setUint32(bytes.length - 4, text.length * 8);
  S.set(H);
  for (let at = 0; at < bytes.length; at += 64) {
    for (let i = 0; i < 16; i++) W[i] = view.getInt32(at + i * 4);
    for (let i = 16; i < 64; i++) {
      const x = W[i - 15], y = W[i - 2];
      W[i] = W[i - 16] + W[i - 7] + ((x >>> 7 | x << 25) ^ (x >>> 18 | x << 14) ^ x >>> 3) + ((y >>> 17 | y << 15) ^ (y >>> 19 | y << 13) ^ y >>> 10);
    }
    let [a, b, c, d, e, f, g, h] = S;
    for (let i = 0; i < 64; i++) {
      const t = h + ((e >>> 6 | e << 26) ^ (e >>> 11 | e << 21) ^ (e >>> 25 | e << 7)) + (e & f ^ ~e & g) + K[i] + W[i] | 0;
      const u = ((a >>> 2 | a << 30) ^ (a >>> 13 | a << 19) ^ (a >>> 22 | a << 10)) + (a & b ^ a & c ^ b & c) | 0;
      h = g; g = f; f = e; e = d + t | 0; d = c; c = b; b = a; a = t + u | 0;
    }
    S[0] += a; S[1] += b; S[2] += c; S[3] += d; S[4] += e; S[5] += f; S[6] += g; S[7] += h;
  }
  return S;
}

export function solve({ challenge, bits }) {     // `bits` is never more than 32
  for (let n = 0; ; n++) if (sha256(`${challenge}:${n}`)[0] >>> (32 - bits) === 0) return String(n);
}

if (typeof document === "undefined" && typeof postMessage === "function") onmessage = e => postMessage(solve(e.data));
