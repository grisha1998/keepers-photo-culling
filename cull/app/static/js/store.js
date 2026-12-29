// The folder that is open: its photos and scenes, and the user's decisions, which are saved the moment they are made.
import {$, alarm, get, post, toast} from "./ui.js";

export let project = null;
const listeners = new Set();
export const onchange = f => { listeners.add(f); return () => listeners.delete(f); };
const tell = names => { for (const f of listeners) f(names); };

export async function load(id, fresh = false) {
  if (project?.id === id && !fresh) return project;
  const c = await get(`/api/catalog/${id}`);
  project = c;
  c.photo = new Map(c.photos.map(p => [p.name, p]));
  c.scene = new Map(c.scenes.map(s => [s.number, s]));
  c.of = new Map();
  for (const s of c.scenes) for (const n of s.photos) c.of.set(n, s);
  c.details = new Map(); c.files = new Map(); c.steps = [];
  c.queue = JSON.parse(localStorage.getItem(`queue:${id}`) || "[]");
  for (const e of c.queue) apply(e);                    // decisions that were not saved before the window closed
  if (c.queue.length) flush(c);
  return c;
}
export function forget() { project = null; }

/** What was measured in the photos of a scene; asked for once. */
export function details(scene) {
  const c = project;
  if (!c.details.has(scene.number)) c.details.set(scene.number, get(`/api/scene/${c.id}/${scene.number}`).then(d => { for (const [n, x] of Object.entries(d)) c.photo.get(n).d = x; return d; }).catch(e => { c.details.delete(scene.number); throw e; }));
  return c.details.get(scene.number);
}
export function files(name) {
  const c = project;
  if (!c.files.has(name)) c.files.set(name, get(`/api/photo/${c.id}/${name}`).catch(e => { c.files.delete(name); throw e; }));
  return c.files.get(name);
}

// ---------- deciding
/** The software's choice about a photo where the slider is now: [kept?, why, the better photo]. In a scene that the user approved, what is recommended. */
const choice = p => p.sealed || p.at === null || (p.at <= project.amount) === p.plain[0] ? p.plain : p.other;
/** Works out again what stands about a photo. */
function settle(p) {
  p.ours = choice(p); p.mine = p.own || p.sealed;
  if (!p.mine && !p.gone) p.keep = p.ours[0];
  p.changed = p.mine && p.keep !== p.ours[0];
}
function apply(e) {
  const c = project;
  if (e.kind === "amount") return slide(e.amount);
  if (e.kind === "photo") {
    const p = c.photo.get(e.name);
    if (!p) return [];
    p.own = e.keep !== null; if (p.own) p.keep = e.keep; else p.sealed = false;
    settle(p); p.stars = p.keep ? e.stars : null;
    return [e.name];
  }
  const s = c.scene.get(e.number);
  if (!s) return [];
  s.done = e.done;
  for (const p of s.photos.map(n => c.photo.get(n))) { p.sealed = e.done; settle(p); }
  return s.photos;
}
/** Puts the slider "How many to keep" at n, on the screen only. What the user decided stays. Returns the photos that this changed. */
function slide(n) {
  const c = project;
  c.amount = n;
  const moved = c.photos.filter(p => choice(p) !== p.ours);
  moved.forEach(settle);
  return moved.map(p => p.name);
}
/** The same while it is being dragged; keepAmount saves it. */
export function tryAmount(n) { tell(slide(n)); }
export function keepAmount(n, before) { send({kind: "amount", amount: n}); project.steps.push({kind: "amount", amount: before}); }
function send(e) {
  const c = project, full = {id: crypto.randomUUID(), ...e};
  c.queue.push(full); localStorage.setItem(`queue:${c.id}`, JSON.stringify(c.queue));
  tell(apply(full)); flush(c);
}
/** keep: true, false, or null for the software's choice */
export function decide(name, keep, stars = undefined) {
  const p = project.photo.get(name);
  if (p.gone) return toast("This photo was already removed, so its decision cannot change.");
  const before = {kind: "photo", name, keep: p.mine ? p.keep : null, stars: p.stars ?? null};
  send({kind: "photo", name, keep, stars: stars === undefined ? (keep ? p.stars ?? null : null) : stars});
  project.steps.push(before);
}
export function approve(scene, done = true) { send({kind: "scene", number: scene.number, done}); project.steps.push({kind: "scene", number: scene.number, done: !done}); }
/** Takes back the last decision; returns what it was about. */
export function undo() {
  const e = project.steps.pop();
  if (!e) { toast("Nothing to undo."); return null; }
  send(e);
  return e;
}

async function flush(c) {
  if (c.sending) return;
  c.sending = true;
  while (c.queue.length) {
    $("#saved").textContent = "Saving…";
    try {
      await post(`/api/decide/${c.id}`, c.queue[0]);
    } catch (e) {
      if (e.status !== 400) {
        alarm("Your last decisions are not saved yet. Keep this window open: they are saved as soon as Keepers answers again.");
        await new Promise(r => setTimeout(r, 2000));
        continue;
      }
      toast("One decision was not accepted because the folder was scanned again.");
    }
    c.queue.shift(); localStorage.setItem(`queue:${c.id}`, JSON.stringify(c.queue));
  }
  alarm(""); $("#saved").textContent = "All decisions saved";
  c.sending = false;
}

// ---------- questions about the whole folder
export const kept = s => s.photos.filter(n => project.photo.get(n).keep).length;
export const asks = () => project.scenes.filter(s => s.asks);
export const waiting = () => asks().filter(s => !s.done);
/** The scenes to go through, in order. */
export const ORDERS = {
  calls: ["Not reviewed, close calls first", () => waiting().sort((a, b) => a.sure - b.sure)],
  open: ["Not reviewed, by time", waiting],
  close: ["All close calls", () => asks().filter(s => s.unsure)],
  changed: ["Scenes you changed", () => project.scenes.filter(s => s.photos.some(n => project.photo.get(n).changed))],
  done: ["Reviewed scenes", () => asks().filter(s => s.done)],
  all: ["All scenes, by time", () => [...project.scenes]],
};
