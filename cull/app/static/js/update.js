// New versions: the line on the first page that offers one, how far it is, and the moment in which it takes over. Everything it needs is downloaded while the program stays open.
import {bytes, dialog, el, fill, get, icon, remaining, pc, post, toast} from "./ui.js";

const DAYS = 7 * 24 * 3600e3;
const stored = k => { try { return JSON.parse(localStorage.getItem(k)); } catch { return null; } };
let asked = false;                                               // it was asked for here, and this page was not left since: then it opens by itself

/** What is shown above the folders: a new version, how far it is, one that did not open, or nothing. */
export function offer(u, redraw) {
  const n = u.new, put = stored("update.later");
  if (u.ready && n) {
    if (asked) { asked = false; reopen(u, redraw); return null; }
    return el(".notice.fresh", {}, icon("fresh", 20), el("span", {}, el("strong", {}, `Keepers ${n.version} is ready`), ". It opens the next time, or now"), el("button.main", {onclick: () => reopen(u, redraw)}, "Open it now"));
  }
  if (u.doing && n) return progress(u, n, redraw);
  if (asked) { asked = false; if (u.error) toast(u.error); }
  if (u.failed && !n) return el(".notice.call", {}, icon("warn", 20), el("span", {}, `Keepers ${u.failed} did not open on this computer, so you are back in ${u.build}. Your scans and decisions are safe.`),      // a newer one is offered instead
    el("button", {onclick: async e => { e.target.disabled = true; if ((await look())?.new?.version === u.failed) return install(redraw); redraw(); }}, "Try again"));
  if (!n || put?.version === n.version && Date.now() - put.at < DAYS) return null;
  const later = el("button", {onclick: () => { localStorage.setItem("update.later", JSON.stringify({version: n.version, at: Date.now()})); redraw(); }}, "Later");
  if (n.least) return el(".notice", {}, icon("fresh", 20), el("span", {}, `Keepers ${n.version} needs ${pc.mac ? `macOS ${n.least}` : "a newer Windows"}. You can go on with this version.`), later);
  return el(".notice.fresh", {}, icon("fresh", 20), el("span", {}, el("strong", {}, `Keepers ${n.version} is available`), `. ${bytes(n.size)}, and your scans and decisions stay`),
    n.news.length ? el("button.link", {onclick: async () => { if (await news(n)) install(redraw); }}, "What’s new") : null, later,
    el("button.main", {onclick: () => install(redraw)}, "Update"));
}
const news = n => dialog({title: `What’s new in Keepers ${n.version}`, wide: true, body: [n.date ? el("p.dim", {}, n.date) : null, el("ul.news", {}, n.news.map(t => el("li", {}, t)))].filter(Boolean),
  buttons: [{text: "Close", value: null}, {text: "Update", kind: "main", value: true}]});

async function install(redraw) {
  try { await post("/api/update", {go: true}); asked = true; } catch (e) { toast(e.message); }
  redraw();
}
function progress(u, n, redraw) {
  const d = u.doing, step = d.steps?.[d.step] ?? "Downloading", share = Math.floor(100 * Math.min(1, d.share));
  const line = d.step ? step : d.waiting ? "Waiting for the internet connection" : [`Downloading ${bytes(d.got)} of ${bytes(d.size)}`, d.left ? remaining(d.left) : null].filter(Boolean).join(", ");
  return el(".notice.fresh.doing", {}, icon("fresh", 20), el("span", {}, el("strong", {}, `Updating to Keepers ${n.version}`), `. ${line}`,
    el(".meter.go", {role: "progressbar", "aria-valuenow": share, "aria-label": step}, el("i", {style: {width: `${d.step === 3 ? 100 : share}%`}})), el("small", {}, "You can go on working. If you close Keepers, it still goes on.")),
  el("button", {onclick: async () => { asked = false; try { await post("/api/update", {stop: true}); } catch (e) { toast(e.message); } redraw(); }}, "Stop"));
}
/** The first page was left: from now on the new version waits until it is asked for. */
export function leave() { asked = false; }

/** The program ends and opens again, with the other version. */
async function reopen(u, redraw, body = {open: true}) {
  try { await post("/api/update", body); } catch (e) { toast(e.message); return redraw(); }
  pc.updating = true;                                            // the server goes away for a moment, and that is not a problem
  const root = document.querySelector("#page"), wait = ms => new Promise(r => setTimeout(r, ms)), to = body.back ? u.before : u.new.version;
  fill(root, el(".empty.updating", {}, el("h1", {}, `Opening Keepers ${to}`), el(".meter.go", {role: "progressbar", "aria-label": "Opening"}, el("i", {style: {width: "100%"}})), el("p.dim", {}, "Your scans and decisions stay.")));
  for (let n = 0; n < 200; n++, await wait(400)) {
    let there = null;
    try { there = await get("/api/ping"); } catch { /* it is between the two versions */ }
    if (there && there.build !== u.build) {
      localStorage.setItem("update.done", JSON.stringify(to));
      return location.replace("/");
    }
  }
  fill(root, el(".empty", {}, el("h1", {}, "Keepers is closed"), el("p", {}, "Open it again with its icon. Your scans and decisions are safe.")));
}

/** The line at the bottom of the first page: which version this is. */
export function about(u, redraw) {
  if (!u.build) return [];
  return [el("span", {}, `Keepers ${u.build}`), el("button.link", {onclick: () => settings(u, redraw)}, "Updates")];
}
async function look() {
  try {
    const now = await post("/api/update", {look: true});
    if (now.new) localStorage.removeItem("update.later");
    toast(now.new ? `Keepers ${now.new.version} is available.` : now.error || (now.looking ? "GitHub does not answer. Try again later." : "You have the newest version."));
    return now;
  } catch (e) { toast(e.message); }
}
async function settings(u, redraw) {
  const on = el("input", {type: "checkbox", checked: u.on});
  const v = await dialog({title: "Updates", body: [el("p", {}, `This is Keepers ${u.build}.`),
    el("label.bin", {}, on, el("span", {}, el("strong", {}, "Look for new versions"), el("small", {}, "Once a day, Keepers reads a small file from its page on GitHub. Nothing about you or your photos is sent. A new version is installed only when you say so."))),
    u.before && !u.doing ? el("p.dim", {}, `If something in this version does not work for you, you can go back to ${u.before}. Your scans and decisions stay. If a part of it is not here any more, it is downloaded again.`) : null].filter(Boolean),
    buttons: [...(u.before && !u.doing ? [{text: `Go back to ${u.before}`, value: "back"}] : []), {text: "Look now", value: "look"}, {text: "Save", kind: "main", value: "save"}]});
  if (!v) return;
  if (v === "back") return reopen(u, redraw, {back: true});
  try {
    if (on.checked !== u.on) await post("/api/update", {on: on.checked});
  } catch (e) { toast(e.message); }
  if (v === "look") await look();
  redraw();
}

/** After an update, once. */
export function welcome(u) {
  const v = stored("update.done");
  if (!v) return;
  localStorage.removeItem("update.done");
  if (v === u.build) toast(`This is Keepers ${v}.`);
}
