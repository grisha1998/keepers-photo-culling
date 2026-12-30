// The page of the first time: what this computer has, what will be downloaded, and how far it is.
import {$, bytes, el, fill, get, icon, remaining, post, shell, toast} from "./ui.js";

const MODELS = [["YOLO26", "people, animals and vehicles", "Ultralytics", "AGPL-3.0"], ["InsightFace buffalo_l", "faces", "InsightFace", "non-commercial research only"], ["CLIP ViT-L/14", "eyes and kinds of scenes", "LAION", "MIT"],
  ["SigLIP 2", "mood, similarity and search", "Google", "Apache-2.0"], ["DINOv3", "shapes and layout", "Meta", "DINOv3 License"], ["FGAesQ", "choosing between similar photos", "its authors", "no license stated"],
  ["Depth Anything V2 Small", "what stands in front", "its authors", "Apache-2.0"], ["BioCLIP 2", "kinds of birds", "Imageomics", "MIT"], ["BirdCull", "eyes of birds", "its author", "non-commercial use only"]];
const box = el(".wrap.narrow");
$("#page").append(box);
let drawn = "", gone = 0;

const back = async () => { try { await post("/api/setup", {back: true}); } catch (e) { toast(e.message); } };
const act = async go => { try { await post("/api/setup", {go}); drawn = ""; } catch (e) { toast(e.message); } draw(); };
const where = s => ({nvidia: `the graphics card, ${s.computer.card}`, mac: `the graphics of ${/^apple/i.test(s.computer.chip) ? s.computer.chip : "this Mac"}`, processor: `the processor, ${s.computer.chip}`})[s.kind];

function welcome(s) {
  const enough = s.free > s.room;
  if (s.again) return [el("h1", {}, `Keepers ${s.build} needs a few more files`), el("p", {}, "It opens when they are here. Your scans and decisions stay."),
    s.error ? el(".problem", {}, icon("warn", 18), el("span", {}, s.error)) : null,
    el(".progress", {}, el("dl.facts", {}, ...[["Left to download", bytes(s.size)], ["Room needed", `${bytes(s.room)}, ${bytes(s.free)} free`]].flatMap(([a, b]) => [el("dt", {}, a), el("dd", {}, b)]))),
    enough ? null : el(".problem", {}, icon("warn", 18), el("span", {}, "There is not enough room on this drive.")),
    el(".actions", {}, el("button.main.large", {disabled: !enough, onclick: () => act(true)}, "Continue"), s.back ? el("button.large", {onclick: back}, "Go back to the version before") : null)];
  return [el("h1", {}, s.begun ? "Finish setting up Keepers" : "Set up Keepers"),
    el("p", {}, "Keepers looks at your photos with AI models that run on this computer. They are downloaded once, and after that no internet is needed. Your photos never leave the computer."),
    s.error ? el(".problem", {}, icon("warn", 18), el("span", {}, s.error)) : null,
    el(".progress", {}, el("dl.facts", {}, ...[["This computer", `${s.computer.chip}, ${Math.round(s.computer.memory / 2 ** 30)} GB of memory`], ["The models run on", where(s)], [s.begun ? "Left to download" : "Download", bytes(s.size)],
      ["Room needed", `${bytes(s.room)}, ${bytes(s.free)} free`], ["Folder", s.home]].flatMap(([a, b]) => [el("dt", {}, a), el("dd", {}, b)]))),
    s.computer.why ? el("p.dim", {}, s.computer.why) : null,
    el("p.dim", {}, "Keepers is free and open source. Some of the models may be used only for personal, non-commercial purposes."),
    enough ? null : el(".problem", {}, icon("warn", 18), el("span", {}, "There is not enough room on this drive.")),
    el(".actions", {}, el("button.main.large", {disabled: !enough, onclick: () => act(true)}, s.begun ? "Continue" : "Download and set up"),
      shell ? el("button.large", {onclick: () => shell.postMessage({what: "home"})}, "Choose another folder") : null),
    el("details", {}, el("summary", {}, "Models and their licenses"), el("p.dim", {}, "Each model comes from its publisher, under the publisher's license."),
      el("ul.models", {}, MODELS.map(([name, what, by, terms]) => el("li", {}, el("strong", {}, name), ` for ${what}, by ${by} (${terms})`))))];
}
function going(s) {
  const line = s.step === 0 ? [`${bytes(s.got)} of ${bytes(s.size)}`, s.waiting ? "waiting for the internet connection" : s.speed ? `${bytes(s.speed)} per second` : null, !s.waiting && s.left ? remaining(s.left) : null] : ["This takes a few minutes"];
  return [el("h1", {}, s.over ? "Keepers is ready" : s.again ? `Preparing Keepers ${s.build}` : "Setting up Keepers"),
    el(".progress", {}, el(".line", {}, el("strong", {}, s.over ? "Opening" : s.steps[s.step]), el("span", {}, s.step < 3 ? `${Math.floor(100 * s.share)}%` : "")),
      el(".meter.go", {role: "progressbar", "aria-valuenow": Math.round(100 * s.share), "aria-label": s.steps[s.step]}, el("i", {style: {width: `${s.step < 3 ? 100 * s.share : 100}%`}})), el("p.dim", {}, line.filter(Boolean).join(" · "))),
    el("ol.steps", {}, s.steps.map((t, i) => { const state = s.over || i < s.step ? "done" : i === s.step ? "now" : "next"; return el(`li.${state}`, {}, state === "done" ? icon("check", 16) : el("span.ring"), el("span", {}, t)); })),
    s.step === 0 ? el(".actions", {}, el("button", {onclick: () => act(false)}, "Pause")) : null,
    el("p.dim", {}, "You can close this window: the download goes on. If it is stopped, it continues from the same point the next time you open Keepers.")];
}
async function draw() {
  let s;
  try { s = await get("/api/setup"); } catch { s = null; }
  if (!s) {                                                      // set up, and the program itself is starting
    try { if (!(await get("/api/ping")).setup) return location.replace("/"); } catch { gone++; }
    if (gone > 40) fill(box, el("h1", {}, "Keepers is closed"), el("p", {}, "Open it again with its icon. What was already downloaded is kept."));
    return;
  }
  gone = 0;
  const kids = s.on || s.over ? going(s) : welcome(s), text = JSON.stringify([s.on, s.over, s.error, s.step, s.got, s.share, s.size, s.home, s.waiting, s.again]);
  if (text === drawn) return;
  drawn = text;
  const open = $("details", box)?.open;
  fill(box, ...kids);
  if (open && $("details", box)) $("details", box).open = true;
}
draw(); setInterval(draw, 1000);
