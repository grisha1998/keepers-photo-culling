// The panel beside the photo: the decision and its reason, the score and what it is made of, what was measured and found, and the camera's settings.
import {bytes, clock, count, day, el, icon} from "./ui.js";
import {decide, files, project} from "./store.js";
import {FOCUS, KIND, MEASURES, MERGED, PARTS, SET, aside, flaws, measure, reason, rival} from "./words.js";
import {url} from "./viewer.js";

const photo = n => project.photo.get(n);
const NS = "http://www.w3.org/2000/svg", REACH = 25;
const svg = (box, ...paths) => { const s = document.createElementNS(NS, "svg"); s.setAttribute("viewBox", box); s.setAttribute("preserveAspectRatio", "none"); for (const [cls, d] of paths) { const p = document.createElementNS(NS, "path"); p.setAttribute("class", cls); p.setAttribute("d", d); s.append(p); } return s; };
const folded = new Set(JSON.parse(localStorage.getItem("folded") || "[]"));

function section(title, ...kids) {
  const d = el("details", {open: !folded.has(title)}, el("summary", {}, el("h2", {}, title), icon("down", 14)), el(".inner", {}, ...kids));
  d.addEventListener("toggle", () => { folded[d.open ? "delete" : "add"](title); localStorage.setItem("folded", JSON.stringify([...folded])); });
  return d;
}

// ---------- histogram, from the small copy
const counted = new Map();
async function levels(name) {
  if (!counted.has(name)) {
    const im = new Image(); im.src = url(project.id, "thumb", name); await im.decode();
    const c = el("canvas", {width: im.naturalWidth, height: im.naturalHeight}), x = c.getContext("2d", {willReadFrequently: true}); x.drawImage(im, 0, 0);
    const d = x.getImageData(0, 0, c.width, c.height).data, h = [0, 1, 2].map(() => new Float32Array(64));
    for (let i = 0; i < d.length; i += 4) for (let k = 0; k < 3; k++) h[k][d[i + k] >> 2]++;
    counted.set(name, h);
  }
  return counted.get(name);
}
function histogram(name) {
  const box = el(".histogram", {role: "img", "aria-label": "Histogram"});
  levels(name).then(h => {
    const top = Math.max(...h.map(k => [...k].slice(1, 63).sort((a, b) => b - a)[2])) || 1;
    box.append(svg("0 0 63 100", ...h.map((k, i) => [["red", "green", "blue"][i], `M0 100L${[...k].map((v, x) => `${x} ${100 - Math.min(100, 94 * v / top)}`).join("L")}L63 100Z`])));
  }).catch(() => {});
  return box;
}
const speed = s => !s ? "–" : s >= .3 ? `${+s.toFixed(1)} s` : `1/${Math.round(1 / s)} s`;
const bias = v => { const t = Math.round(Math.abs(v || 0) * 3), whole = Math.floor(t / 3), part = ["", "⅓", "⅔"][t % 3]; return t ? `${v < 0 ? "−" : "+"}${whole || ""}${part} EV` : "0 EV"; };

