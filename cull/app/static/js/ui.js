// Small helpers that every page uses: elements, icons, numbers in words, messages, and the talk with the server.

export const $ = (query, root = document) => root.querySelector(query);

/** What the server said about this computer, and whether a new version is being installed: mac, bin (what it calls its recycle bin), example (a path of a folder). */
export const pc = {mac: false, bin: "Recycle Bin", example: ""};
/** The window around this page, when it is the program for the Mac; null in Edge or another browser. */
export const shell = window.webkit?.messageHandlers?.keepers ?? null;
/** The folder window of the computer. Returns the path, or nothing. */
export async function ask(title) { return shell ? shell.postMessage({what: "folder", title}) : (await post("/api/ask", {title})).path; }

/** el("button.main", {onclick, title}, "Text", child, ...) */
export function el(what, props = {}, ...kids) {
  const [tag, ...classes] = what.split("."), e = document.createElement(tag || "div");
  if (classes.length) e.className = classes.join(" ");
  for (const [k, v] of Object.entries(props)) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "style") for (const [s, x] of Object.entries(v)) e.style.setProperty(s, x);
    else if (k in e && !k.includes("-") && k !== "list") e[k] = v;
    else e.setAttribute(k, v === true ? "" : v);
  }
  e.append(...kids.flat().filter(k => k !== null && k !== undefined && k !== false));
  return e;
}

/** Puts these in e instead of what is there; null and false are skipped. */
export function fill(e, ...kids) { e.replaceChildren(...kids.flat().filter(k => k !== null && k !== undefined && k !== false)); }

const PATHS = {
  check: "M4 10.5l4 4 8-9", search: "M9 3a6 6 0 100 12A6 6 0 009 3zM13.5 13.5L17.5 17.5", cross: "M5 5l10 10M15 5L5 15", left: "M12.5 4L6.5 10l6 6", right: "M7.5 4l6 6-6 6", down: "M5 7.5l5 5 5-5",
  folder: "M2.5 5.5h5l1.7 2h8.3v8.5h-15z", card: "M5 2.5h8l3 3v12H5zM8 5v3M10.5 5v3M13 6v2", grid: "M3 3h6v6H3zM11 3h6v6h-6zM3 11h6v6H3zM11 11h6v6h-6z",
  one: "M3 4h14v12H3z", two: "M2.5 4.5h7v11h-7zM10.5 4.5h7v11h-7z", focus: "M3 7V3h4M13 3h4v4M17 13v4h-4M7 17H3v-4M10 8v4M8 10h4", boxes: "M3 5h8v8H3zM9 9h8v7H9z",
  star: "M10 2.8l2.2 4.6 5 .7-3.6 3.5.9 5-4.5-2.4-4.5 2.4.9-5L2.8 8.1l5-.7z", undo: "M7 4L3.5 7.5 7 11M3.8 7.5H12a4.2 4.2 0 010 8.5H8", warn: "M10 3l7.5 13.5h-15zM10 8v4M10 14v.6",
  fresh: "M10 3v9M6 8.5l4 4 4-4M4 16.5h12", help: "M7.5 7.6a2.5 2.5 0 114 2c-1 .7-1.5 1.1-1.5 2.2M10 14.4v.6", more: "M5 10h.01M10 10h.01M15 10h.01", panel: "M3 4h14v12H3zM12.5 4v12", open: "M8 4H4v12h12v-4M11 4h5v5M16 4l-7 7", wait: "M10 5v5l3 2",
};
export function icon(name, size = 16) {
  const ns = "http://www.w3.org/2000/svg", s = document.createElementNS(ns, "svg"), p = document.createElementNS(ns, "path");
  for (const [k, v] of Object.entries({viewBox: "0 0 20 20", width: size, height: size, "aria-hidden": "true", class: `icon i-${name}`})) s.setAttribute(k, v);
  p.setAttribute("d", PATHS[name]); s.append(p);
  return s;
}

