// The first page: the folders that were scanned, and opening another one.
import {ask, count, dialog, el, fill, get, icon, lasts, num, pc, post, span, toast} from "./ui.js";
import {go} from "./main.js";
import {about, offer, welcome} from "./update.js";

async function open(path) {
  try {
    const r = await post("/api/open", {path}), s = await get(`/api/scan/${r.id}`);
    if (s.ready && r.new && await dialog({title: `${count(r.new, "new photo")} in this folder`, body: [el("p", {}, `This folder was scanned before. Since then, ${r.new === 1 ? "a photo was" : "photos were"} added. A new scan reads only what is new, and keeps your decisions.`)], buttons: [{text: "Open without them", value: null}, {text: "Scan the new photos", kind: "main", value: true}]})) return again(r.id);
    go(s.ready ? "library" : "scan", r.id);
  } catch (e) { toast(e.message); }
}
async function again(id) { await post(`/api/scan/${id}`, {go: true}); go("scan", id); }
async function choose(button) {
  button.disabled = true;
  try { const path = await ask("Choose a folder of photos"); if (path) await open(path); }
  catch (e) { toast(e.message); }
  button.disabled = false;
}

const STATE = {
  waiting: () => "Waiting for another scan to end", stopped: s => `Scan stopped${s.photos ? `. ${count(s.photos, "photo")} found so far` : ""}`, failed: () => "The scan stopped because of a problem", new: () => "Not scanned yet",
  scanning: s => `Scanning, ${Math.round(100 * s.share)}%${s.left ? `. About ${lasts(s.left)} left` : ""}`,
};
function card(p, again) {
  const s = p.scan, ready = p.photos && s.state === "ready", to = () => go(ready ? "library" : "scan", p.id);
  const cover = el(".cover", {}, ready ? p.cover.map(n => el("img", {src: `/img/${p.id}/thumb/${n}.jpg`, alt: "", loading: "lazy"})) : icon("folder", 40));
  const more = el("button.plain.more", {title: "Rename or remove from the list", "aria-label": `More about ${p.title}`, onclick: e => { e.stopPropagation(); options(p, again); }}, icon("more", 18));
  const body = el(".about", {}, el("h2", {}, p.title), el("p.path", {title: p.source}, p.source));
  if (ready) {
    const all = p.done === p.scenes;
    body.append(el("p", {}, `${count(p.photos, "photo")} · ${span(p.first, p.last)}`),
      el("p", {}, el("span.dot.keep"), `${num(p.kept)} kept`, el("span.dot.out"), `${num(p.photos - p.kept)} rejected`),
      el(".meter", {role: "img", "aria-label": `${p.done} of ${p.scenes} scenes reviewed`}, el("i", {style: {width: `${100 * p.done / Math.max(1, p.scenes)}%`}})),
      el("p.dim", {}, p.finished ? "Finished" : all ? "All scenes reviewed" : `${num(p.done)} of ${count(p.scenes, "scene")} reviewed`, p.online ? null : " · Folder not connected"));
  } else {
    body.append(el("p", {}, STATE[s.state](s)));
    if (s.state === "scanning") body.append(el(".meter.go", {}, el("i", {style: {width: `${100 * s.share}%`}})));
    if (!p.online) body.append(el("p.dim", {}, "Folder not connected"));
  }
  if (p.unread?.length) body.append(el("p.dim", {title: p.unread.slice(0, 20).join("\n")}, `${count(p.unread.length, "file")} could not be read and ${p.unread.length === 1 ? "is" : "are"} left alone`));
  const c = el("article.folder", {}, el("button.cardlink", {onclick: to, "aria-label": `Open ${p.title}`}), cover, body, more);
  return c;
}
async function options(p, redraw) {
  const name = el("input", {value: p.title, maxLength: 80, "aria-label": "Name"}), later = el("input", {type: "checkbox", checked: p.later});
  const many = el("select", {"aria-label": "Landscape photos to keep"}, [["fewer", "Fewer"], ["standard", "Standard"], ["more", "More"]].map(([v, t]) => el("option", {value: v, selected: v === p.landscapes}, t)));
  const v = await dialog({title: "Folder options", body: [el("label.field", {}, "Name in Keepers", name),
    el("label.field", {}, "Landscapes", el("div", {}, many, el("small.dim", {}, "How many photos to keep of each landscape. Of 16 photos of one place, about 3, 5 or 8. Buildings, people and birds are not affected."))),
    el("label.bin", {}, later, el("span", {}, el("strong", {}, "Prefer later shots"), el("small", {}, "For photographers who repeat a photo until it is right: among photos that are about as good, the last one is kept. Folders that you open from now on start the same way."))),
    el("p.dim", {}, "“Remove from list” does not touch your photos. If you open the same folder again, its scan and your decisions are still here.")],
    buttons: [{text: "Remove from list", value: "hide"}, ...(p.scan.state === "ready" ? [{text: "Scan again", value: "scan", disabled: !p.online}] : []), {text: "Save", kind: "main", value: "name"}]});
  if (!v) return;
  if (v === "scan") return again(p.id).catch(e => toast(e.message));
  try { const r = await post(`/api/title/${p.id}`, v === "hide" ? {hidden: true} : {title: name.value, later: later.checked, landscapes: many.value}); if (r.again) go("scan", p.id); else redraw(); } catch (e) { toast(e.message); }
}

export default async function home(root) {
  const list = el(".folders"), cards = el(".cards"), foot = el("footer.foot"), path = el("input", {placeholder: "Or paste the path of a folder", "aria-label": "Path of a folder", spellcheck: false});
  const main = el("button.main.large", {}, icon("folder", 18), "Choose a folder");
  main.onclick = () => choose(main);
  path.onkeydown = e => { if (e.key === "Enter" && path.value.trim()) open(path.value); };
  root.append(el(".wrap", {}, el("section.start", {}, el("div", {}, el("h1", {}, "Choose the best photos of every scene"), el("p", {}, "Keepers scans a folder, picks the keepers, and shows you why. Scanning only reads your photos. Nothing is moved or deleted until you confirm it on the Finish page.")),
    el(".open", {}, main, path)), cards, list, foot));
  let live = true, timer = 0, met = false;
  async function draw() {
    let h;
    clearTimeout(timer);
    try { h = await get("/api/home"); } catch { timer = setTimeout(draw, 3000); return; }
    if (!live || pc.updating) return;
    if (!met) { met = true; welcome(h.update); }
    const fresh = offer(h.update, again => again ? location.reload() : draw());
    fill(foot, about(h.update, draw));
    cards.replaceChildren(...(fresh ? [fresh] : []), ...h.cards.map(c => el(".notice", {}, icon("card", 20), el("span", {}, `There is a memory card with photos in the computer: ${c.drive}`), el("button", {onclick: () => open(c.path)}, "Scan this card"))));
    list.replaceChildren(...(h.projects.length ? h.projects.map(p => card(p, draw)) : [el("p.dim", {}, "The folders that you scan appear here.")]));
    timer = setTimeout(draw, h.update.looking || h.projects.some(p => ["scanning", "waiting"].includes(p.scan.state)) ? 2000 : 15000);
  }
  await draw();
  return {end() { live = false; clearTimeout(timer); }};
}
