// Use only the owner's answer. A requested date or a time on its own is insufficient.
const months = "january february march april may june july august september october november december".split(" ");
const date = /\b(\d{1,2})(?:st|nd|rd|th)? (January|February|March|April|May|June|July|August|September|October|November|December) (\d{4})\b/gi;
const time = /\b(\d{1,2})(?::([0-5]\d))?\s*(am|pm)\b/gi;

// A relative day needs the actual call date, with no midnight crossover.
const indiaDay = seconds => new Date((seconds + 19800) * 1000).toISOString().slice(0, 10);

export function appointment(text, call) {
  const relative = [...text.matchAll(/\b(today|tomorrow)\b/gi)];
  if (relative.length) {
    if (relative.length !== 1 || !call?.since || !Number.isFinite(call.seconds)) return;
    if (indiaDay(call.since) !== indiaDay(call.since + call.seconds)) return;
    const offset = relative[0][0].toLowerCase() === "tomorrow" ? 86400 : 0;
    const [year, month, day] = indiaDay(call.since + offset).split("-");
    text = text.replace(relative[0][0], `${day} ${months[month - 1]} ${year}`);
  }
  if (/\b(?:no|not|never|or|between|before|after|by|around|about|maybe|if|until|till|from|to|ish|roughly|approximately|earliest|latest)\b|[?–—-]/i.test(text)) return;
  const dates = [...text.matchAll(date)], times = [...text.matchAll(time)];
  if (dates.length !== 1 || times.length !== 1) return;
  const [, day, month, year] = dates[0], [, hour, minute = "00", period] = times[0];
  if (+hour < 1 || +hour > 12 || +year < 1000) return;
  const m = months.indexOf(month.toLowerCase());
  const d = new Date(Date.UTC(+year, m, +day, +hour % 12 + (period.toLowerCase() === "pm" ? 12 : 0), +minute));
  if (d.getUTCMonth() !== m || d.getUTCDate() !== +day) return;
  return new Date(d.getTime() - 330 * 60000);
}

const stamp = d => d.toISOString().replace(/[-:]/g, "").replace(/\.\d{3}Z$/, "Z");

export function calendar(s, row) {
  if (!row?.available || !row.suits) return;
  const entries = s.before?.places.find(p => p.id === row.place.id)?.tea || [];
  const slots = entries.filter(t => /\b(?:visit|appointment|delivery|pickup|pick up|repair|booking|meeting|arrival|collection|fitting|slot)\b/i.test(t.label))
    .map(t => {
      const round = s.rounds[t.line?.round ?? row.round];
      return appointment(t.text, round?.calls.find(c => c.id === row.place.id));
    }).filter(Boolean);
  if (slots.length !== 1) return;
  const title = (row.kind === "practice" ? "Practice owner - " : "") + row.place.name;
  const summary = title.replace(/[\r\n]/g, " ").replace(/[,;\\]/g, "\\$&");
  const lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Call Around//Calendar//EN", "BEGIN:VEVENT",
    `UID:${s.id}-${row.place.id}@call-around`, `DTSTAMP:${stamp(new Date())}`, `DTSTART:${stamp(slots[0])}`,
    `SUMMARY:${summary}`, "END:VEVENT", "END:VCALENDAR", ""];
  return () => {
    const blob = new Blob([lines.join("\r\n")], { type: "text/calendar;charset=utf-8" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = "call-around.ics";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 10000);
  };
}
