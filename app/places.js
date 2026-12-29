import { h, api, toast, busy, unchecked } from "./ui.js";
import { words as message } from "./words.js";

const shown = p => p.shown || p.phone?.replace(/^(\+91)(\d{5})/, "$1 $2 ");
const mobile = p => /^\+91(?!80[2-4])[6-9]\d{9}$/.test(p.phone);      // 080 2… is a Bengaluru landline
const check = p => "https://www.google.com/maps/search/?api=1&query=" + encodeURIComponent([p.name, p.address, p.city].filter(Boolean).join(", "));

function searchForm(s, status, show) {
  if (!status.places)
    return null;
  const kind = h("input", { type: "text", maxLength: 120, value: s.details.place_type || s.details.want || "", required: true });
  const area = h("input", { type: "text", maxLength: 80, value: s.details.area || "", placeholder: "Indiranagar, Bengaluru", required: true });
  const find = h("button", { class: "quiet" }, "Find places");
  const note = h("p", { class: "small mute", role: "status" }, "Anywhere in India. Add the city if the area name is common.");
  return h("form", { class: "stack", onsubmit: e => {
    e.preventDefault();
    busy(find, note, async () => {
      show([]);
      const query = new URLSearchParams({ want: kind.value, area: area.value });
      if (s.id) query.set("search_id", s.id);
      const got = await api("places?" + query);
      show(got.places);
      note.textContent = got.credit || "Nothing found there. Try a simpler word or a bigger area.";
      note.hidden = false;
    });
  } }, h("label", { class: "field" }, "Kind of place", kind), h("label", { class: "field" }, "Area", area), find, note);
}

function addForm(add) {
  const name = h("input", { type: "text", maxLength: 160, placeholder: "Name", "aria-label": "Name", required: true });
  const number = h("input", { type: "text", inputMode: "tel", maxLength: 18, required: true,
    placeholder: "Indian number", "aria-label": "Phone number" });
  const paste = h("textarea", { rows: 3, maxLength: 5000, placeholder: "One name and number per line", "aria-label": "Your own numbers" });
  const read = h("button", { type: "button", class: "quiet", onmousedown: e => e.preventDefault() }, "Read the numbers");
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
      if (!/^\+91[1-9]\d{9}$/.test(value)) return warn("Enter a 10-digit Indian number.");
      add([{ name: name.value.trim(), phone: value }], true);
      name.value = number.value = "";
      warn("");
    } }, h("label", { class: "field" }, "Name", name), h("label", { class: "field" }, "Phone number", number), h("button", { class: "quiet" }, "Add place")),
    h("details", { class: "fold" }, h("summary", {}, "Paste several lines"), paste, read), error);
}

function unique(places, key) {
  const rows = new Map();
  for (const p of places) if (!rows.has(key(p))) rows.set(key(p), p);
  return [...rows.values()];
}

function info(p) {
  return h("span", { class: "grow" }, h("b", {}, p.name),
    h("small", {}, [shown(p), p.km != null && `about ${p.km} km away`, p.note].filter(Boolean).join(", ")),
    p.address != null && h("small", {}, [p.address, p.city].filter(Boolean).join(", ")));
}

// The list can be out of date, so checking a shop is one tap.
function look(p) {
  return p.address != null && h("a", { class: "place-check", href: check(p), target: "_blank", rel: "noopener noreferrer", "aria-label": `Check ${p.name} on Google Maps` }, "Check on Maps");
}

function ring(p) {
  return h("a", { href: "tel:" + p.phone, "aria-label": `Ring ${p.name}` }, "Ring yourself");
}

