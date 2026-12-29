// What the program says about a decision, a score and a measure. All the wording is here, so that one thing has one name everywhere.

const SETS = {hdr: "an HDR set", pano: "a panorama", focus: "a focus stack"};
const BETTER = {"better exposed": "better exposed", "sharper in focus": "sharper at the focus point", "just as good": "just as good", "sharper": "sharper", "a little brighter": "slightly brighter", "clearer": "clearer, with less haze", "less noisy": "less noisy", "straighter": "more level"};

/** The photo of the same scene to compare a photo with, so that one of the two is kept and the other is not. names: the photos of the scene. null: there is none.
 *  For a rejected photo: the one that beat it. If that one was rejected as well, often by the user: a kept one without the same flaw, then the one
 *  that beat the winner, then a kept one that had lost to the same winner, and then the best of what is kept. */
export function rival(p, photo, names) {
  const best = list => list.sort((a, b) => (b.score ?? -1) - (a.score ?? -1))[0]?.name || null, others = names.filter(n => n !== p.name).map(photo), kept = others.filter(q => q.keep), out = others.filter(q => !q.keep);
  if (p.keep) return best(out.filter(q => q.ours[2] === p.name)) || best(out) || best(kept);
  if (!kept.length) return null;
  const clean = kept.filter(q => lacks(p, q.name)), seen = [p.name];
  if (!kept.some(q => q.name === p.ours[2]) && clean.length) return best(clean);
  for (let n = p.ours[2]; n && names.includes(n) && !seen.includes(n); n = photo(n).ours[2]) { if (photo(n).keep) return n; seen.push(n); }
  return best(kept.filter(q => q.ours[2] === seen.at(-1))) || best(kept);
}
/** Whether the photo with this name was measured to be without the flaw that p was rejected for. */
const lacks = (p, name) => !!p.d?.against.some(([why, n]) => why === p.ours[1] && n === name);

/** [title, explanation] of the software's choice. photo(name) gives another photo; the software takes over what the user had decided about it.
 *  to: the kept photo that a rejected one is compared with, see rival. */