// ---------- numbers and dates in words
const number = new Intl.NumberFormat("en-US");
export const num = n => number.format(n);
export const count = (n, one, many = one + "s") => `${num(n)} ${n === 1 ? one : many}`;
export const bytes = n => n >= 1e9 ? `${(n / 1e9).toFixed(n >= 1e10 ? 0 : 1)} GB` : n >= 1e6 ? `${(n / 1e6).toFixed(n >= 1e7 ? 0 : 1)} MB` : `${Math.max(1, Math.round(n / 1e3))} KB`;
const when = text => new Date(text.length > 10 ? text.slice(0, 19) : text + "T12:00:00");
export const day = (text, year = true) => when(text).toLocaleDateString("en-GB", {weekday: "short", day: "numeric", month: "short", ...(year ? {year: "numeric"} : {})});
export const clock = (text, seconds = false) => when(text).toLocaleTimeString("en-GB", {hour: "2-digit", minute: "2-digit", ...(seconds ? {second: "2-digit"} : {})});
export function span(a, b) {
  if (a === b) return day(a);
  const [x, y] = [when(a), when(b)], f = (d, o) => d.toLocaleDateString("en-GB", o), full = {day: "numeric", month: "short", year: "numeric"};
  return `${f(x, x.getFullYear() !== y.getFullYear() ? full : x.getMonth() !== y.getMonth() ? {day: "numeric", month: "short"} : {day: "numeric"})} – ${f(y, full)}`;
}
/** "about 5 minutes left", also at the beginning of a sentence. */
export function remaining(seconds, begins = false) {
  const m = Math.round(seconds / 60), text = seconds < 50 ? "less than a minute left" : `about ${m < 60 ? count(m, "minute") : `${Math.floor(m / 60)} h ${m % 60} min`} left`;
  return begins ? text[0].toUpperCase() + text.slice(1) : text;
}

// ---------- the server
async function answer(r) {
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(body.error || `The program answered ${r.status}`), {status: r.status});
  return body;
}
export const get = url => fetch(url).then(answer);
export const post = (url, body = {}) => fetch(url, {method: "POST", headers: {"X-Keepers": "1"}, body: JSON.stringify(body)}).then(answer);

// ---------- messages
let hide = 0;
export function toast(text, action = null) {
  const t = $("#toast");
  t.replaceChildren(el("span", {}, text), ...(action ? [el("button.link", {onclick: () => { t.hidden = true; action[1](); }}, action[0])] : []));
  t.hidden = false; clearTimeout(hide); hide = setTimeout(() => { t.hidden = true; }, action ? 7000 : 4000);
}
export function alarm(text) { $("#alarm").textContent = text; $("#alarm").hidden = !text; }

/** A window with a question. Resolves to the value of the button, or null. */
export function dialog({title, body = [], buttons, wide = false}) {
  return new Promise(done => {
    const d = el(`dialog${wide ? ".wide" : ""}`, {"aria-label": title}), close = v => { d.close(); d.remove(); done(v); };
    d.append(el("h2", {}, title), el(".body", {}, body), el(".buttons", {}, buttons.map(b => Object.assign(el(`button${b.kind ? "." + b.kind : ""}`, {onclick: () => close(b.value), disabled: b.disabled}, b.text), {id: b.id || ""}))));
    d.addEventListener("cancel", e => { e.preventDefault(); close(null); });
    d.addEventListener("keydown", e => e.stopPropagation());
    document.body.append(d); d.showModal();
  });
}

/** A row of buttons of which one is pressed. */
export function choice(label, options, value, set) {
  const box = el(".choice", {role: "radiogroup", "aria-label": label});
  for (const [v, text, tip] of options) {
    box.append(el("button", {role: "radio", "aria-checked": String(v === value), title: tip, onclick: e => {
      for (const b of box.children) b.setAttribute("aria-checked", String(b === e.currentTarget));
      e.currentTarget.blur(); set(v);
    }}, text));
  }
  return box;
}
