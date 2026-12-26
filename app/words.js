// Every message the app can show when something is wrong, off or missing. They are in words.json, for the pages and the server;
// the server sends the wording that fits, on your own computer or open to everyone.
const all = await fetch(new URL("./words.json", import.meta.url)).then(r => r.json()).catch(() => ({}));
export const words = key => all[key] ?? "Something went wrong. Please try again.";
