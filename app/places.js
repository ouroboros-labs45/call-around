import { h, api, toast, panel, busy, unchecked } from "./ui.js";
import { words as message } from "./words.js";

const shown = p => p.shown || p.phone?.replace(/^(\+91)(\d{5})/, "$1 $2 ");
const mobile = p => /^\+91[6-9]\d{9}$/.test(p.phone);

function searchForm(s, status, show) {
  if (status.public || !status.places)
    return h("p", { class: "mute" }, "The Hyderabad list is not available here.");
  const kind = h("input", { type: "text", maxLength: 120, value: s.details.place_type || s.details.want || "", required: true });
  const area = h("input", { type: "text", maxLength: 80, value: s.details.area || "" });
  const find = h("button", { class: "quiet" }, "Find places");
  const note = h("p", { class: "small mute", role: "status" }, "Hyderabad only. Check the numbers first.");
  return h("form", { class: "stack", onsubmit: e => {
    e.preventDefault();
    busy(find, note, async () => {
      show([]);
      const query = new URLSearchParams({ want: kind.value, area: area.value });
      if (s.id) query.set("search_id", s.id);
      const got = await api("places?" + query);
      show(got.places);
      note.textContent = got.credit || "No places found. Try a simpler word or a bigger area.";
      note.hidden = false;
    });
  } }, h("label", {}, "Kind of place", kind), h("label", {}, "Area", area), find, note);
}

function addForm(phone, add) {
  const name = h("input", { type: "text", maxLength: 160, placeholder: "Name", "aria-label": "Name", required: true });
  const number = h("input", { type: "text", inputMode: "tel", maxLength: 18, required: !!phone,
    placeholder: phone ? "Indian number" : "WhatsApp number (optional)", "aria-label": "Phone number" });
  const paste = h("textarea", { rows: 3, maxLength: 5000, placeholder: "One name and number per line", "aria-label": "Your own numbers" });
  const read = h("button", { type: "button", class: "quiet" }, "Read the numbers");
  const error = h("p", { class: "error", role: "alert", hidden: true });
  function warn(text) {
    error.textContent = text;
    error.hidden = !text;
  }
  read.onclick = () => busy(read, error, async () => {
    const got = await api("pasted", "POST", { text: paste.value });
    const valid = got.places.filter(p => p.name.length <= 160);
    add(valid);
    const unread = [...got.unread, ...got.places.filter(p => p.name.length > 160).map(p => p.name)];
    warn(unread.length ? "Could not read " + unread.join(", ") : valid.length ? "" : "No phone number found.");
    paste.value = unread.join("\n");
  });
  return h("div", { class: "stack" },
    h("form", { class: "stack", onsubmit: e => {
      e.preventDefault();
      if (!name.value.trim()) return name.focus();
      const digits = number.value.replace(/[\s()-]/g, "");
      const value = digits.replace(/^(?:\+?91|0)?([1-9]\d{9})$/, "+91$1");
      if (value && !/^\+91[1-9]\d{9}$/.test(value)) return warn("Enter a 10-digit Indian number.");
      add([{ name: name.value.trim(), phone: value || null }]);
      name.value = number.value = "";
      warn("");
    } }, name, number, h("button", { class: "quiet" }, "Add")),
    h("details", { class: "fold" }, h("summary", {}, "Paste several lines"), paste, read), error);
}

function unique(places, key) {
  const rows = new Map();
  for (const p of places) if (!rows.has(key(p))) rows.set(key(p), p);
  return [...rows.values()];
}

function info(p) {
  return h("span", { class: "grow" }, h("b", {}, p.name),
    h("small", {}, [shown(p), p.km != null && `about ${p.km} km`, p.note, p.source].filter(Boolean).join(" · ")));
}

function ring(p) {
  return h("a", { href: "tel:" + p.phone, "aria-label": `Ring ${p.name}` }, "Ring yourself");
}

