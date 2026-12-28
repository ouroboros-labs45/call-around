// Keep the original words for the voice. Only a tap asks for English letters.
const INDIC = /[\u0900-\u0DFF]/, saved = new Map();
let where = "api/roman";

export function rememberLetters(search) {
  const cache = saved.get(search.id) || new Map();
  for (const [key, value] of Object.entries(search.romans || {})) cache.set(key, value);
  saved.set(search.id, cache);
}

function show(el, text) {
  const [, page, id] = location.hash.split("/");
  const search = page === "s" ? id : "";
  const key = text.normalize("NFC").trim().replace(/\s+/g, " ");
  const cache = saved.get(search) || new Map();
  saved.set(search, cache);
  if (cache.has(key)) {
    el.textContent = cache.get(key);
    return;
  }
  const button = document.createElement("button");
  button.type = "button";
  button.className = "quiet letters";
  button.textContent = "Show in English letters";
  let tried = false;
  button.onclick = async () => {
    if (button.disabled) return;
    button.disabled = true;
    button.textContent = "Getting English letters…";
    let failure = "Couldn’t show this in English letters.", retry = false;
    try {
      const body = { texts: [text] };
      if (!where.includes("/c/")) body.search = search;
      const r = await fetch(where, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
      if (r.ok) {
        const data = await r.json();
        const value = data.roman?.[0];
        if (typeof value === "string" && value.trim() && !INDIC.test(value)) {
          cache.set(key, value);
          if (tried) el.replaceChildren(value);
          else button.replaceWith(value);
          return;
        }
        if (data.limited) failure = "The spending limit is reached.";
        else if (data.retry) { failure = "Busy. Try again later."; retry = true; }
      } else if (r.status === 429) { failure = "Busy. Try again later."; retry = true; }
      else if (r.status >= 500) retry = true;
    } catch { retry = true; }
    if (el.classList?.contains("letters-box")) {
      button.disabled = false;
      button.textContent = "Try again";
      el.replaceChildren(failure, ...(retry ? [button] : []));
      return;
    }
    const original = document.createElement("span");
    original.className = "original";
    original.textContent = text;
    if (retry) {
      tried = true;
      button.disabled = false;
      button.textContent = "Try again";
      el.replaceChildren(original, " " + failure + " ", button);
    } else if (tried) el.replaceChildren(original, " " + failure);
    else button.replaceWith(original, " " + failure);
  };
  el.replaceChildren(button);
}

function look(node) {
  if (!INDIC.test(node.data)) return;
  const original = node.parentElement?.closest(".original, .caption-line .words");
  if (original) {
    const box = original.nextElementSibling;
    if (box?.classList.contains("letters-box") && !box.hasChildNodes()) show(box, original.textContent);
    return;
  }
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