export function reason(p, photo, to = null) {
  const [keep, why, over] = p.ours, other = photo(over) || {}, gone = !p.keep && over && !other.keep, o = gone && to && lacks(p, to) ? to : over || "another photo";
  const [title, text] = said(keep, why, p, o, other, gone, to, photo);
  if (!gone || !text.includes(over)) return [title, text];
  return [title, `${text} ${other.changed ? `You rejected ${over}` : `${over} was rejected too`}${to ? `, and ${to} is kept.` : ", and nothing in this scene is kept."}`];
}
const LEFT = "At the recommended amount it is kept. With so few photos, some scenes are left out: those whose photos people usually like less.";
/** The title of what the software would say about this photo at the recommended amount. */
const was = (p, photo) => said(...p.plain.slice(0, 2), p, p.plain[2] || "another photo", photo(p.plain[2]) || {}, false, null, photo)[0];
function said(keep, why, p, o, other, gone, to, photo) {
  const counted = other.score > p.score ? "a higher score" : other.score === p.score ? "the same score" : null, set = other.set && `is part of ${SETS[other.set]}`;
  if (why === "more") return ["You chose to keep more photos", `At the recommended amount it is rejected: “${was(p, photo)}”.`];
  if (keep) return {
    best: ["Best of its framing", "The highest score among the photos with this framing."],
    only: ["Only photo of this scene", p.focus === "sharp" ? "There is nothing to compare it with, so it is kept." : "There is nothing to compare it with. It may be out of focus, so check it."],
    again: ["Another strong moment", "A different moment from the other photos kept from this scene."],
    set: [{hdr: "Part of an HDR set", pano: "Part of a panorama", focus: "Part of a focus stack"}[p.set] || "Part of a set", "The photos of a set are always kept together."],
  }[why] || ["Kept", ""];
  return {
    fewer: ["You chose to keep fewer photos", gone && !to ? LEFT : `At the recommended amount it is kept. With fewer photos, ${to || o} stays for this scene.`],
    scene: ["You chose to keep fewer photos", LEFT],
    eyes: ["Eyes closed", `The eyes are closed here and open in ${o}.`],
    face: ["Stranger's face at the edge", `A stranger's face shows at the edge of the frame. ${o} does not have this.`],
    cut: ["Something cut off at the edge", `The edge of the frame cuts a person or a vehicle. ${o} does not have this.`],
    person: ["Person is less sharp", `The person is sharper in ${o}.`],
    soft: ["Less sharp", `${o} is sharper where the camera focused.`],
    burnt: ["Highlights burnt out", `${o} has the same framing, and its bright parts still hold detail.`],
    dark: ["Darker", `${o} has the same framing and is brighter.`],
    twin: ["Near-duplicate", other.chosen && other.keep ? `Almost the same picture as ${o}, which you kept.` : p.better ? `Almost the same picture as ${o}, which is ${BETTER[p.better] || p.better}.` : `Almost the same moment as ${o}, which ${set || (counted ? `has ${counted}` : other.keep ? "is kept" : "was preferred")}.`],
    view: other.chosen && other.keep ? ["You kept another photo of this framing", `You kept ${o}, which has the same framing.`] : ["A better photo has this framing", `${o} has the same framing and ${set || (counted ? counted : "was preferred")}.`],
    place: other.chosen && other.keep ? ["You kept a similar photo of this place", `You kept ${o}, which is the most similar one.`] : ["Better photos of this place are kept", `The most similar one is ${o}, which ${set || (counted ? `has ${counted}` : "is kept")}. To keep more photos, use the slider above all photos.`],
    moment: [gone && !to ? "Another moment was preferred" : "Enough moments are kept", !gone ? `Other moments of this scene are already kept. The most similar one is ${o}.` : to ? `Other moments of this scene are kept, such as ${to}.` : "Other moments of this scene were preferred."],
    hidden: ["Head not visible", `The bird's head is hidden or turned away.${!gone ? ` The most similar kept photo is ${o}.` : to ? ` ${to} is kept.` : ""}`],
    blur: ["Out of focus", "The subject is not sharp."],
    own: ["Camera's HDR version", "The camera merged this one itself. Keepers merged the same three exposures again and keeps its own version."],
  }[why] || ["Rejected", ""];
}

/** Why the score did not decide, where it did not. */
export function aside(p, photo) {
  if (p.ours[2] && photo(p.ours[2])?.chosen) return "Your own decisions count more than the score.";
  return {more: "The slider “How many to keep” kept this photo.", fewer: "The slider “How many to keep” left this photo out.", scene: "The slider “How many to keep” left this scene out.", set: "Sets are kept without comparing scores.", own: "This photo was not compared by score.", only: "With no other photo in the scene, the score has nothing to compare.",
    twin: p.better ? "Near-duplicates are compared directly, before the scores." : null}[p.ours[1]] || null;
}

export const PARTS = {
  liked: ["What people prefer", "Learned from 3,806 choices that people made between similar photos."],
  faults: ["Flaws", "Clear flaws next to the other photos of the scene. The harder a flaw is to repair, the more it costs: closed eyes cost the most, less light the least."],
  later: ["Taken later", "You usually repeat a shot until it is right, so later photos get up to 10 points."],
  beside: ["Light and focus", "Compared with the photos of the same framing. Lost sharpness and burnt-out light cannot be repaired, so they count more than a dark or a tilted photo."],
  level: ["Tilt", "A tilt is easy to straighten, so it only decides between photos that are about as good."],
  head: ["Sharpness of the head", "Compared with the other photos of the scene."],
  seen: ["Head visible", "How clearly the bird's head can be seen."],
  taste: ["What people prefer", "Learned from choices between similar photos. Empty space and a blurred bird in front lower it."],
};
const FLAWS = {eyes: "closed eyes", face: "a stranger's face at the edge", cut: "something cut off at the edge", person: "a less sharp person", soft: "less sharpness at the focus point", burnt: "burnt-out highlights", dark: "less light"};
export function flaws(d) {
  const say = (list, lead) => {
    const by = new Map();
    for (const [why, n] of list) by.set(why, [...(by.get(why) || []), n]);
    return [...by].map(([why, names]) => `${lead(names)} ${FLAWS[why] || why}`);
  };
  const few = names => names.length > 2 ? `${names.length} photos` : names.join(" and ");
  return [...say(d.against, names => `Compared with ${few(names)}, this photo has`), ...say(d.ahead, names => `${few(names)} ${names.length > 1 ? "have" : "has"}`)];
}