/** on: {compare(name), goto(name), mark(marks), sticky} */
export default function inspector(root, on) {
  let turn = 0;
  function decision(p, s) {
    const over = !p.keep ? rival(p, photo, s.photos) : p.ours[2] && project.of.get(p.ours[2]) === s && p.ours[2] !== p.name ? p.ours[2] : null, [title, text] = reason(p, photo, over), ours = p.ours[0] ? "keep" : "reject";
    const out = el(`section.decision.${p.keep ? "keep" : "out"}`, {}, el(".verdict", {}, icon(p.keep ? "check" : "cross", 20), el("strong", {}, p.gone ? "Removed" : p.keep ? "Kept" : "Rejected"), el("span", {}, p.changed ? "Your decision" : p.mine ? "You agree with the software" : "The software's choice")));
    if (p.changed) out.append(el("p", {}, `The software chose to ${ours} this photo: `, el("b", {}, title), ". ", text));
    else out.append(el("p", {}, el("b", {}, title), ". ", text));
    if (s.unsure && !s.done) out.append(el("p.call", {}, icon("warn", 16), el("span", {}, "Close call. The best photos of this scene have almost the same score, so your look matters most here.")));
    const row = el(".row");
    if (over) row.append(el("button", {onclick: () => on.compare(over)}, icon("two", 15), `Compare with ${over}`));
    if (p.changed && !p.gone) row.append(el("button", {onclick: () => decide(p.name, null), title: "Shortcut: U"}, icon("undo", 15), "Use the software's choice"));
    if (row.children.length) out.append(row);
    if (!p.gone) out.append(el(".pick", {}, el(`button.no${p.keep ? "" : ".on"}`, {onclick: () => decide(p.name, false), title: "Shortcut: X", "aria-pressed": String(!p.keep)}, icon("cross", 16), "Reject"), el(`button.yes${p.keep ? ".on" : ""}`, {onclick: () => decide(p.name, true), title: "Shortcut: P", "aria-pressed": String(p.keep)}, icon("check", 16), "Keep")),
      el(".stars", {role: "group", "aria-label": "Stars"}, [1, 2, 3, 4, 5].map(n => el(`button${n <= (p.stars || 0) ? ".on" : ""}`, {title: `${count(n, "star")}. Shortcut: ${n}`, "aria-label": count(n, "star"), onclick: () => decide(p.name, true, p.stars === n ? null : n)}, icon("star", 18))), el("span", {}, p.stars ? "" : p.keep ? "No stars" : "")));
    return out;
  }
  function score(p, s) {
    if (!p.d || p.d.score === null) return section("Score", el("p.dim", {}, "This photo has no score."));
    if (s.photos.length < 2) return section("Score", el("p", {}, "This is the only photo of its scene. The score compares photos of the same scene, so there is no score here."));
    const of = s.photos.map(n => project.photo.get(n)).filter(q => q.score !== null), place = 1 + of.filter(q => q.score > p.score).length, same = of.filter(q => q.score === p.score).length > 1;
    const out = [el(".total", {}, el("strong", {}, p.score), el("span", {}, "of 100"), of.length > 1 ? el("em", {}, `${same ? "Tied for no." : "No."} ${place} of ${of.length} in this scene`) : null)];
    if (of.length > 1) out.push(el(".track", {title: "The scores of all photos in this scene. The white line is this photo."}, svg("0 0 100 10", ["kept", of.filter(q => q.keep).map(q => `M${q.score} 0V10`).join("")], ["rest", of.filter(q => !q.keep).map(q => `M${q.score} 0V10`).join("")], ["me", `M${p.score} 0V10`])));
    const bar = (label, points, tip, cls = "") => el(`.part${cls}`, {title: tip}, el("span", {}, label), el(".bar", {}, el(points < 0 ? "i.minus" : "i.plus", {style: {width: `${Math.min(50, 50 * Math.abs(points) / REACH)}%`}})), el("b", {}, points > 0 ? `+${points}` : points < 0 ? `−${-points}` : "0"));
    out.push(el(".parts", {}, el(".part.start", {}, el("span", {}, "Every photo starts at"), el(".bar"), el("b", {}, "50")), p.d.parts.flatMap(([key, points, small]) => [bar(...[PARTS[key][0], points, PARTS[key][1]]), ...small.map(([k, v]) => bar(measure(k), v, "Part of “What people prefer”", ".small"))])));
    const wrong = flaws(p.d);
    if (wrong.length) out.push(el("ul.flaws", {}, wrong.map(t => el("li", {}, t + "."))));
    out.push(el("p.dim", {}, [aside(p, photo), "The score compares photos within this scene only."].filter(Boolean).join(" ")));
    return section("Score", ...out);
  }
  function measures(p, s) {
    const all = s.photos.map(n => project.photo.get(n).d?.measures || {}), m = p.d.measures, out = [];
    for (const [group, list] of Object.entries(MEASURES)) {
      const rows = Object.entries(list).filter(([k]) => m[k] !== undefined && !(group === "People" && !m.faces) && !(["cut", "peek", "odd", "part"].includes(k) && !m[k])).map(([k, [name, say, tip, word]]) => {
        const v = all.map(x => x[k]).filter(x => x !== undefined), low = Math.min(...v), high = Math.max(...v), at = x => high > low ? 2 + 96 * (x - low) / (high - low) : 50;
        return el(".measure", {title: `${tip}${v.length > 1 ? `\nIn this scene: ${say(low)} to ${say(high)}` : ""}`}, el("span", {}, name), v.length > 1 ? el(".track", {}, svg("0 0 100 10", ["rest", v.map(x => `M${at(x)} 2V8`).join("")], ["me", `M${at(m[k])} 0V10`])) : el("i"), el("b", {}, say(m[k])), el("em", {}, word ? word(m[k]) : ""));
      });
      if (rows.length) out.push(el("h3", {}, group), ...rows);
    }
    return section("Measurements", ...out, s.photos.length > 1 ? el("p.dim", {}, "The lines show the other photos of this scene, from the lowest to the highest value. The white line is this photo.") : null);
  }
  function detected(p) {
    const f = p.d.found, chips = [], big = w => w[0].toUpperCase() + w.slice(1);
    const chip = (text, marks, warn) => { const c = el(`button.chip${warn ? ".warn" : ""}`, {title: "Show on the photo", onmouseenter: () => on.mark(marks), onmouseleave: () => on.mark(null), onfocus: () => on.mark(marks), onblur: () => on.mark(null)}, warn ? icon("warn", 13) : null, text); chips.push(c); };
    if (f.main) chip(`Main subject: ${f.main.what}`, [{box: f.main.box, kind: "main", text: "Main subject"}]);
    for (const x of f.faces) {
      const eyes = x.shut === undefined ? "" : x.shut >= .5 ? ", eyes closed" : x.shut >= .27 ? ", eyes half closed" : ", eyes open", smile = x.smile >= .5 ? ", smiling" : "";
      if (x.main || x.shut !== undefined || x.edge) chip(x.edge ? "Stranger's face at the edge" : `Face${eyes}${smile}`, [{box: x.box, kind: x.edge ? "bad" : "face", text: x.edge ? "Stranger's face" : `Face${eyes}`}], x.edge);
    }
    const rest = f.faces.filter(x => !x.main && x.shut === undefined && !x.edge);
    if (rest.length) chip(rest.length > 1 ? `${rest.length} more faces` : "Another face", rest.map(x => ({box: x.box, kind: "face"})));
    const by = Map.groupBy(f.things.filter(t => !(t.what === "bird" && f.birds.length)), t => t.what);
    if (f.birds.length) chip(f.birds.length > 1 ? `Bird × ${f.birds.length}` : "Bird", f.birds.map(b => ({box: b, kind: "thing"})));
    for (const [what, of] of by) chip(of.length > 1 ? `${big(what)} × ${of.length}` : big(what), of.map(t => ({box: t.box, kind: "thing", text: big(what)})));
    for (const t of f.things.filter(t => t.cut && t.what !== "bird" && t.what !== f.main?.what)) chip(`${big(t.what)} cut off by the edge`, [{box: t.box, kind: "bad", text: `${big(t.what)}, cut off`}], true);
    return section("Detected", el("p", {}, el("span.dim", {}, "Kind of photo: "), KIND[p.type], p.set ? `, ${SET[p.set]}` : "", el("br"), el("span.dim", {}, "Focus: "), p.type === "view" && p.focus === "unknown" ? "Not measured" : FOCUS[p.focus]),
      chips.length ? el(".chips", {}, chips) : el("p.dim", {}, "No people, birds or vehicles were found."), chips.length ? el("p.dim", {}, "Point at a label to see it on the photo, or press D to see everything.") : null);
  }
  function camera(p) {
    const t = p.d.shot, line = (a, b, tip) => b ? [el("dt", {}, a), el("dd", {title: tip}, b)] : [], list = el("dl.facts", {},
      ...line("Aperture", t.f ? `f/${t.f}` : null), ...line("Shutter speed", speed(t.shutter)), ...line("ISO", t.iso && String(t.iso)), ...line("Focal length", t.focal ? `${Math.round(t.focal)} mm` : null), ...line("Exposure compensation", bias(t.bias)),
      ...line("Lens", t.lens), ...line("Taken", `${day(p.time)}, ${clock(p.time, true)}`), ...line("Size", `${p.w} × ${p.h}, ${(p.w * p.h / 1e6).toFixed(0)} MP`)), mine = turn;
    files(p.name).then(f => {
      if (mine !== turn) return;
      list.append(...line("Camera", f.camera), ...f.files.flatMap(x => line(x.kind, `${x.name}${x.size === null ? ", not found" : `, ${bytes(x.size)}`}`)), ...line("Folder", f.folder, f.folder));
    }).catch(() => {});
    return section("Photo details", list);
  }
  return {
    show(p) {
      turn++;
      const s = project.of.get(p.name), top = root.scrollTop, t = p.d?.shot;
      root.replaceChildren(el(".file", {}, el("strong", {}, p.name), el("span", {}, p.formats.join(" + "))), histogram(p.name), el(".exposure", {}, t ? [t.iso ? `ISO ${t.iso}` : null, t.focal ? `${Math.round(t.focal)} mm` : null, t.f ? `f/${t.f}` : null, speed(t.shutter)].filter(Boolean).map(x => el("span", {}, x)) : el("span", {}, " ")),
        decision(p, s), ...(p.d ? [score(p, s), detected(p), camera(p), measures(p, s)] : [el("p.dim.pad", {}, "Loading details…")]));
      root.scrollTop = top;
    },
    merged(j) {
      turn++;
      root.replaceChildren(el(".file", {}, el("strong", {}, j.name), el("span", {}, "JPG")), el("section.decision", {}, el(".verdict", {}, el("strong", {}, MERGED[j.kind])), el("p", {}, `Keepers made this picture from ${count(j.photos.length, "photo")}: ${j.photos.join(", ")}. The originals are not changed.`), el("p.dim", {}, "On the Finish page you can save it together with your kept photos.")));
    },
  };
}