export function placePicker(s, status, people, apply) {
  const phone = status.phone, max = phone?.slots ?? 4;
  const saved = savedHere(status);
  const list = h("ul", { class: "people place-list" });
  const count = h("p", { role: "status", class: "small mute" });
  const go = h("button", { class: "main", disabled: true }, phone ? "Call for real" : "Make call links");
  const language = label => h("select", { "aria-label": label },
    Object.entries(status.languages).map(([k, v]) => h("option", { value: k }, unchecked(k) ? `${v} (new)` : v)));
  const common = language("Language for all");
  const chosen = new Map();
  const own = [...people];
  let found = [];
  const key = p => p.phone || p;
  for (const p of people) chosen.set(key(p), { ...p });
  function update() {
    count.textContent = !phone && chosen.size === max ? message("four_people") : `${chosen.size} of ${max} selected`;
    go.disabled = !chosen.size;
    for (const tick of list.querySelectorAll("input")) tick.disabled = !tick.checked && chosen.size >= max;
  }
  common.onchange = () => {
    for (const p of chosen.values()) p.lang = common.value;
    for (const select of list.querySelectorAll("select")) select.value = common.value;
  };
  go.onclick = () => apply([...chosen.values()]);
  function row(p) {
    const landline = p.phone?.startsWith("+9140");
    if (phone && !mobile(p)) {
      return h("li", {}, info(p), h("small", {}, landline ?
        "Landline. The AI can only call mobiles." : "The AI can only call Indian mobiles."), p.phone && ring(p));
    }
    const id = key(p);
    const tick = h("input", { type: "checkbox", checked: chosen.has(id), "aria-label": `Select ${p.name}` });
    const lang = language(`Language for ${p.name}`);
    lang.value = chosen.get(id)?.lang || common.value;
    lang.hidden = !tick.checked;
    lang.onchange = () => { chosen.get(id).lang = lang.value; };
    tick.onchange = () => {
      if (tick.checked) chosen.set(id, { name: p.name, phone: p.phone, lang: lang.value, dialled: !!phone });
      else chosen.delete(id);
      lang.hidden = !tick.checked;
      update();
    };
    return h("li", {}, h("label", {}, tick, info(p)), lang, landline && ring(p));
  }
  function draw() {
    const rows = unique([...own, ...found, ...s.saved, ...saved], key);
    list.replaceChildren(...rows.map(row));
    update();
  }
  const search = searchForm(s, status, places => {
    own.push(...found.filter(p => chosen.has(key(p))));
    found = places;
    draw();
  });
  const add = addForm(phone, places => {
    own.push(...places);
    draw();
  });
  draw();
  return h("div", { class: "stack" },
    h("div", { class: "place-tools" }, search, h("div", { class: "stack" }, h("h3", {}, "Add your own"), add)),
    h("p", { class: "mute" }, "The AI asks about prices, food and other needs on the call."),
    h("label", {}, "Language for all", common), list, count, go);
}

// The answer page uses the same search for manual calls and saving numbers.
export function realPlaces(s, onSaved) {
  panel("Ring real places yourself", () => {
    const out = h("ul", { class: "people place-list" });
    const controls = h("div", { class: "stack" }, "Loading…");
    let mine = [...s.saved], found = [], own = [];
    async function save(p) {
      const next = mine.some(x => x.phone === p.phone) ? mine.filter(x => x.phone !== p.phone) : [...mine, p];
      try {
        const got = await api(`searches/${s.id}/saved`, "PUT", { places: next });
        mine = got.saved;
        onSaved(got);
        draw();
      } catch (e) { toast(e.message); }
    }
    function draw() {
      const rows = unique([...mine, ...own, ...found], p => p.phone);
      out.replaceChildren(...rows.map(p => h("li", {}, info(p), ring(p),
        h("button", { class: "chip", onclick: () => save(p) }, mine.includes(p) ? "Remove" : "Save"))));
    }
    api("status").then(status => {
      controls.replaceChildren(searchForm(s, status, places => { found = places; draw(); }),
        h("h3", {}, "Add your own"), addForm(true, places => { own.push(...places); draw(); }));
    }).catch(e => { controls.textContent = e.message; });
    draw();
    return h("div", { class: "stack" }, controls, out);
  });
}


function savedHere(status) {
  if (status.public) return [];
  try {
    return JSON.parse(localStorage.getItem("savedPlaces") || "[]").filter(p =>
      typeof p.name === "string" && p.name.length <= 160 && /^\+91[1-9]\d{9}$/.test(p.phone));
  } catch { return []; }
}

export function placesPage(status) {
  const list = h("ul", { class: "people place-list" });
  const note = h("p", { class: "mute", role: "status" });
  let mine = savedHere(status), found = [];
  function save(next) {
    try {
      localStorage.setItem("savedPlaces", JSON.stringify(next));
      mine = next;
      draw();
    } catch { toast("Could not save on this device."); }
  }
  function draw() {
    note.textContent = mine.length ? "Saved on this device" : "No saved places yet.";
    list.replaceChildren(...unique([...mine, ...found], p => p.phone).map(p => {
      const saved = mine.some(x => x.phone === p.phone);
      return h("li", {}, info(p), ring(p),
        h("button", { class: "chip", onclick: () => save(saved ? mine.filter(x => x.phone !== p.phone) : [...mine, p]) }, saved ? "Remove" : "Save"));
    }));
  }
  draw();
  return h("div", { class: "stack loose" },
    h("div", { class: "place-tools" },
      searchForm({ details: {} }, status, places => { found = places; draw(); }),
      h("div", { class: "stack" }, h("h2", {}, "Add your own"),
        addForm(true, places => save(unique([...mine, ...places], p => p.phone))))),
    note, list);
}