// ---------- the measures: name, how the value is written, what it means
const px = v => `${v.toFixed(1)} px`, pct = v => `${(100 * v).toFixed(v > 0 && v < .0995 ? 1 : 0)}%`;
const blur = v => v <= 1.5 ? "sharp" : v < 2.1 ? "borderline" : "soft";
export const MEASURES = {
  Sharpness: {
    soft: ["Blur, whole frame", px, "Width of the edges in the sharpest areas. Lower is sharper.", blur],
    blur: ["Blur, main subject", px, "Width of the edges on the main subject. Lower is sharper.", blur],
    eyes: ["Blur, eyes", px, "Width of the edges at the eyes. Lower is sharper.", blur],
  },
  Light: {
    light: ["Brightness", v => pct(v / 255), "Average brightness of the frame."],
    burnt: ["Burnt-out highlights", pct, "Share of the frame that is pure white, with no detail left."],
    black: ["Blocked shadows", pct, "Share of the frame that is pure black, with no detail left."],
    contrast: ["Contrast", v => v.toFixed(0), "Spread between the dark and the bright parts."],
    colour: ["Colourfulness", v => v.toFixed(0), "How strong the colours are."],
  },
  People: {
    shut: ["Eyes closed", pct, "How far down the eyelids are.", v => v >= .5 ? "closed" : v >= .27 ? "half closed" : "open"],
    smile: ["Smile", pct, "How sure the software is that the person smiles."],
    away: ["Looking away", pct, "How far the eyes look away from the camera."],
    turn: ["Head turned", pct, "0% faces the camera, 100% is turned by 45° or more."],
    hair: ["Loose hair", pct, "Thin loose hairs over the head. This measure is weak."],
    faces: ["Faces", v => v.toFixed(0), "Number of faces found."],
    face: ["Largest face", pct, "Height of the largest face, as a share of the frame."],
  },
  Frame: {
    subject: ["Main subject size", pct, "Share of the frame that the main subject covers."],
    middle: ["Distance from centre", pct, "How far the main subject is from the centre of the frame."],
    cut: ["Cut off at the edge", pct, "Size of the largest person or vehicle that the edge cuts."],
    peek: ["Stranger's face at the edge", pct, "Size of a stranger's face at the edge."],
    odd: ["Foreign object at the edge", pct, "Size of things at the edge that the other photos of the scene do not have. This measure is weak."],
    top: ["Crossed top edge", pct, "How much of the top edge something crosses, such as a tower whose tip is cut off."],
    sides: ["Busy side edges", pct, "How much of the side edges something crosses."],
    part: ["Edges that cut the subject", v => v.toFixed(0), "Number of edges that cut the main subject."],
    tilt: ["Leaning lines", v => `${v.toFixed(1)}°`, "How far the upright lines in the photo lean."],
    level: ["Tilt", v => `${v.toFixed(1)}°`, "How far the photo is from level: recorded by the camera itself or, where it did not, read from the picture."],
  },
};
const OTHER = {scene: "AI model: scene and mood", fine: "AI model: fine differences", crop: "AI model: composition", dino: "AI model: structure of the picture", other: "All other measures"};
export function measure(key) { return OTHER[key] || Object.values(MEASURES).map(g => g[key]).find(Boolean)?.[0] || key; }

export const KIND = {portrait: "Person", view: "Place", bird: "Bird", flock: "Flock of birds", chaos: "Crowd of birds"};
export const SET = {hdr: "HDR", pano: "Panorama", focus: "Focus stack"};
export const MERGED = {hdr: "Merged HDR", pano: "Merged panorama", focus: "Merged focus stack"};
export const FOCUS = {sharp: "Sharp", borderline: "Borderline", soft: "Soft", unknown: "Could not be measured", headless: "Head not visible"};
