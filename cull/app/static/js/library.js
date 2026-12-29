// All photos of the folder, with a green or a red frame, by scene or by date.
import {$, choice, clock, count, day, el, icon, num, post, toast} from "./ui.js";
import {decide, keepAmount, kept, onchange, project, tryAmount, undo} from "./store.js";
import {SET, reason} from "./words.js";
import {go} from "./main.js";
import {url} from "./viewer.js";

const saved = k => localStorage.getItem(k), SMALL = 90, LARGE = 420;
const look = {show: "all", kind: "all", group: saved("group") === "date" ? "date" : "scene", size: +saved("size") || 150, person: null, bird: null};
let found = null;                                          // the photos that fit the words that were searched for: {text, rank: Map(name, place in the list)}
const BIRDS = ["bird", "flock", "chaos"];
const SHOW = {
  all: ["All photos", () => true], kept: ["Kept", p => p.keep], out: ["Rejected", p => !p.keep], changed: ["Changed by you", p => p.changed, "Photos where your decision differs from the software's choice"],
};
const SCENES = {
  calls: ["Close calls", s => s.unsure && s.asks, "The best photos of these scenes have almost the same score, so your look matters most here"],
  open: ["Not reviewed", s => s.asks && !s.done, "Scenes that you did not approve yet"], done: ["Reviewed", s => s.asks && s.done, "Scenes that you approved"],
};
const KINDS = {people: ["People", p => p.type === "portrait"], places: ["Places", p => p.type === "view"], birds: ["Birds", p => BIRDS.includes(p.type)], sets: ["Merge sets", p => p.set, "Photos that were taken to be merged: HDR exposures, panoramas and focus stacks"]};

const passes = p => {
  const s = project.of.get(p.name);
  if (found && !found.rank.has(p.name) || look.person !== null && !project.persons[look.person]?.includes(p.name) || look.bird && !p.kinds.includes(look.bird)) return false;
  return (SHOW[look.show]?.[1](p) ?? SCENES[look.show][1](s)) && (look.kind === "all" || KINDS[look.kind][1](p));
};
export const told = p => { const [title] = reason(p, n => project.photo.get(n)); return p.changed ? `${p.keep ? "Kept" : "Rejected"} by you. The software ${p.ours[0] ? "kept" : "rejected"} it: ${title}` : `${p.keep ? "Kept" : "Rejected"}: ${title}`; };

/** A small photo with its frame. Used here and in the strip of a scene. */
export function cell(p, {href, onclick, small = true}) {
  const c = el("div.cell", {style: {"--ratio": p.w / p.h}, "data-name": p.name});
  c.append(el("a.photo", {href, onclick, draggable: false, tabIndex: -1}, el("img", {src: url(project.id, small ? "thumb" : "view", p.name), alt: p.name, loading: "lazy", draggable: false})),
    el("button.badge", {tabIndex: -1, onclick: e => { e.preventDefault(); e.stopPropagation(); decide(p.name, !p.keep); }}), el("span.score"), el("span.tags"));
  paint(c, p);
  return c;
}
export function paint(c, p) {
  c.classList.toggle("keep", p.keep); c.classList.toggle("out", !p.keep); c.classList.toggle("gone", p.gone);
  const b = $(".badge", c); b.replaceChildren(icon(p.keep ? "check" : "cross", 13)); b.disabled = p.gone;
  b.title = p.gone ? "This photo was removed" : p.keep ? "Kept. Click to reject" : "Rejected. Click to keep"; b.setAttribute("aria-label", b.title);
  $(".photo", c).title = p.gone ? `${p.name}\nRemoved` : `${p.name}\n${told(p)}`;
  $(".score", c).textContent = p.gone ? "Removed" : project.of.get(p.name).photos.length > 1 ? p.score ?? "" : "";      // alone, a score says nothing
  $(".tags", c).replaceChildren(...[p.changed ? el("i.mine", {title: "Changed by you"}, "You") : null, p.set ? el("i", {}, SET[p.set]) : null, p.stars ? el("i.stars", {}, `${p.stars}★`) : null].filter(Boolean));
}

