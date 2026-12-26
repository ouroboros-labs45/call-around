// Marks for the places on the board. No people: every place is a price tag hanging from the phone wire,
// with a handset on it. A real person's line shows the first letter of their name instead.
const HANDSET = `<path class="handset" d="M6.62 10.79a15.150 15.150 0 0 0 6.590 6.590l2.200-2.200a1 1 0 0 1 1.020-.24 11.360 11.360 0 0 0 3.570.57 1 1 0 0 1 1 1V20a1 1 0 0 1-1 1A17 17 0 0 1 3 4a1 1 0 0 1 1-1h3.500a1 1 0 0 1 1 1 11.360 11.360 0 0 0 .57 3.570 1 1 0 0 1-.25 1.020z"/>`;
const TAG = `<path class="skin tag" d="M50 3 92 30v62a6 6 0 0 1-6 6H14a6 6 0 0 1-6-6V30z"/><circle class="hole" cx="50" cy="25" r="6"/>`;

/** The mark of a place. `kind` "person": the first letter of their name instead. */
export function face(id, kind, name = "") {
  const el = document.createElement("span");
  el.className = "face"; el.setAttribute("aria-hidden", "true");
  if (kind === "person") { el.classList.add("real"); const b = document.createElement("b"); b.textContent = (name.trim()[0] || "?").toUpperCase(); el.append(b); return el; }
  el.innerHTML = `<svg viewBox="-4 -10 108 112">${TAG}<g class="ring" transform="translate(27 42) scale(1.9)">${HANDSET}</g></svg>`;
  return el;
}

/** The caller itself, and the "o" in the name: a handset on a disc. */
export const CALLER = `<svg viewBox="0 0 100 100" aria-hidden="true"><circle class="disc" cx="50" cy="50" r="48"/><g class="hole" transform="translate(20 20) scale(2.5)">${HANDSET}</g></svg>`;
export function caller() { const el = document.createElement("span"); el.className = "me"; el.setAttribute("aria-hidden", "true"); el.innerHTML = CALLER; return el; }
