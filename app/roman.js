// Keep the original words for the voice. Only a tap asks for English letters.
const INDIC = /[\u0900-\u0DFF]/, lines = new WeakMap(), done = new Map();
let where = "api/roman";

function show(el, text) {
  const roman = done.get(text);
  if (roman && !INDIC.test(roman)) {
    el.textContent = roman;
    return;
  }
  const button = document.createElement("button");
  button.type = "button";
  button.className = "quiet letters";
  button.textContent = "Show in English letters";
  button.onclick = () => read(el);
  lines.set(button, text);
  el.replaceChildren(button);
}

async function read(el) {
  const scope = el.closest(".lines, .script, #words") || el;
  const waiting = new Map();
  for (const button of scope.querySelectorAll("button.letters:enabled")) {
    const text = lines.get(button);
    if (!waiting.has(text)) waiting.set(text, []);
    waiting.get(text).push(button);
    button.disabled = true;
    button.textContent = "Getting English letters…";
  }
  const [, page, search = ""] = location.hash.split("/");
  while (waiting.size) {
    const texts = [];
    let size = 0;
    for (const text of waiting.keys()) {
      if (texts.length === 20) break;
      if (texts.length && size + text.length > 400) continue;
      texts.push(text);
      size += text.length;
    }
    let roman = [], failure = "Couldn’t show this in English letters.";
    try {
      const body = where.includes("/c/") ? { texts } : { texts, search: page === "s" ? search : "" };
      const r = await fetch(where, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
      if (r.ok) {
        const data = await r.json();
        roman = data.roman || [];
        if (data.limited) failure = "The spending limit is reached. English letters are unavailable.";
      }
    } catch { /* the English caption stays on screen */ }
    texts.forEach((text, i) => {
      const value = roman[i];
      if (typeof value === "string" && value.trim() && !INDIC.test(value)) {
        done.set(text, value);
        if (done.size > 2000) done.delete(done.keys().next().value);
      }
      for (const button of waiting.get(text)) {
        if (done.has(text)) button.replaceWith(done.get(text));
        else button.replaceWith(failure);
      }
      waiting.delete(text);
    });
  }
}

function look(node) {
  if (!INDIC.test(node.data)) return;
  const el = node.parentElement?.closest("p[lang]:not([lang^=en]), .script p, #words p");
  if (el?.closest(".partial")) el.textContent = "…";
  else if (el) show(el, el.textContent);
  else node.data = node.data.replace(/[\u0900-\u0DFF]+/g, "…");
}

function sweep(root) {
  if (root.nodeType === 3) return look(root);
  const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const found = [];
  while (walk.nextNode()) if (INDIC.test(walk.currentNode.data)) found.push(walk.currentNode);
  found.forEach(look);
}

export function romanise(root = document.body, url = "api/roman") {
  where = url;
  sweep(root);
  new MutationObserver(changes => {
    for (const c of changes) {
      if (c.type === "characterData") look(c.target);
      else c.addedNodes.forEach(sweep);
    }
  }).observe(root, { subtree: true, childList: true, characterData: true });
}