export function placePicker(s, status, people, apply) {
  const phone = status.phone, max = phone?.slots ?? 4;
  let saved = savedHere();
  const list = h("ul", { class: "people place-list" });
  const count = h("p", { role: "status", class: "small mute" });
  const language = label => h("select", { "aria-label": label },
    Object.entries(status.languages).map(([k, v]) => h("option", { value: k }, unchecked(k) ? `${v} (new)` : v)));
  const common = language("Language for all");
  const remember = lang => {
    try { localStorage.lang = lang; } catch {}
  };
  if (status.languages["hi-IN"]) common.value = "hi-IN";
  try { if (status.languages[localStorage.lang]) common.value = localStorage.lang; } catch {}
  const chosen = new Map();
  const own = [...people];
  let found = [];
  const key = p => p.phone || p;
  for (const p of people) chosen.set(key(p), { ...p });
  function update() {
    count.textContent = !phone && chosen.size === max ? message("four_people") : `${chosen.size} of ${max} selected`;
    apply([...chosen.values()]);
    for (const tick of list.querySelectorAll("input")) tick.disabled = !tick.checked && chosen.size >= max;
  }
  common.onchange = () => {
    remember(common.value);
    for (const p of chosen.values()) p.lang = common.value;
    for (const select of list.querySelectorAll("select")) select.value = common.value;
  };
  function row(p) {
    const actions = [look(p), p.phone && ring(p), p.phone && saveButton(p, saved, next => {
      saved = next;
      draw();
    }, () => chosen.get(key(p))?.lang || p.lang || common.value)];
    if (!p.phone) return h("li", {}, info(p), h("small", {}, "Add a number to call."), actions);
    if (phone && !mobile(p)) {
      return h("li", {}, info(p), h("small", {}, "Landline. The AI can only call Indian mobiles."), actions);
    }
    const id = key(p);
    const tick = h("input", { type: "checkbox", checked: chosen.has(id), "aria-label": `Select ${p.name}` });
    const lang = language(`Language for ${p.name}`);
    const savedLang = saved.find(place => place.phone === id)?.lang || p.lang;
    lang.value = chosen.get(id)?.lang || (status.languages[savedLang] ? savedLang : common.value);
    lang.hidden = !tick.checked;
    lang.onchange = () => {
      chosen.get(id).lang = lang.value;
      remember(lang.value);
      if (saved.some(place => place.phone === id)) {
        savePlaces(saved.map(place => place.phone === id ? { ...place, lang: lang.value } : place),
          next => { saved = next; });
      }
    };
    tick.onchange = () => {
      if (tick.checked) chosen.set(id, { name: p.name, phone: p.phone, lang: lang.value });
      else chosen.delete(id);
      lang.hidden = !tick.checked;
      update();
    };
    return h("li", {}, h("label", {}, tick, info(p)), lang, actions);
  }
  const results = () => unique([...found, ...own, ...s.saved, ...saved], key);
  function draw() {
    const rows = results();
    list.replaceChildren(...rows.map(row));
    common.parentElement?.toggleAttribute("hidden", !rows.length);
    count.hidden = !rows.length;
    update();
  }
  const search = searchForm(s, status, places => {
    own.push(...found.filter(p => chosen.has(key(p))));
    found = places;
    draw();
  });
  const add = addForm((places, typed) => {
    own.push(...places);
    if (typed) {                       // a place typed in by hand is one they want to call
      const p = places[0];
      if (chosen.size < max && (!phone || mobile(p)) && !chosen.has(key(p))) chosen.set(key(p), { name: p.name, phone: p.phone, lang: common.value });
    }
    draw();
    const at = results().findIndex(p => key(p) === key(places[0] || {}));
    list.children[at]?.scrollIntoView({ block: "center" });
  });
  draw();
  return h("div", { class: "stack" },
    h("h3", {}, "Call your own places"),
    h("p", {}, search ? "Find shops anywhere in India, or add your own numbers." : "Add the shops you want called."),
    !phone && h("p", { class: "calm" }, "Phone calls aren't connected in this demo. Try AI owners, or call the numbers yourself."),
    phone && h("p", { class: "mute" }, "Call Indian mobiles from 10 am to 7 pm. The AI call is recorded."),
    search && h("div", { class: "place-tools" }, search),
    search && h("p", { class: "mute" }, "The AI asks about your request on the call."),
    h("label", { class: "call-language", hidden: !list.children.length }, "Language for all", common),
    list, count, addOwn(add, search));
}

function savedHere() {
  try {
    return JSON.parse(localStorage.getItem("savedPlaces") || "[]").filter(p =>
      typeof p.name === "string" && p.name.length <= 160 && /^\+91[1-9]\d{9}$/.test(p.phone));
  } catch { return []; }
}

function addOwn(add, search) {
  return h("details", { class: "fold add-own", open: !search },
    h("summary", {}, "Add your own"), h("div", { class: "place-tools" }, add));
}

function savePlaces(next, apply) {
  try {
    localStorage.setItem("savedPlaces", JSON.stringify(next));
    apply(next);
  } catch { toast("Could not save on this device."); }
}

function saveButton(p, saved, apply, language = () => p.lang) {
  const has = saved.some(x => x.phone === p.phone);
  return h("button", { class: "quiet", type: "button", onclick: () => savePlaces(
    has ? saved.filter(x => x.phone !== p.phone) : [...saved, { ...p, lang: language() }], apply) }, has ? "Remove" : "Save");
}

export function placesPage(status) {
  const list = h("ul", { class: "people place-list" });
  const note = h("p", { class: "mute", role: "status" });
  let mine = savedHere(), found = [];
  const apply = next => {
    mine = next;
    draw();
  };
  function draw() {
    note.textContent = mine.length ? "Saved on this device" : "No saved places yet.";
    list.replaceChildren(...unique([...found, ...mine], p => p.phone).map(p =>
      h("li", {}, info(p), look(p), p.phone && ring(p), p.phone && saveButton(p, mine, apply))));
  }
  draw();
  const search = searchForm({ details: {} }, status, places => { found = places; draw(); });
  const add = addForm(places => savePlaces(unique([...mine, ...places], p => p.phone), apply));
  return h("div", { class: "stack loose" },
    search && h("div", { class: "place-tools" }, search),
    note, list, addOwn(add, search));
}
