// The scan: how far it is, and stopping or starting it.
import {count, el, get, icon, lasts, post, toast} from "./ui.js";
import {forget} from "./store.js";
import {go} from "./main.js";

export default async function scan(root, id) {
  let live = true, timer = 0, was = null;
  const box = el(".wrap.narrow"); root.append(box);
  const act = async on => { try { await post(`/api/scan/${id}`, {go: on}); } catch (e) { toast(e.message); } clearTimeout(timer); draw(); };
  async function draw() {
    let s;
    try { s = await get(`/api/scan/${id}`); } catch (e) { if (e.status === 404) return go(""); timer = setTimeout(draw, 3000); return; }
    if (!live) return;
    const on = s.state === "scanning" || s.state === "waiting";
    if (s.state === "ready" && !s.error && was && was !== "ready") { forget(); return go("library", id); }
    was = s.state;
    const titles = [...new Set(s.steps)], now = titles.indexOf(s.steps[s.step ?? 0]), done = s.state === "ready";
    const same = s.steps.map((t, i) => t === titles[now] ? i : -1).filter(i => i >= 0), part = (same.indexOf(s.step) + (s.part || 0)) / Math.max(1, same.length);
    const head = {scanning: "Scanning", waiting: "Waiting for another scan to end", stopped: "Scan stopped", failed: "The scan stopped because of a problem", new: "Ready to scan", ready: s.error ? "The last scan stopped because of a problem" : "Scan complete"}[s.state];
    box.replaceChildren(...[el("h1", {}, s.title), el("p.path", {}, s.source),
      el(".progress", {}, el(".line", {}, el("strong", {}, head), el("span", {}, s.state === "scanning" ? `${Math.round(100 * s.share)}%` : "")),
        el(".meter.go", {role: "progressbar", "aria-valuenow": Math.round(100 * (s.share || 0)), "aria-label": "Scan"}, el("i", {style: {width: `${done ? 100 : 100 * (s.share || 0)}%`}})),
        el("p.dim", {}, [s.photos ? count(s.photos, "photo") : null, s.state === "scanning" ? (s.left ? `about ${lasts(s.left)} left` : "working out how long it will take") : null].filter(Boolean).join(" · "))),
      s.error ? el(".problem", {}, icon("warn", 18), el("span", {}, s.error)) : null,
      el("ol.steps", {}, titles.map((t, i) => {
        const state = done || i < now ? "done" : i === now && s.state === "scanning" ? "now" : "next";
        return el(`li.${state}`, {}, state === "done" ? icon("check", 16) : el("span.ring"), el("span", {}, t), state === "now" ? el("span.dim", {}, part > .01 ? `${Math.round(100 * part)}%` : "") : null);
      })),
      el(".actions", {}, on ? el("button", {onclick: () => act(false)}, "Stop the scan") : null,
        !on ? el(`button${done ? "" : ".main"}`, {onclick: () => act(true), disabled: !s.online}, done ? "Scan again for new photos" : s.state === "new" ? "Start the scan" : "Continue the scan") : null,
        s.ready ? el("button.main", {onclick: () => go("library", id)}, "Open the library") : null),
      el("p.dim", {}, on ? "Your photos are only read. You can close this window: the scan goes on. If it is stopped, you can continue it later from the same point." : s.online ? "" : "The folder of the photos is not connected. Connect the drive or the memory card to scan it.")].filter(Boolean));
    timer = setTimeout(draw, on ? 1000 : 5000);
  }
  await draw();
  return {end() { live = false; clearTimeout(timer); }};
}
