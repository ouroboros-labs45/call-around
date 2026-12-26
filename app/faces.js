// Drawn faces. A cartoon is always a practice owner, played by AI. A real person is shown by their initial.
const EYES = `<g class="eyes"><ellipse cx="37" cy="50" rx="4.4" ry="5.6"/><ellipse cx="63" cy="50" rx="4.4" ry="5.6"/></g>`;
const SHUT = `<g class="shut line"><path d="M31 50q6 5 12 0"/><path d="M57 50q6 5 12 0"/></g>`;
const MOUTH = `<g class="mouth"><path class="smile line" d="M40 67q10 9 20 0"/><path class="flat line" d="M42 69h16"/><path class="sour line" d="M40 72q10-9 20 0"/><path class="grin" d="M36 64h28q-2 16-14 16T36 64z"/><ellipse class="open" cx="50" cy="69" rx="8" ry="7"/></g>`;
const CHEEKS = `<g class="cheeks"><circle cx="27" cy="62" r="5.5"/><circle cx="73" cy="62" r="5.5"/></g>`;
const brows = (a, b, w = 4) => `<g class="brows line" stroke-width="${w}"><path d="${a}"/><path d="${b}"/></g>`;

const LOOKS = {
  // an old man: bald on top, thick brows, a big moustache
  p1: { back: `<path d="M9 46q-7 3-4 12 3 7 10 5zM91 46q7 3 4 12-3 7-10 5z"/>`, front: brows("M28 40q9-6 17-1", "M55 39q8-5 17 1", 5.5) + `<path d="M50 59c-5-5-14-4-18 1-3 4-8 4-10 2 1 8 12 11 20 7 4-2 6-4 8-4s4 2 8 4c8 4 19 1 20-7-2 2-7 2-10-2-4-5-13-6-18-1z"/>`, lower: true },
  // a woman: hair parted in the middle, a bun, a bindi
  p2: { back: `<circle cx="50" cy="5" r="13"/>`, front: `<path d="M50 8C24 7 9 24 8 48c12-3 34-12 42-34 8 22 30 31 42 34C91 24 76 7 50 8z"/><circle class="dot" cx="50" cy="38" r="3.2"/><g class="gem"><circle cx="8" cy="68" r="4.4"/><circle cx="92" cy="68" r="4.4"/></g>` },
  // a woman in a hurry: a fringe and round glasses
  p3: { back: `<path d="M4 50C2 16 24 2 50 2s48 14 46 48l-2 32c-6 4-12 2-14-2V34H20v46c-2 4-8 6-14 2z"/>`, front: `<path d="M12 40C14 18 30 8 50 8s36 10 38 32c-20 2-24-6-30-14-6 10-26 16-46 14z"/><g class="line" stroke-width="3.6"><circle cx="37" cy="51" r="11.5"/><circle cx="63" cy="51" r="11.5"/><path d="M48.500 50h3"/></g>` },
  // a salesperson: hair swept to one side, a headset
  p4: { back: ``, front: `<path d="M10 42C10 18 28 5 52 6c22 1 36 14 38 32-14-1-26-6-34-15-6 12-24 20-46 19z"/><g class="line" stroke-width="4"><path d="M8 58q0 26 28 27"/></g><rect x="1" y="44" width="11" height="20" rx="5.500"/><rect x="88" y="44" width="11" height="20" rx="5.500"/><circle cx="37" cy="85" r="4.500"/>` },
  // a man with a cap and a beard, who does not talk to machines
  p5: { back: ``, front: brows("M29 43l15 3", "M71 43l-15 3", 5) + `<path d="M9 36C12 14 30 5 50 5s38 9 41 31z"/><path d="M4 35h70q8 0 8 5H6q-4-1-2-5z"/><path d="M8 58c2 26 20 38 42 38s40-12 42-38c-6 6-12 4-18 2-8-4-40-4-48 0-6 2-12 4-18-2z"/>`, pale: true },
};

/** The face of a place. `kind` "person": the first letter of their name instead. */
export function face(id, kind, name = "") {
  const el = document.createElement("span");
  el.className = "face"; el.setAttribute("aria-hidden", "true");
  if (kind === "person") { el.classList.add("real"); const b = document.createElement("b"); b.textContent = (name.trim()[0] || "?").toUpperCase(); el.append(b); return el; }
  const look = LOOKS[id] || LOOKS[["p1", "p2", "p3", "p4", "p5"][[...id].reduce((n, c) => n + c.charCodeAt(0), 0) % 5]];
  el.innerHTML = `<svg viewBox="-4 -10 108 112">${look.back}<circle class="skin" cx="50" cy="50" r="45"/>${CHEEKS}<g class="${look.pale ? "over" : ""}">${look.pale ? look.front : EYES + SHUT}</g><g class="${look.lower ? "lower" : ""}">${look.pale ? `<g class="pale">${MOUTH}</g>` : MOUTH}</g>${look.pale ? EYES + SHUT : look.front}</svg>`;
  return el;
}

/** The caller itself: the same drawing as the name mark. */
export const CALLER = `<svg viewBox="0 0 100 100" aria-hidden="true"><circle class="disc" cx="50" cy="50" r="48"/><g class="hole"><ellipse cx="35" cy="42" rx="6.500" ry="9"/><ellipse cx="65" cy="42" rx="6.500" ry="9"/><ellipse class="open" cx="50" cy="69" rx="13" ry="11"/></g></svg>`;
export function caller() { const el = document.createElement("span"); el.className = "me"; el.setAttribute("aria-hidden", "true"); el.innerHTML = CALLER; return el; }
