// One scene at a time: its photos in a strip at the bottom, one of them large with its close-ups, and everything about it at the side.
import {$, choice, clock, count, day, el, icon, num, toast} from "./ui.js";
import {ORDERS, approve, decide, details, kept, onchange, project, undo} from "./store.js";
import {go} from "./main.js";
import {Viewer, closeup, fetched, mergedUrl, url} from "./viewer.js";
import {cell, paint} from "./library.js";
import {reason, rival} from "./words.js";
import inspector from "./inspector.js";

const keepIn = (k, v) => localStorage.setItem(k, v), saved = k => localStorage.getItem(k);

export default async function review(root, id, [first, photo]) {
  const c = project;
  let order = ORDERS[saved("order")] ? saved("order") : "calls", list = [], at = 0, scene = null, now = null, other = null, merged = null;
  let mode = "one", boxes = false, points = saved("points") === "1", pointed = null, view = {zoom: 0, x: .5, y: .5}, viewers = [], turn = 0;

  const stage = el(".stage"), strip = el(".strip", {"aria-label": "Photos of this scene"}), panel = el("aside.panel", {"aria-label": "Details"}), look = inspector(panel, {compare: n => compare(n), mark: m => { pointed = m; marks(); }});
  const name = el(".scenename"), done = el(".approve"), tools = el(".tools");
  const select = el("select", {"aria-label": "Which scenes to go through", onchange: () => { order = select.value; keepIn("order", order); select.blur(); list = ORDERS[order][1](); if (list.length) open(list[0]); else { toast("There are no such scenes."); start(scene); } }}, Object.entries(ORDERS).map(([k, [text]]) => el("option", {value: k}, text)));
  const back = el("button.plain", {title: "Previous scene (Page Up)", "aria-label": "Previous scene", onclick: () => move(-1)}, icon("left")), next = el("button.plain", {title: "Next scene (Page Down)", "aria-label": "Next scene", onclick: () => move(1)}, icon("right")), place = el("span.place");
  root.append(el(".bar", {}, el(".steps", {}, back, place, next), select, name, tools, done), el(".body", {}, el("section.main", {}, stage, strip), panel));
  root.classList.toggle("nopanel", saved("panel") === "0");

  const of = p => ({key: p.name, w: p.w, h: p.h, view: url(id, "view", p.name), full: url(id, "full", p.name)});
  const P = n => c.photo.get(n);

  // ---------- scenes
  function start(s) {
    list = ORDERS[order][1]();
    if (s && !list.includes(s)) { list = ORDERS.all[1](); order = "all"; }
    select.value = order;
    if (s) open(s, photo);
    else if (list.length) open(list[0]);
    else finished();
  }
  function finished() {
    scene = null; root.classList.add("ended");
    const left = ORDERS.open[1]().length;
    root.append(el(".empty", {}, el("h1", {}, left ? "This list is done" : "Every scene is reviewed"), el("p", {}, left ? `${count(left, "scene")} ${left > 1 ? "are" : "is"} still not reviewed. You can go on with them, or finish now: the software's choice is used there.` : "Go to the Finish page to save the kept photos and remove the rejected ones."),
      el(".actions", {}, left ? el("button", {onclick: () => { order = "calls"; again(); }}, "Go on reviewing") : el("button", {onclick: () => { order = "all"; again(); }}, "Look at all scenes"), el("button.main", {onclick: () => go("finish", id)}, "Go to Finish"))));
  }
  function again() { $(".empty", root)?.remove(); root.classList.remove("ended"); start(null); }

  function open(s, want = null) {
    if (scene === s && !want) return;
    scene = s; at = list.indexOf(s); other = null; view = {zoom: 0, x: .5, y: .5}; if (mode === "two") mode = "one";
    now = want && s.photos.includes(want) ? want : s.photos.find(n => P(n).keep && P(n).score === Math.max(...s.photos.filter(m => P(m).keep).map(m => P(m).score))) || s.photos[0];
    const joined = c.joined.filter(j => j.photos.some(n => s.photos.includes(n)));
    strip.replaceChildren(...s.photos.map(n => cell(P(n), {href: `#/review/${id}/${s.number}/${n}`, onclick: e => { e.preventDefault(); pick(n); }})),
      ...(joined.length ? [el(".joined", {}, el("span", {}, "Merged by Keepers"), joined.map(j => el("button", {title: j.name, onclick: () => showMerged(j)}, el("img", {src: mergedUrl(id, "view", j.name), alt: j.name, style: {"aspect-ratio": `${j.w} / ${j.h}`}}))))] : []));
    const mine = ++turn;
    details(s).then(() => { if (mine === turn) { side(); draw(); } }).catch(e => toast(e.message));
    header(); pick(now);
    const after = list[at + 1];
    if (after) setTimeout(() => { if (mine === turn) { details(after).catch(() => {}); for (const n of after.photos.slice(0, 3)) new Image().src = url(id, "view", n); } }, 600);
  }
  function move(by) {
    if (!scene) return;
    const to = list[at + by];
    if (to) location.hash = `/review/${id}/${to.number}`; else if (by > 0) finished(); else toast("This is the first scene of the list.");
  }
  function header() {
    const s = scene, a = P(s.photos[0]), z = P(s.photos.at(-1)), from = clock(a.time), to = clock(z.time);
    place.textContent = `${num(at + 1)} of ${num(list.length)}`; back.disabled = at <= 0; next.disabled = false;
    name.replaceChildren(el("strong", {}, `Scene ${s.number}`), el("span", {}, `${day(a.time)}, ${from === to ? from : `${from} – ${to}`}`), el("span", {}, `${num(kept(s))} of ${count(s.photos.length, "photo")} kept`), s.unsure && !s.done ? el("em.call", {}, "Close call") : "",
      ...s.again.filter(([n]) => c.scene.has(n)).slice(0, 3).map(([n, here, there], i) => el("a.again", {href: `#/review/${id}/${n}/${there}`, title: `This view was photographed again in Scene ${n}: compare ${here} with ${there}`}, i ? `${n}` : `Same view: Scene ${n}`)));
    done.replaceChildren(...(s.done ? [el("span.done", {}, icon("check", 14), "Reviewed"), el("button", {onclick: () => approve(scene, false), title: "Mark this scene as not reviewed. Your decisions stay."}, "Reopen"), el("button.main", {onclick: () => forward(), title: "Shortcut: Enter"}, "Next scene")] : [el("button.main", {onclick: () => forward(), title: "Confirm the decisions of this scene and go to the next one. Shortcut: Enter"}, icon("check", 15), "Approve and go on")]));
    tools.replaceChildren(choice("View", [["one", "Photo", "One photo with its close-ups (E)"], ["two", "Compare", "Two photos side by side (C)"], ["all", "All", "All photos of the scene (N)"]], mode, v => { if (v === "two") compare(); else setMode(v); }),
      el("button.toggle", {"aria-pressed": String(points), title: "Show where the camera focused (F)", onclick: () => toggle("points")}, icon("focus"), "Focus"), el("button.toggle", {"aria-pressed": String(boxes), title: "Show what the software detected (D)", onclick: () => toggle("boxes")}, icon("boxes"), "Detected"),
      el("button.toggle", {"aria-pressed": String(!root.classList.contains("nopanel")), title: "Show the details panel (I)", "aria-label": "Details panel", onclick: () => toggle("panel")}, icon("panel")));
  }
  function forward() {
    const s = scene;
    if (!s.done) approve(s);
    const to = list.slice(at + 1).find(x => !x.done) || (order === "done" || order === "all" || order === "changed" ? list[at + 1] : null) || list.find(x => !x.done && x !== s);
    if (to) location.hash = `/review/${id}/${to.number}`; else finished();
  }
  function toggle(what) {
    if (what === "points") { points = !points; keepIn("points", points ? "1" : "0"); } else if (what === "boxes") boxes = !boxes;
    else keepIn("panel", root.classList.toggle("nopanel") ? "0" : "1");
    header(); marks();
  }

  // ---------- photos
  function pick(n) {
    merged = null; now = n; c.current = n;
    if (mode === "two" && n === other) other = null;
    history.replaceState(null, "", `#/review/${id}/${scene.number}/${n}`);
    for (const x of strip.children) { x.classList.toggle("now", x.dataset.name === n); x.classList.toggle("other", mode === "two" && x.dataset.name === other); }
    const x = $(".now", strip); if (x) strip.scrollTo({left: x.offsetLeft - strip.clientWidth / 2 + x.offsetWidth / 2});
    side(); draw();
    const i = scene.photos.indexOf(n), mine = ++picks;
    setTimeout(() => { if (mine === picks) for (const m of [scene.photos[i + 1], scene.photos[i - 1]]) if (m) { fetched(url(id, "view", m)); if (mode !== "all") fetched(url(id, "full", m)); } }, 350);
  }
  let picks = 0;
  const side = () => { if (!merged) look.show(P(now)); };
  function showMerged(j) {
    merged = j; if (mode !== "one") mode = "one";
    for (const x of strip.children) x.classList.remove("now");
    look.merged(j); header(); draw();
  }
  function setMode(m) { mode = m; if (m !== "two") other = null; header(); if (merged && m !== "one") merged = null; pick(now); }
  function compare(n = null) {
    if (scene.photos.length < 2) return toast("This scene has only one photo.");
    mode = "two"; other = n || rival(P(now), P, scene.photos) || scene.photos.find(m => m !== now); header(); pick(now);
  }

  const words = {portrait: "Eyes"};
  function crops(p, v) {
    if (!p.d) return [];
    const o = of(p), go = square => () => v.goto(square);
    return [p.d.close ? closeup(o, p.d.close, words[p.type] || "Bird's head", go(p.d.close)) : null, p.d.aimed ? closeup(o, p.d.aimed, "Where the camera focused", go(p.d.aimed)) : null].filter(Boolean);
  }
  const drop = () => { for (const v of viewers) v.end(); viewers = []; };
  function draw() {
    if (!scene) return;
    stage.className = `stage ${mode}`;
    if (mode === "all") { drop(); return survey(); }
    const want = mode === "two" ? [other, now] : [now];
    if (viewers.length !== want.length || !stage.querySelector(".pane")) {
      drop();
      viewers = want.map(() => new Viewer({onview: v => { view = v; for (const w of viewers) if (w.view !== v) w.set(v); }}));
      stage.replaceChildren(...viewers.map(v => el(".pane", {}, el(".panehead"), v.root, el(".crops"))));
    }
    want.forEach((n, i) => {
      const v = viewers[i], pane = v.root.parentElement, p = P(n);
      v.view = {...view};
      if (merged) { v.show({key: merged.name, w: merged.w, h: merged.h, view: mergedUrl(id, "view", merged.name), full: mergedUrl(id, "full", merged.name)}); $(".crops", pane).replaceChildren(); pane.classList.add("bare"); return; }
      v.show(of(p)); v.place();
      const made = crops(p, v); $(".crops", pane).replaceChildren(...made); pane.classList.toggle("bare", !made.length && !!p.d);
      pane.classList.toggle("active", mode === "two" && i === 1);
    });
    heads(); marks();
  }
  function heads() {
    if (mode !== "two" || merged) return;
    [other, now].forEach((n, i) => {
      const p = P(n), pane = viewers[i].root.parentElement;
      pane.classList.toggle("keep", p.keep); pane.classList.toggle("out", !p.keep);
      $(".panehead", pane).replaceChildren(el(`span.pill.${p.keep ? "keep" : "out"}`, {}, icon(p.keep ? "check" : "cross", 13), p.keep ? "Kept" : "Rejected"), el("strong", {}, n), el("span", {}, `Score ${p.score ?? "–"}`), el("i.gap"),
        i ? el("span.dim", {}, "Details at the side") : el("button", {onclick: () => { const was = now; now = other; other = was; pick(now); }, title: "Shortcut: Tab"}, "Show details"), el("button", {onclick: () => decide(n, !p.keep), disabled: p.gone}, p.keep ? "Reject" : "Keep"),
        el("p", {}, p.changed ? "Your decision" : reason(p, P)[0]));
    });
  }
  /** All photos of the scene, as large as they fit. */
  function survey() {
    const n = scene.photos.length, W = stage.clientWidth - 16, H = stage.clientHeight - 16, wide = scene.photos.reduce((t, m) => t + P(m).w / P(m).h, 0) / n;
    let best = 0;
    for (let rows = 1; rows <= n; rows++) { const cols = Math.ceil(n / rows), h = Math.min(H / rows, W / cols / wide) - 12; best = Math.max(best, h); }
    best = Math.max(150, best);
    stage.replaceChildren(el(".cells", {style: {"--size": `${best}px`}}, scene.photos.map(m => { const x = cell(P(m), {href: `#/review/${id}/${scene.number}/${m}`, onclick: e => { e.preventDefault(); if (now === m) setMode("one"); else pick(m); }, small: best < 200}); x.classList.toggle("now", m === now); x.ondblclick = () => { now = m; setMode("one"); }; return x; })));
  }
  function marks() {
    if (merged || mode === "all") return;
    viewers.forEach((v, i) => {
      const p = P(mode === "two" && !i ? other : now), d = p.d;
      if (!d || !v.photo) return;
      const all = boxes ? [...d.found.things.map(t => ({box: t.box, kind: t.cut && t.what !== "bird" ? "bad" : "thing", text: t.what})), ...d.found.birds.filter(() => !d.found.things.some(t => t.what === "bird")).map(b => ({box: b, kind: "thing"})), ...d.found.faces.map(f => ({box: f.box, kind: f.edge ? "bad" : "face", text: f.edge ? "stranger's face" : "face"})), ...(d.found.main ? [{box: d.found.main.box, kind: "main"}] : [])] : [];
      const mine = i === viewers.length - 1 ? pointed : null;
      v.mark([...(mine || all), ...(points && !mine ? d.af.map(b => ({box: b, kind: "aim"})) : [])]);
    });
  }

  // ---------- keys
  function keys(e) {
    if ($("dialog") || e.altKey || !scene || e.target.matches("input, select")) return;
    const k = e.key.toLowerCase(), i = scene.photos.indexOf(now), step = by => { const n = scene.photos[i + by]; if (n === undefined) return; if (mode === "two" && n === other) { const m = scene.photos[i + 2 * by]; if (m) pick(m); } else pick(n); };
    if (e.ctrlKey || e.metaKey) {
      if (k === "z") { e.preventDefault(); const u = undo(); if (u?.kind === "amount") toast("Took back the last move of “How many to keep”."); else if (u) { const s = u.name ? c.of.get(u.name) : c.scene.get(u.number); if (s !== scene) { if (!list.includes(s)) list = ORDERS.all[1](); open(s, u.name); } else if (u.name) pick(u.name); } }
      return;
    }
    const stars = "012345".includes(k) && k.length === 1;
    const act = {arrowleft: () => step(-1), arrowright: () => step(1), pageup: () => move(-1), pagedown: () => move(1), arrowup: () => move(-1), arrowdown: () => move(1), enter: () => forward(), " ": () => decide(now, !P(now).keep), p: () => decide(now, true), x: () => decide(now, false), u: () => decide(now, null),
      z: () => viewers.at(-1)?.toggle(), c: () => mode === "two" ? setMode("one") : compare(), n: () => setMode(mode === "all" ? "one" : "all"), e: () => setMode("one"), d: () => toggle("boxes"), f: () => toggle("points"), i: () => toggle("panel"), g: () => go("library", id, now),
      tab: mode === "two" ? () => { const was = now; now = other; other = was; pick(now); } : null, home: () => pick(scene.photos[0]), end: () => pick(scene.photos.at(-1)), escape: () => { if (view.zoom) viewers.at(-1).toggle(); else if (mode !== "one") setMode("one"); }}[k] || (stars ? () => decide(now, true, +k || null) : null);
    if (act && !(merged && ["p", "x", "u", " "].includes(k)) && !(merged && stars)) { e.preventDefault(); act(); }
  }
  addEventListener("keydown", keys);
  strip.addEventListener("wheel", e => { if (!e.deltaX) { e.preventDefault(); strip.scrollLeft += e.deltaY; } }, {passive: false});
  const fit = new ResizeObserver(() => { if (mode === "all" && scene) survey(); }); fit.observe(stage);
  const off = onchange(names => {
    if (!scene) return;
    for (const x of root.querySelectorAll(".cell")) if (names.includes(x.dataset.name)) paint(x, P(x.dataset.name));
    header(); side(); heads();
  });
  if (first && c.scene.has(+first)) start(c.scene.get(+first)); else start(null);

  return {
    moved([number, want]) {
      const s = c.scene.get(+number);
      if (!s) { if (!scene) again(); return true; }
      if (!scene) { $(".empty", root)?.remove(); root.classList.remove("ended"); }
      if (!list.includes(s)) { list = ORDERS.all[1](); order = "all"; select.value = order; }
      if (s !== scene) open(s, want); else if (want && want !== now) pick(want);
      return true;
    },
    end() { removeEventListener("keydown", keys); off(); fit.disconnect(); drop(); },
  };
}
