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
  const saved = savedHere(status);
  const list = h("ul", { class: "people place-list" });
  const count = h("p", { role: "status", class: "small mute" });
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
    apply([...chosen.values()]);
    for (const tick of list.querySelectorAll("input")) tick.disabled = !tick.checked && chosen.size >= max;
  }
  common.onchange = () => {
    for (const p of chosen.values()) p.lang = common.value;
    for (const select of list.querySelectorAll("select")) select.value = common.value;
  };
  function row(p) {
    const landline = !!p.phone && !mobile(p);
    if (!p.phone) return h("li", {}, info(p), h("small", {}, "Add a number to call."));
    if (phone && !mobile(p)) {
      return h("li", {}, info(p), h("small", {}, landline ?
        "Landline. The AI can only call mobiles." : "The AI can only call Indian mobiles."), look(p), p.phone && ring(p));
    }
    const id = key(p);
    const tick = h("input", { type: "checkbox", checked: chosen.has(id), "aria-label": `Select ${p.name}` });
    const lang = language(`Language for ${p.name}`);
    lang.value = chosen.get(id)?.lang || common.value;
    lang.hidden = !tick.checked;
    lang.onchange = () => { chosen.get(id).lang = lang.value; };
    tick.onchange = () => {
      if (tick.checked) chosen.set(id, { name: p.name, phone: p.phone, lang: lang.value });
      else chosen.delete(id);
      lang.hidden = !tick.checked;
      update();
    };
    return h("li", {}, h("label", {}, tick, info(p)), lang, look(p), landline && ring(p));
  }
  function draw() {
    const rows = unique([...own, ...found, ...s.saved, ...saved], key);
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
    const at = unique([...own, ...found, ...s.saved, ...saved], key).findIndex(p => key(p) === key(places[0] || {}));
    list.children[at]?.scrollIntoView({ block: "center" });
  });
  draw();
  return h("div", { class: "stack" },
    h("h3", {}, "Call your own places"),
    h("p", {}, search ? "Find shops anywhere in India, or add your own numbers." : "Add the shops you want called."),
    !phone && h("p", { class: "calm" }, "Phone calls aren't connected in this demo. Try AI owners, or call the numbers yourself."),
    phone && h("p", { class: "mute" }, "Call Indian mobiles from 10 am to 7 pm. The AI call is recorded."),
    h("div", { class: "place-tools" }, search, h("div", { class: "stack" }, search && h("h3", {}, "Add your own"), add)),
    search && h("p", { class: "mute" }, "The AI asks about your request on the call."),
    h("label", { class: "call-language", hidden: !list.children.length }, "Language for all", common), list, count);
}

function savedHere(status) {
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
      return h("li", {}, info(p), look(p), ring(p),
        h("button", { class: "chip", onclick: () => save(saved ? mine.filter(x => x.phone !== p.phone) : [...mine, p]) }, saved ? "Remove" : "Save"));
    }));
  }
  draw();
  return h("div", { class: "stack loose" },
    h("div", { class: "place-tools" },
      searchForm({ details: {} }, status, places => { found = places; draw(); }),
      h("div", { class: "stack" }, h("h2", {}, "Add your own"),
        addForm(places => save(unique([...mine, ...places], p => p.phone))))),
    note, list);
}
