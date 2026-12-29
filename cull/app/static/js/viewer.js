// A large photo that can be zoomed and moved, with boxes drawn over it, and the square close-ups beside it.
import {el} from "./ui.js";

const NS = "http://www.w3.org/2000/svg", MOST = 4;
export const url = (id, size, name) => `/img/${id}/${size}/${name}.jpg`;
export const mergedUrl = (id, size, name) => `/merged/${id}/${size}/${name}.jpg`;

/** Loads a picture without holding up the page. Resolves when it can be drawn at once. */
const ready = new Map();
export function fetched(src) {
  if (!ready.has(src)) {
    const im = new Image();
    im.src = src;
    ready.set(src, im.decode().then(() => im).catch(() => { ready.delete(src); return null; }));
    if (ready.size > 8) ready.delete(ready.keys().next().value);
  }
  return ready.get(src);
}

export class Viewer {
  /** onview(view): the zoom or the place was changed here, by hand. view: {zoom: 0 for the whole photo or screen pixels per photo pixel, x, y: the middle, 0 to 1} */
  constructor({onview = () => {}} = {}) {
    this.onview = onview; this.view = {zoom: 0, x: .5, y: .5}; this.photo = null; this.marks = [];
    this.near = el("img", {alt: "", draggable: false}); this.sharp = el("img.sharp", {alt: "", draggable: false, hidden: true});
    this.svg = document.createElementNS(NS, "svg"); this.svg.setAttribute("preserveAspectRatio", "none");
    this.names = el(".names"); this.layer = el(".layer", {}, this.near, this.sharp, this.svg, this.names); this.level = el(".level", {hidden: true});
    this.root = el(".viewer", {}, this.layer, this.level);
    this.watch = new ResizeObserver(() => this.place()); this.watch.observe(this.root);
    this.root.addEventListener("wheel", e => { e.preventDefault(); this.zoomAt(this.scale * Math.exp(-Math.sign(e.deltaY) * Math.min(1, Math.abs(e.deltaY) / 100) * .28), e); }, {passive: false});
    this.root.addEventListener("dblclick", e => this.toggle(e));
    this.root.addEventListener("pointerdown", e => this.grab(e));
  }
  end() { this.watch.disconnect(); }

  /** photo: {key, w, h, view, full}. The zoom stays, so that the same place of the next photo is shown. */
  show(photo) {
    if (this.photo?.key === photo.key) return;
    this.photo = photo; this.near.src = photo.view; this.near.alt = photo.key; this.sharp.hidden = true; this.sharp.removeAttribute("src");
    this.svg.setAttribute("viewBox", `0 0 ${photo.w} ${photo.h}`);
    this.mark([]); this.place();
    clearTimeout(this.later); this.later = setTimeout(async () => {        // not while the arrow key is held down
      if (await fetched(photo.full) && this.photo === photo) { this.sharp.src = photo.full; this.sharp.hidden = false; }
    }, 120);
  }
  get fit() { return Math.min(this.root.clientWidth / this.photo.w, this.root.clientHeight / this.photo.h); }
  get scale() { return this.view.zoom ? Math.max(this.fit, this.view.zoom / devicePixelRatio) : this.fit; }

  place() {
    if (!this.photo || !this.root.clientWidth) return;
    const s = this.scale, W = this.root.clientWidth, H = this.root.clientHeight, w = this.photo.w * s, h = this.photo.h * s;
    const at = (size, room, c) => size <= room ? (room - size) / 2 : Math.min(0, Math.max(room - size, room / 2 - c * size));
    this.x = at(w, W, this.view.x); this.y = at(h, H, this.view.y);
    const l = this.layer.style; l.width = `${w}px`; l.height = `${h}px`; l.transform = `translate(${this.x}px, ${this.y}px)`;
    const close = s > this.fit * 1.001;
    this.root.classList.toggle("close", close); this.level.hidden = !close; this.level.textContent = `${Math.round(100 * s * devicePixelRatio)}%`;
  }
  set(view) { this.view = {...view}; this.place(); }
  change(view) { this.set(view); this.onview(this.view); }

  zoomAt(scale, e) {
    const r = this.root.getBoundingClientRect(), px = e ? e.clientX - r.left : r.width / 2, py = e ? e.clientY - r.top : r.height / 2, was = this.scale;
    const s = Math.min(MOST / devicePixelRatio, scale);
    if (s <= this.fit * 1.02) return this.change({zoom: 0, x: .5, y: .5});
    const x = (px - this.x) / (this.photo.w * was), y = (py - this.y) / (this.photo.h * was);      // the place under the pointer stays under it
    this.change({zoom: s * devicePixelRatio, x: x + (r.width / 2 - px) / (this.photo.w * s), y: y + (r.height / 2 - py) / (this.photo.h * s)});
  }
  toggle(e = null) { if (this.view.zoom) this.change({zoom: 0, x: .5, y: .5}); else this.zoomAt(1 / devicePixelRatio, e); }
  /** Shows one square of the photo at its real size. */
  goto([x, y, side]) { this.change({zoom: 1, x: (x + side / 2) / this.photo.w, y: (y + side / 2) / this.photo.h}); }

  grab(e) {
    if (e.button || !this.view.zoom) return;
    e.preventDefault(); this.root.setPointerCapture(e.pointerId); this.root.classList.add("moving");
    const from = {x: e.clientX, y: e.clientY, left: this.x, top: this.y};
    const move = m => {
      const w = this.photo.w * this.scale, h = this.photo.h * this.scale;
      this.change({zoom: this.view.zoom, x: (this.root.clientWidth / 2 - from.left - m.clientX + from.x) / w, y: (this.root.clientHeight / 2 - from.top - m.clientY + from.y) / h});
      this.view.x = (this.root.clientWidth / 2 - this.x) / w; this.view.y = (this.root.clientHeight / 2 - this.y) / h;
    };
    const stop = () => { this.root.classList.remove("moving"); this.root.removeEventListener("pointermove", move); };
    this.root.addEventListener("pointermove", move);
    this.root.addEventListener("pointerup", stop, {once: true}); this.root.addEventListener("pointercancel", stop, {once: true});
  }

  /** marks: [{box: [left, top, right, bottom] in shares, kind, text}] */
  mark(marks) {
    this.svg.replaceChildren(); this.names.replaceChildren();
    for (const m of marks) {
      const [a, b, c, d] = m.box, r = document.createElementNS(NS, "rect");
      for (const [k, v] of Object.entries({x: a * this.photo.w, y: b * this.photo.h, width: (c - a) * this.photo.w, height: (d - b) * this.photo.h, class: m.kind})) r.setAttribute(k, v);
      this.svg.append(r);
      if (m.text) this.names.append(el(`span.${m.kind}`, {style: {left: `${100 * a}%`, top: `${100 * b}%`}}, m.text));
    }
  }
}

/** A square of the photo, large. square: [x, y, side] in photo pixels */
export function closeup(photo, square, title, onclick) {
  const [x, y, side] = square, im = (src, sharp) => el(`img${sharp ? ".sharp" : ""}`, {src, alt: "", draggable: false, style: {width: `${100 * photo.w / side}%`, height: `${100 * photo.h / side}%`, left: `${-100 * x / side}%`, top: `${-100 * y / side}%`}});
  const box = el("button.crop", {onclick, title: "Show this place at 100%"}, im(photo.view));
  setTimeout(async () => { if (box.isConnected && await fetched(photo.full) && box.isConnected) box.append(im(photo.full, true)); }, 120);
  return el("figure.closeup", {}, box, el("figcaption", {}, title));
}
