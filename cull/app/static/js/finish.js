// The last page: what to do with the kept photos and with the rejected ones, an exact summary, and only then doing it.
import {$, ask, bytes, choice, count, dialog, el, fill, get, icon, lasts, num, pc, post, toast} from "./ui.js";
import {asks, load, project} from "./store.js";
import {go} from "./main.js";

const files = n => count(n, "file");
const BIN = {
  recycle: [() => pc.bin, () => `You can restore them from the ${pc.bin} until you empty it. The space is freed only then.`],
  folder: [() => "A separate folder", f => `They are moved to ${f.aside}. Nothing is deleted.`],
  delete: [() => "Delete for good", () => "They cannot be restored. Choose this only if you have another copy, or are sure."],
};
const ARRANGE = [["flat", "One folder"], ["date", "By date"], ["scene", "By scene"], ["date-scene", "By date, then scene"]];

export default async function finish(root, id) {
  const key = `finish:${id}`, wrap = el(".wrap.finish"), left = el(".options"), right = el("aside.summary");
  let f = await get(`/api/finish/${id}`), plan = null, turn = 0, live = true, timer = 0;
  const o = Object.assign({kept: {jpg: "save", raw: "save"}, rejected: {jpg: "remove", raw: "remove"}, how: "copy", arrange: "date", stars: true, labels: false, joined: true, bin: f.bin?.ok ? "recycle" : "folder", to: ""}, JSON.parse(localStorage.getItem(key) || "{}"));
  if (o.bin === "recycle" && !f.bin?.ok) o.bin = "folder";
  if (o.bin === "delete") o.bin = f.bin?.ok ? "recycle" : "folder";       // never by itself, only when it is chosen now
  root.append(wrap);

  const has = Object.keys(f.kinds), label = k => k === "raw" ? `${f.kinds[k].names.join(", ")} (raw)` : "JPG";
  const change = () => { localStorage.setItem(key, JSON.stringify(o)); draw(); };
  const table = (side, options) => el(".formats", {}, has.map(k => { const [n, size] = f.kinds[k][side]; return el(".format", {}, el("strong", {}, label(k)), el("span.dim", {}, n ? `${files(n)}, ${bytes(size)}` : "none"), choice(`${label(k)} files of ${side} photos`, options, o[side][k], v => { o[side][k] = v; change(); })); }));
  const field = (text, ...kids) => el(".field", {}, el("span", {}, text), el("div", {}, ...kids));
  const tick = (key, text) => { const i = el("input", {type: "checkbox", checked: o[key], onchange: () => { o[key] = i.checked; change(); }}); return el("label.tick", {}, i, el("span", {}, text)); };

  function draw() {
    const scenes = asks(), done = scenes.filter(s => s.done).length, calls = scenes.filter(s => s.unsure && !s.done).length, kept = project.photos.filter(p => p.keep && !p.gone).length, out = project.photos.filter(p => !p.keep && !p.gone).length;
    const size = side => bytes(has.reduce((t, k) => t + f.kinds[k][side][1], 0) || 0), saves = has.some(k => o.kept[k] === "save"), removes = has.some(k => o.rejected[k] === "remove" || o.kept[k] === "remove");
    const path = el("input", {value: o.to, placeholder: `For example ${pc.example}`, "aria-label": "Folder for the kept photos", spellcheck: false, onchange: () => { o.to = path.value.trim(); change(); }});
    const browse = el("button", {onclick: async () => { browse.disabled = true; try { const to = await ask("Choose a folder for the kept photos"); if (to) { o.to = to; change(); } } catch (e) { toast(e.message); } browse.disabled = false; }}, "Browse…");
    fill(left, 
      el("section.card", {}, el("h2", {}, "Your selection"), el(".tiles", {}, el(".tile.keep", {}, el("strong", {}, num(kept)), el("span", {}, "photos kept"), el("em", {}, size("kept"))), el(".tile.out", {}, el("strong", {}, num(out)), el("span", {}, "photos rejected"), el("em", {}, size("rejected"))), el(".tile", {}, el("strong", {}, `${num(done)} of ${num(scenes.length)}`), el("span", {}, "scenes reviewed"))),
        done < scenes.length ? el(".notice.call", {}, icon("warn", 18), el("span", {}, `${count(scenes.length - done, "scene")} ${scenes.length - done === 1 ? "is" : "are"} not reviewed${calls ? `, and ${calls === scenes.length - done ? "all" : num(calls)} of them ${calls === 1 ? "is a close call" : "are close calls"}` : ""}. The software's choice is used there.`), el("button", {onclick: () => { localStorage.setItem("order", "calls"); go("review", id); }}, "Review them")) : null),
      el("section.card", {}, el("h2", {}, "Kept photos"), table("kept", [["save", "Save to a folder"], ["leave", "Leave where they are"], ["remove", "Remove"]]),
        saves ? el(".fields", {}, field("Folder", el(".path", {}, path, browse)),
          field("Method", choice("Method", [["copy", "Copy", "The originals stay where they are"], ["move", "Move", "The originals leave the scanned folder"]], o.how, v => { o.how = v; change(); }), el("p.dim", {}, o.how === "copy" ? "The originals of the kept photos also stay in the scanned folder." : "The kept photos leave the scanned folder.")),
          field("Organise", choice("Organise", ARRANGE, o.arrange, v => { o.arrange = v; change(); }), el("p.dim", {id: "example"}, " ")),
          field("Also save", f.joined.length ? tick("joined", `The ${count(f.joined.length, "merged picture", "merged pictures")} (HDR, panorama, focus stack) that Keepers made`) : null, f.kinds.raw ? tick("stars", "Star ratings that Lightroom can read, in a small XMP file next to each raw file") : null)) : null),
      el("section.card", {}, el("h2", {}, "Rejected photos"), table("rejected", [["remove", "Remove"], ["leave", "Leave where they are"]]),
        removes ? el(".bins", {role: "radiogroup", "aria-label": "Where removed files go"}, el("h3", {}, "Where removed files go"), Object.entries(BIN).map(([v, [title, text]]) => {
          const off = v === "recycle" && !f.bin?.ok, i = el("input", {type: "radio", name: "bin", checked: o.bin === v, disabled: off, onchange: () => { o.bin = v; change(); }});
          return el(`label.bin${off ? ".off" : ""}`, {}, i, el("span", {}, el("strong", {}, title()), el("small", {}, off ? f.bin?.why || "The folder is not connected." : text(f))));
        })) : null),
      f.kinds.raw ? el("section.card", {}, el("h2", {}, "Lightroom"), tick("labels", "Write colour labels and keywords next to the raw files"),
        el("p.dim", {}, "Green for kept photos, yellow for close calls that you did not review, red for rejected photos, with the scene number as a keyword. This adds small XMP files, also in the scanned folder when raw files stay there. An XMP file that already exists is not changed.")) : null);
    ask();
  }

  // ---------- the summary: the server says exactly what would happen
  function ask() {
    const mine = ++turn; plan = null;
    $(".start", right)?.setAttribute("disabled", "");
    clearTimeout(timer); timer = setTimeout(async () => {
      let p, wrong = null;
      try { p = await post(`/api/plan/${id}`, o); } catch (e) { wrong = e.message; }
      if (mine !== turn || !live) return;
      plan = p; tell(wrong);
      const x = $("#example"); if (x) x.textContent = p?.sum.example ? `For example: ${p.sum.to}${pc.mac ? "/" : "\\"}${p.sum.example}` : "";
    }, 150);
  }
  /** What will happen, in sentences. */
  function lines(s) {
    const out = [], where = {recycle: `to the ${pc.bin}`, folder: `to ${s.aside}`}[s.bin];
    if (s.save.files) out.push(["keep", `${s.how === "copy" ? "Copy" : "Move"} ${files(s.save.files)} (${bytes(s.save.size)}) of ${count(s.saved, "kept photo")} to ${s.to}`]);
    if (s.joined) out.push(["keep", `Copy ${count(s.joined, "merged picture")} to ${s.to}`]);
    if (s.stars) out.push(["keep", `Write ${count(s.stars, "XMP file")} for Lightroom next to the kept raw files`]);
    if (s.labels) out.push(["keep", `Write ${count(s.labels, "XMP file")} for Lightroom next to raw files that are not saved elsewhere`]);
    if (s.remove.files) out.push(["out", `${where ? "Move" : "Delete"} ${files(s.remove.files)} (${bytes(s.remove.size)}) of ${[s.removed ? count(s.removed, "rejected photo") : null, s.kept_removed ? count(s.kept_removed, "kept photo") : null].filter(Boolean).join(" and ")} ${where || "for good"}`]);
    return out;
  }
  const said = s => el("ol.do", {}, lines(s).map(([kind, text]) => el(`li.${kind}`, {}, text)));
  function tell(wrong) {
    const s = plan?.sum, any = s && (s.save.files || s.remove.files || s.joined || s.labels);
    fill(right, el("h2", {}, "What will happen"),
      wrong && !o.to && has.some(k => o.kept[k] === "save") ? el("p", {}, "First choose the folder for the kept photos.") : wrong ? el(".problem", {}, icon("warn", 18), el("span", {}, wrong)) : any ? said(s) : el("p", {}, "Nothing, with these options."),
      s?.only ? el("p.dim", {}, `${count(s.only, "kept photo")} would lose ${s.only === 1 ? "its" : "their"} only file, so ${s.only === 1 ? "that file is" : "those files are"} ${s.save.files ? "saved" : "left in place"} instead.`) : null,
      s?.lost ? el("p.dim", {}, `${count(s.lost, "photo")} ${s.lost === 1 ? "is" : "are"} no longer in the scanned folder.`) : null,
      s?.strange ? el("p.dim", {}, `${files(s.strange)} in the folder ${s.strange === 1 ? "is" : "are"} not the same as when it was scanned. ${s.strange === 1 ? "It is" : "They are"} left alone.`) : null,
      any && s.save.files && s.remove.files ? el("p.dim", {}, "Saving comes first. Files are removed only after every copy was checked against its original.") : null,
      el("p.dim", {}, `Scanned folder: ${f.source}. Videos and other files in it are not touched.`),
      el("button.main.large.start", {disabled: !any, onclick: confirm}, "Continue…"), runs());
  }
  function runs() {
    if (!f.runs.length) return null;
    const r = f.runs.at(-1), d = new Date(r.at);
    return el(".last", {}, el("h3", {}, "Last time"), el("p", {}, `${d.toLocaleDateString("en-GB", {day: "numeric", month: "short", year: "numeric"})}, ${d.toLocaleTimeString("en-GB", {hour: "2-digit", minute: "2-digit"})}: ${did(r)}`), links(r));
  }
  const did = r => [r.copied ? `${files(r.copied)} copied` : null, r.moved ? `${files(r.moved)} moved` : null, r.removed ? `${files(r.removed)} ${{recycle: `moved to the ${pc.bin}`, folder: "moved to the Rejected folder", delete: "deleted"}[r.bin]}` : null].filter(Boolean).join(", ") || "nothing was changed";
  const show = what => post(`/api/show/${id}`, {what}).catch(e => toast(e.message));
  const links = r => el(".row", {}, r.to && (r.copied || r.moved) ? el("button", {onclick: () => show("saved")}, icon("open", 15), "Open the saved photos") : null, r.bin === "folder" && r.removed ? el("button", {onclick: () => show("aside")}, icon("open", 15), "Open the rejected photos") : null, el("button", {onclick: () => show("log")}, "Open the list of files"));

  async function confirm() {
    const s = plan.sum, token = plan.token, hard = s.bin === "delete" && s.remove.files, word = el("input", {"aria-label": "Type DELETE", autocomplete: "off", spellcheck: false});
    const body = [said(s)];
    if (s.remove.files) body.push(el("p", {}, `Files are removed from ${f.source}. Keepers cannot know whether you have another copy of these photos.`));
    if (hard) { body.push(el("label.field.word", {}, el("span", {}, "Deleted files cannot be restored. Type DELETE to confirm"), word)); word.oninput = () => { $("#go").disabled = word.value !== "DELETE"; }; }
    const yes = await dialog({title: hard ? "Delete the rejected photos for good?" : "Start now?", wide: true, body, buttons: [{text: "Cancel", value: null}, {text: hard ? "Delete for good" : "Start", kind: hard ? "danger" : "main", value: true, id: "go", disabled: !!hard}]});
    if (!yes) return;
    try { follow(await post(`/api/finish/${id}`, {options: o, token, word: word.value})); } catch (e) { toast(e.message); ask(); }
  }

  // ---------- while it works, and when it is over
  async function follow(now) {
    if (!live) return;
    const phase = {copying: "Copying and checking", moving: "Moving", removing: "Removing the rejected photos", labelling: "Writing files for Lightroom"}[now.phase] || "Starting", left = now.share > .05 ? now.seconds * (1 - now.share) / now.share : null;
    if (now.over) return over(now);
    fill(wrap, el("section.card.narrow", {}, el("h1", {}, phase), el(".progress", {}, el(".line", {}, el("strong", {}, `${num(now.files)} of ${files(now.of)}`), el("span", {}, `${Math.round(100 * now.share)}%`)), el(".meter.go", {role: "progressbar", "aria-valuenow": Math.round(100 * now.share), "aria-label": phase}, el("i", {style: {width: `${100 * now.share}%`}})), el("p.dim", {}, left ? `About ${lasts(left)} left` : "")),
      el("p.dim", {}, "Do not disconnect the drives. If you stop, what was already done stays done, and you can go on later."), el(".actions", {}, el("button", {disabled: now.stopped, onclick: () => post(`/api/finish/${id}`, {stop: true}).catch(e => toast(e.message))}, now.stopped ? "Stopping…" : "Stop"))));
    timer = setTimeout(async () => { try { now = (await get(`/api/finish/${id}?now`)).now || now; } catch { /* the bar at the top says it */ } follow(now); }, 700);
  }
  async function over(now) {
    await load(id, true); f = await get(`/api/finish/${id}`);
    if (!live) return;
    const r = f.runs.at(-1), bad = now.error || now.stopped;
    fill(wrap, el("section.card.narrow", {}, el("h1", {}, now.error ? "Stopped because of a problem" : now.stopped ? "Stopped" : "Done"), now.error ? el(".problem", {}, icon("warn", 18), el("span", {}, now.error)) : null, r ? el("p", {}, `${bad ? "Until then: " : ""}${did(r)}.`) : null, r?.to && !bad ? el("p.path", {}, r.to) : null,
      bad ? el("p", {}, "Every file is either in its old place or in its new one. You can start again, and it goes on with the files that are left.") : null, r ? links(r) : null, el(".actions", {}, el("button", {onclick: () => { fill(wrap, left, right); draw(); }}, "Back to the options"), el("button.main", {onclick: () => go("")}, "All folders"))));
  }

  if (f.now && !f.now.over) follow(f.now);
  else if (!f.online) fill(wrap, el("section.card.narrow", {}, el("h1", {}, "The folder of the photos is not connected"), el("p", {}, `Connect the drive or the memory card with ${f.source} to finish. Your decisions are saved.`), el(".actions", {}, el("button.main", {onclick: () => go("library", id)}, "Back to the library"))));
  else { wrap.append(left, right); draw(); }
  return {end() { live = false; clearTimeout(timer); }};
}
