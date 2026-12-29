// New versions: the line on the first page that offers one, what is new in it, and the page that waits while it is installed.
import {bytes, dialog, el, fill, get, icon, pc, post, toast} from "./ui.js";

const DAYS = 7 * 24 * 3600e3;
const stored = k => { try { return JSON.parse(localStorage.getItem(k)); } catch { return null; } };

/** What is shown above the folders: a new version, one that did not open, or nothing. */
export function offer(u, redraw) {
  if (u.failed) return el(".notice.call", {}, icon("warn", 20), el("span", {}, `Keepers ${u.failed} did not open on this computer, so you are back in ${u.build}. Your scans and decisions are safe.`));
  const n = u.new, put = stored("update.later");
  if (!n || put?.version === n.version && Date.now() - put.at < DAYS) return null;
  const about = async () => { if (await news(n)) install(u, redraw); };
  return el(".notice.fresh", {}, icon("fresh", 20), el("span", {}, el("strong", {}, `Keepers ${n.version} is ready`), n.installer ? ". It needs a new installation" : `. ${bytes(n.size)}, and your scans and decisions stay`),
    n.news.length ? el("button.link", {onclick: about}, "What’s new") : null,
    el("button", {onclick: () => { localStorage.setItem("update.later", JSON.stringify({version: n.version, at: Date.now()})); redraw(); }}, "Later"),
    el("button.main", {onclick: () => install(u, redraw)}, n.installer ? "Open the download page" : "Update"));
}
const news = n => dialog({title: `What’s new in Keepers ${n.version}`, wide: true, body: [n.date ? el("p.dim", {}, n.date) : null, el("ul.news", {}, n.news.map(t => el("li", {}, t)))].filter(Boolean),
  buttons: [{text: "Close", value: null}, {text: n.installer ? "Open the download page" : "Update", kind: "main", value: true}]});

async function install(u, redraw) {
  try { await post("/api/update", u.new.installer ? {page: true} : {go: true}); } catch (e) { return toast(e.message); }
  if (u.new.installer) return;
  pc.updating = true;                                            // the server goes away for a moment, and that is not a problem
  const bar = el("i"), line = el("p.dim", {}, "Downloading"), root = document.querySelector("#page"), wait = ms => new Promise(r => setTimeout(r, ms));
  fill(root, el(".empty.updating", {}, el("h1", {}, `Updating to Keepers ${u.new.version}`), el(".meter.go", {role: "progressbar", "aria-label": "Update"}, bar), line, el("p.dim", {}, "Keepers opens again by itself. Your scans and decisions stay.")));
  for (let quiet = 0; quiet < 150; await wait(400)) {
    let now = null, there = null;
    try { now = await get("/api/update"); } catch { try { there = await get("/api/ping"); } catch { /* it is between the two versions */ } }
    if (there && there.build !== u.build || now && now.build !== u.build) {
      localStorage.setItem("update.done", JSON.stringify(u.new.version));
      return location.replace("/");
    }
    if (now?.error && now.share === null) { pc.updating = false; toast(now.error); return redraw(true); }
    if (now) { bar.style.width = `${100 * (now.share ?? 1)}%`; line.textContent = now.share < 1 ? "Downloading" : "Opening the new version"; quiet = 0; } else { bar.style.width = "100%"; line.textContent = "Opening the new version"; quiet++; }
  }
  fill(root, el(".empty", {}, el("h1", {}, "Keepers is closed"), el("p", {}, "Open it again with its icon. Your scans and decisions are safe.")));
}

/** The line at the bottom of the first page: which version this is. */
export function about(u, redraw) {
  if (!u.build) return [];
  return [el("span", {}, `Keepers ${u.build}`), el("button.link", {onclick: () => settings(u, redraw)}, "Updates")];
}
async function settings(u, redraw) {
  const on = el("input", {type: "checkbox", checked: u.on});
  const v = await dialog({title: "Updates", body: [el("p", {}, `This is Keepers ${u.build}.`),
    el("label.bin", {}, on, el("span", {}, el("strong", {}, "Look for new versions"), el("small", {}, "Once a day, Keepers reads a small file from its page on GitHub. Nothing about you or your photos is sent. A new version is installed only when you say so.")))],
    buttons: [{text: "Look now", value: "look"}, {text: "Save", kind: "main", value: "save"}]});
  if (!v) return;
  try {
    if (on.checked !== u.on) await post("/api/update", {on: on.checked});
    if (v === "look") {
      const now = await post("/api/update", {look: true});
      if (now.new) localStorage.removeItem("update.later");
      toast(now.new ? `Keepers ${now.new.version} is ready.` : now.error || (now.looking ? "GitHub does not answer. Try again later." : "You have the newest version."));
    }
  } catch (e) { toast(e.message); }
  redraw();
}

/** After an update, once. */
export function welcome(u) {
  const v = stored("update.done");
  if (!v) return;
  localStorage.removeItem("update.done");
  if (v === u.build) toast(`Keepers was updated to ${v}.`);
}
