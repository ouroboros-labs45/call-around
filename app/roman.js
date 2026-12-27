// No Indian script on screen: every Hindi or Telugu line is shown in English letters (Hinglish, Romanised Telugu),
// made by Sarvam's transliteration. The data and the voice keep their own script; only what is shown changes.
const INDIC = /[\u0900-\u0DFF]/, done = new Map(), asked = new Set(), waiting = new Map();
let timer = 0, where = "api/roman";

/** The element that holds one whole line: the nearest one marked with a language, else the text's own parent. */
const unit = node => node.parentElement?.closest("[lang]:not([lang^=en])") || node.parentElement;

function show(el, native) {
  const roman = done.get(native);
  el.dataset.native = native;
  el.textContent = roman === undefined ? "…" : roman || native;      // no English letters: the line itself, never an empty gap
  el.classList.toggle("noroman", roman === null);
  el.dataset.shown = el.textContent;
}

async function fetchAll() {
  timer = 0;
  let room = 400;                                              // letters in one request: what the server sets money aside for
  const texts = [...waiting.keys()].filter(t => !asked.has(t)).slice(0, 20).filter((t, i) => (room -= Math.min(t.length, 400)) >= 0 || !i);
  if (!texts.length) return;
  texts.forEach(t => asked.add(t));
  let roman = [];
  try {
    const [, page, search = ""] = location.hash.split("/");      // the search on screen: only its own lines are turned
    const r = await fetch(where, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(where.includes("/c/") ? { texts } : { texts, search: page === "s" ? search : "" }) });
    roman = r.ok ? (await r.json()).roman : [];
  } catch { /* shown as nothing; the English line under it stays */ }
  texts.forEach((t, i) => {
    done.set(t, roman[i] ?? null);
    for (const el of waiting.get(t) || []) if (el.isConnected && el.dataset.native === t) show(el, t);
    waiting.delete(t);
  });
  if (waiting.size) timer = setTimeout(fetchAll, 30);
}

function look(el) {
  if (!el || el.hasAttribute("data-verbatim") || el.dataset.shown === el.textContent) return;
  const native = el.textContent;
  if (!INDIC.test(native)) return;
  if (el.closest(".partial")) { el.dataset.native = native; el.textContent = "…"; el.dataset.shown = "…"; return; }      // still being heard: wait for the whole line
  if (!done.has(native)) {
    if (!waiting.has(native)) waiting.set(native, new Set());
    waiting.get(native).add(el);
    timer ||= setTimeout(fetchAll, 120);
  }
  show(el, native);
}

function sweep(root) {
  const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, { acceptNode: n => INDIC.test(n.data) ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP });
  const found = new Set();
  while (walk.nextNode()) found.add(unit(walk.currentNode));
  found.forEach(look);
}

/** Watches the whole page from now on. Words that appear one by one are shown as one line once they are all in. */
export function romanise(root = document.body, url = "api/roman") {
  where = url;
  sweep(root);
  new MutationObserver(changes => {
    for (const c of changes) {
      if (c.type === "characterData") look(unit(c.target));
      else c.addedNodes.forEach(n => n.nodeType === 3 ? look(unit(n)) : n.nodeType === 1 && sweep(n));
    }
  }).observe(root, { subtree: true, childList: true, characterData: true });
}