export default async function library(root, id, [target]) {
  const c = project, cells = new Map(), list = el(".list", {tabIndex: 0, "aria-label": "Photos"}), side = el("aside.side"), total = el("p.total");
  let now = null, asked = 0, heads = [];                    // heads: write the numbers beside each date
  if (found?.id !== id) { found = null; look.person = look.bird = null; }
  const open = p => go("review", id, c.of.get(p.name).number, p.name);

  // ---------- the bar above the photos
  const slider = el("input", {type: "range", min: SMALL, max: LARGE, value: look.size, "aria-label": "Size of the thumbnails", title: "Size of the thumbnails"});
  const size = () => { look.size = +slider.value; localStorage.setItem("size", look.size); list.style.setProperty("--size", `${look.size}px`); list.classList.toggle("tiny", look.size < 115); };
  const large = () => look.size * devicePixelRatio > 300;
  slider.oninput = () => { const was = large(); size(); if (was !== large()) for (const [n, x] of cells) $("img", x).src = url(id, large() ? "view" : "thumb", n); };
  const bar = el(".bar", {}, choice("Group by", [["scene", "By scene"], ["date", "By date"]], look.group, v => { look.group = v; localStorage.setItem("group", v); draw(); }), total,
    el(".legend", {}, el("span.dot.keep"), "Kept", el("span.dot.out"), "Rejected"), el("label.size", {}, icon("grid", 12), slider, icon("grid", 18)));

  // ---------- how many to keep
  const MIDDLE = 50, amount = el("input.amount", {type: "range", min: 0, max: 100, value: c.amount ?? MIDDLE, "aria-label": "How many photos to keep", "aria-describedby": "amounts"});
  const total_ = el("span.sum"), empty = el("span.dim", {id: "amounts"}), middle = el("button", {title: "Back to the amount that Keepers recommends", onclick: () => { amount.value = MIDDLE; amount.onchange(); amount.focus(); }}, "Recommended");
  const keeping = el(".keeping", {role: "group", "aria-label": "How many to keep"}, el("strong", {}, "How many to keep"),
    el(".dial", {title: "To the left, only the best photos stay. To the right, more photos are kept. Your own decisions do not change."}, el("span", {}, "Fewest"), el(".rail", {}, amount), el("span", {}, "Most")), middle, el(".sums", {}, total_, empty));
  let due = 0, from = null;                                // from: where the slider was before it was taken hold of
  function sums() {
    const photos = c.photos.filter(p => !p.gone), n = photos.filter(p => p.keep).length, none = c.scenes.filter(s => !kept(s)).length, mine = photos.filter(p => p.mine).length, at = c.amount;
    amount.value = at; amount.style.setProperty("--at", at / 100); middle.disabled = at === MIDDLE;
    total_.replaceChildren(el("b", {}, num(n)), ` of ${count(photos.length, "photo")} kept`);
    empty.title = empty.textContent = [at === MIDDLE ? "The recommended amount" : null, at < MIDDLE && none ? `${count(none, "scene")} without a kept photo` : null, at !== MIDDLE && mine ? `${count(mine, "photo")} decided by you ${mine === 1 ? "does" : "do"} not change` : null].filter(Boolean).join(" · ");
    amount.setAttribute("aria-valuetext", `${at === MIDDLE ? "Recommended" : at < MIDDLE ? "Fewer than recommended" : "More than recommended"}, ${count(n, "photo")} kept`);
  }
  amount.oninput = () => { from ??= c.amount; due ||= requestAnimationFrame(() => { due = 0; tryAmount(+amount.value); }); };
  amount.onchange = () => {
    const before = from ?? c.amount;
    cancelAnimationFrame(due); due = 0; from = null;
    if (+amount.value === before) tryAmount(before); else keepAmount(+amount.value, before);
    if (look.show !== "all") { const top = list.scrollTop; draw(); list.scrollTop = top; }
  };

  // ---------- searching by words
  const words = el("input", {type: "search", placeholder: "Search photos…", "aria-label": "Search photos by what they show", title: "Describe what you are looking for in English, for example: red tram at night", spellcheck: false, value: found?.text || ""});
  const box = el("form.search", {role: "search", onsubmit: e => { e.preventDefault(); search(); }}, icon("search", 15), words);
  words.oninput = () => { if (!words.value.trim() && found) { found = null; asked++; draw(); } };
  async function search() {
    const text = words.value.trim(), mine = ++asked;
    if (!text) { found = null; return draw(); }
    box.classList.add("busy");
    try {
      const r = await post(`/api/search/${id}`, {text});
      if (mine === asked) { found = {id, text, rank: new Map(r.photos.map((n, i) => [n, i]))}; now = null; draw(); list.scrollTop = 0; }
    } catch (e) { toast(e.message); }
    if (mine === asked) box.classList.remove("busy");
  }

  // ---------- what is shown
  function filters() {
    const row = (key, value, [text, , tip], n, unit) => el("button.row", {title: tip, "data-row": value, "aria-pressed": String(look[key] === value), onclick: () => { look[key] = look[key] === value ? "all" : value; now = null; draw(); list.scrollTop = 0; }}, el("span", {}, text), el("b", {title: unit}, num(n)));
    const top = side.scrollTop, days = Map.groupBy(c.photos, p => p.time.slice(0, 10));
    const typing = document.activeElement === words, birds = new Map();
    for (const p of c.photos) for (const k of p.kinds) birds.set(k, (birds.get(k) || 0) + 1);
    side.replaceChildren(...(c.search ? [box] : []), el("h2", {}, "Photos"), ...Object.entries(SHOW).map(([k, f]) => row("show", k, f, c.photos.filter(f[1]).length, "photos")),
      el("h2", {}, "Scenes"), ...Object.entries(SCENES).map(([k, f]) => row("show", k, f, c.scenes.filter(f[1]).length, "scenes")),
      el("h2", {}, "Content"), ...Object.entries(KINDS).map(([k, f]) => row("kind", k, f, c.photos.filter(f[1]).length, "photos")),
      ...(c.persons.length ? [el("h2", {}, "Faces"), el(".faces", {}, c.persons.slice(0, 12).map((of, i) => el("button", {"aria-pressed": String(look.person === i), title: `${count(of.length, "photo")} in which this face can be recognised`, "aria-label": `Person ${i + 1}, ${count(of.length, "photo")}`,
        onclick: () => { look.person = look.person === i ? null : i; now = null; draw(); list.scrollTop = 0; }}, el("img", {src: `/face/${id}/${i}.jpg`, alt: "", loading: "lazy"}), el("b", {}, num(of.length)))))] : []),
      ...(birds.size ? [el("h2", {}, "Bird species"), ...[...birds].sort((a, b) => b[1] - a[1]).slice(0, 12).map(([k, n]) => el("button.row", {title: `Photos with this bird: ${k}`, "aria-pressed": String(look.bird === k), onclick: () => { look.bird = look.bird === k ? null : k; now = null; draw(); list.scrollTop = 0; }}, el("span", {}, k), el("b", {title: "photos"}, num(n))))] : []),
      el("h2", {}, "Go to date"), ...[...days].map(([d, of]) => el("button.row", {onclick: () => $(`[data-day="${d}"]`, list)?.scrollIntoView()}, el("span", {}, day(d, false)), el("b", {}, num(of.length)))));
    side.scrollTop = top; if (typing) words.focus();
  }
  function draw() {
    const shown = c.photos.filter(passes), days = Map.groupBy(shown, p => p.time.slice(0, 10)), small = !large();
    cells.clear(); heads = [];
    const make = p => { const x = cell(p, {href: `#/review/${id}/${c.of.get(p.name).number}/${p.name}`, onclick: () => { now = p.name; c.current = p.name; }, small}); cells.set(p.name, x); return x; };
    if (found) {
      shown.sort((a, b) => found.rank.get(a.name) - found.rank.get(b.name));
      list.replaceChildren(el("section", {}, el("h2.day", {}, `Photos that match “${found.text}”`, el("span", {}, `${count(shown.length, "photo")}, best match first`)), el(".cells", {}, shown.map(make))));
    } else list.replaceChildren(...[...days].map(([d, photos]) => {
      const head = el("h2.day", {"data-day": d}, day(d), el("span")); heads.push(() => { head.lastChild.textContent = `${count(photos.length, "photo")} · ${num(photos.filter(p => p.keep).length)} kept`; });
      if (look.group === "date") return el("section", {}, head, el(".cells", {}, photos.map(make)));
      return el("section", {}, head, el(".scenes", {}, [...Map.groupBy(photos, p => c.of.get(p.name))].map(([s, of]) => el(".scene", {"data-scene": s.number}, title(s), el(".cells", {}, of.map(make))))));
    }));
    heads.forEach(f => f());
    if (!shown.length) list.replaceChildren(el(".empty", {}, el("h1", {}, "No photos here"), el("p", {}, "No photo matches this filter."), el("button", {onclick: () => { look.show = look.kind = "all"; look.person = look.bird = found = null; words.value = ""; draw(); }}, "Show all photos")));
    total.textContent = !found && shown.length === c.photos.length ? count(shown.length, "photo") : `${num(shown.length)} of ${count(c.photos.length, "photo")}`;
    filters(); mark(now && cells.has(now) ? now : null, false);
  }
  const title = s => el("a.title", {href: `#/review/${id}/${s.number}`, title: "Open this scene", tabIndex: -1}, el("strong", {}, `Scene ${s.number}`), s.photos.length > 1 ? el("span", {}, `${clock(c.photo.get(s.photos[0]).time)} · ${kept(s)} of ${s.photos.length} kept`) : el("span", {}, clock(c.photo.get(s.photos[0]).time)),
    !s.asks ? null : s.done ? el("em.done", {title: "You approved this scene"}, icon("check", 12), s.photos.length > 1 ? "Reviewed" : "") : s.unsure ? el("em.call", {title: SCENES.calls[2]}, "Close call") : null);

  // ---------- moving around with the keys
  function mark(name, scroll = true) {
    cells.get(now)?.classList.remove("now"); now = name; c.current = name || c.current;
    const x = cells.get(name); x?.classList.add("now");
    if (x && scroll) x.scrollIntoView({block: "nearest"});
  }
  function step(e) {
    const names = [...cells.keys()], i = names.indexOf(now);
    if (i < 0) return mark(names[0]);
    if (e.key === "ArrowLeft") return mark(names[Math.max(0, i - 1)]);
    if (e.key === "ArrowRight") return mark(names[Math.min(names.length - 1, i + 1)]);
    const at = cells.get(now).getBoundingClientRect(), way = e.key === "ArrowUp" ? -1 : 1, x = at.left + at.width / 2;
    let best = null, row = null;
    for (let j = i + way; j >= 0 && j < names.length; j += way) {
      const r = cells.get(names[j]).getBoundingClientRect();
      if (way * (r.top - at.top) < 5) continue;
      row ??= r.top;
      if (Math.abs(r.top - row) > 5) break;
      const far = Math.abs(r.left + r.width / 2 - x);
      if (!best || far < best[0]) best = [far, names[j]];
    }
    if (best) mark(best[1]);
  }
  function keys(e) {
    const k = e.key.toLowerCase(), slider = e.target === amount && (e.ctrlKey || e.metaKey);
    if ($("dialog") || e.altKey || e.target.matches("input, select") && !slider) return;
    if (e.ctrlKey || e.metaKey) { if (k === "z") { e.preventDefault(); const u = undo(); if (u?.name) mark(u.name); } return; }
    if (e.key.startsWith("Arrow")) { e.preventDefault(); return step(e); }
    const p = c.photo.get(now);
    if (!p) return;
    const act = {enter: () => open(p), " ": () => decide(p.name, !p.keep), p: () => decide(p.name, true), x: () => decide(p.name, false), u: () => decide(p.name, null)}[k] || ("012345".includes(k) ? () => decide(p.name, true, +k || null) : null);
    if (act) { e.preventDefault(); act(); }
  }
  addEventListener("keydown", keys);
  const off = onchange(names => {
    for (const n of names) { const x = cells.get(n); if (x) paint(x, c.photo.get(n)); }
    for (const s of new Set(names.map(n => c.of.get(n)))) $(`[data-scene="${s.number}"] .title`, list)?.replaceWith(title(s));
    heads.forEach(f => f());
    if (c.amount !== null) sums();
    if (from === null) filters();
    else for (const k in SHOW) $(`[data-row="${k}"] b`, side).textContent = num(c.photos.filter(SHOW[k][1]).length);      // while the slider is dragged, only the numbers
  });

  root.append(side, el("section.main", {}, c.amount === null ? null : keeping, bar, list));
  if (c.amount !== null) sums();
  size(); draw(); list.focus({preventScroll: true});
  const start = target || c.current;
  if (start && cells.has(start)) { mark(start, false); cells.get(start).scrollIntoView({block: "center"}); }
  return {end() { removeEventListener("keydown", keys); off(); }};
}
