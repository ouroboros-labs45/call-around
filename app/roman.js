// Keep the original words for the voice. Only a tap asks for English letters.
const INDIC = /[\u0900-\u0DFF]/, lines = new WeakMap();
let where = "api/roman";

function show(el, text) {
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
    let stop = false, retry = false;
    try {
      const body = where.includes("/c/") ? { texts } : { texts, search: page === "s" ? search : "" };
      const r = await fetch(where, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
      if (r.status === 429) stop = retry = true;
      if (r.ok) {
        const data = await r.json();
        roman = data.roman || [];
        if (data.retry) stop = retry = true;
        if (data.limited) {
          stop = true;
          failure = "The spending limit is reached. English letters are unavailable.";
        }
      }
    } catch { /* the English caption stays on screen */ }
    for (const [text, buttons] of waiting) {
      const i = texts.indexOf(text);
      if (i < 0 && !stop) continue;
      const value = roman[i];
      for (const button of buttons) {
        if (typeof value === "string" && value.trim() && !INDIC.test(value)) button.replaceWith(value);
        else if (retry) {
          button.disabled = false;
          button.textContent = "Try English letters again";
        } else button.replaceWith(failure);
      }
      waiting.delete(text);
    }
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
