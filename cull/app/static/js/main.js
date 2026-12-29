// The frame of the program: which page is shown, the bar at the top, and whether the server is still there.
import {$, alarm, dialog, el, get, icon, pc, shell} from "./ui.js";
import {forget, load, project} from "./store.js";
import home from "./home.js";
import scan from "./scan.js";
import library from "./library.js";
import review from "./review.js";
import finish from "./finish.js";

const PAGES = {scan, library, review, finish}, TABS = [["library", "Library"], ["review", "Review"], ["finish", "Finish"]];
let close = null, turn = 0;
export const go = (...parts) => { location.hash = "/" + parts.join("/"); };

async function show() {
  const [page, id, ...rest] = location.hash.replace(/^#\/?/, "").split("/").map(decodeURIComponent), mine = ++turn;
  if (close?.moved && close.page === page && close.id === id && close.moved(rest)) return;      // the page itself knows the way
  close?.end?.(); close = null;
  const root = $("#page"), work = PAGES[page];
  root.className = page || "home"; root.replaceChildren();
  try {
    if (!work) { forget(); bar(); close = await home(root); return; }
    if (page !== "scan") {
      const state = project?.id === id ? null : await get(`/api/scan/${id}`);
      if (state && !state.ready) return go("scan", id);
      root.append(el("p.loading", {}, "Loading photos…"));
      await load(id);
      if (mine !== turn) return;
      root.replaceChildren();
    }
    bar(page, id);
    const made = await work(root, id, rest);
    if (mine !== turn) made?.end?.(); else close = {...made, page, id};
  } catch (e) {
    if (mine === turn) root.replaceChildren(el(".empty", {}, el("h1", {}, "This page could not be opened"), el("p", {}, e.message), el("button.main", {onclick: () => go("")}, "All folders")));
  }
}
function bar(page, id) {
  const on = page && page !== "scan";
  $("#where").textContent = on ? project.title : ""; $("#where").title = on ? project.source : "";
  $("#tabs").replaceChildren(...(on ? TABS.map(([p, text]) => el("a", {href: `#/${p}/${id}`, "aria-current": p === page ? "page" : null}, text)) : []));
  $("#help").hidden = !on || page === "finish";
  if (!on) $("#saved").textContent = "";
  document.title = on ? `${project.title} – Keepers` : "Keepers";
}

const SHORTCUTS = [["Decide", [["P", "Keep the photo"], ["X", "Reject the photo"], ["Space", "Switch between keep and reject"], ["U", "Go back to the software's choice"], ["1 – 5", "Give stars to a kept photo. 0 removes them"], ["Ctrl + Z", "Undo the last decision"], ["← →", "Previous or next photo"]]],
  ["Library", [["Enter", "Open the photo in its scene"], ["↑ ↓", "Move between rows"]]],
  ["Review", [["Enter", "Approve the scene and go to the next one"], ["PgUp, PgDn", "Previous or next scene, without approving"], ["Z", "Zoom. Double-click and the mouse wheel do this too"], ["C", "Compare two photos side by side"], ["N", "Show all photos of the scene"], ["E", "Show one photo"], ["D", "Show what was detected"], ["F", "Show the focus points"], ["I", "Show or hide the details panel"], ["G", "Back to the library"]]]];
function help() {
  dialog({title: "Keyboard shortcuts", wide: true, body: [el(".shortcuts", {}, SHORTCUTS.map(([name, keys]) => el("section", {}, el("h3", {}, name), el("dl", {}, keys.flatMap(([k, t]) => [el("dt", {}, el("kbd", {}, pc.mac ? k.replace("Ctrl", "⌘") : k)), el("dd", {}, t)])))))], buttons: [{text: "Close", kind: "main", value: true}]});
}

let version = 0;
async function ping() {
  if (pc.updating) return;
  try {
    const r = await get("/api/ping");
    pc.mac = r.mac; pc.bin = r.bin; pc.example = r.example;
    if (version && r.version !== version && !project?.queue?.length) location.reload();
    if (!version) version = r.version;
    if ($("#alarm").dataset.gone) { delete $("#alarm").dataset.gone; alarm(""); }
  } catch {
    if (pc.updating) return;
    if (shell && $("#alarm").dataset.gone) shell.postMessage({what: "start"});      // the program for the Mac starts it again by itself
    $("#alarm").dataset.gone = "1"; alarm(shell ? "Keepers is starting again. Your saved decisions are safe." : `Keepers is closed. Open it again with its icon${pc.mac ? "" : " on the desktop"}. Your saved decisions are safe.`);
  }
}
$("#help").append(icon("help", 18)); $("#help").onclick = help;
addEventListener("keydown", e => { if (e.key === "?" && !e.target.matches("input") && !$("dialog") && !$("#help").hidden) help(); });
addEventListener("hashchange", show);
ping().then(show); setInterval(ping, 10000);
