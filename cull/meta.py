"""Step 0: when and how every photo was taken, how the camera was held and where it focused. Writes data/meta.jsonl. The usual facts are read from the
head of each JPG; what the makers of cameras write in their own ways comes from ExifTool (camera.py). A raw file without a JPG is a photo too: the
picture inside it is copied to the cache of the collection, and everything after this step looks at that copy.
usage: meta.py    (the folder is the source in project.json; folders inside it are included)"""
import datetime as dt
import json
import os
import re
import struct
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np
from PIL import Image

import camera
import place

FORMAT = {1: "B", 3: "H", 4: "I", 6: "b", 7: "B", 8: "h", 9: "i", 11: "f", 12: "d"}


class Tags:
    """The tags of a JPG: main, exif and, for Canon, the camera's own."""
    def __init__(self, head):
        self.d = head[head.index(b"Exif\0\0") + 6:]
        self.e = "<" if self.d[:2] == b"II" else ">"
        self.main = self.table(self.read("I", 4)[0])
        self.exif = self.table(self.main[0x8769][2]) if 0x8769 in self.main else {}
        self.maker = {}
        if 0x927C in self.exif and (self.text(self.main, 271) or "").lower().startswith("canon"):
            self.maker = self.table(self.exif[0x927C][2])

    def read(self, f, at):
        return struct.unpack_from(self.e + f, self.d, at)

    def table(self, at):
        rows = (self.read("HHII", p) + (p + 8,) for p in (at + 2 + 12 * i for i in range(self.read("H", at)[0])))
        return {tag: row for tag, *row in rows}

    def text(self, table, tag):
        if tag not in table:
            return None
        _, n, v, p = table[tag]
        return self.d[(at := v if n > 4 else p):at + n].split(b"\0")[0].decode("latin1").strip()

    def number(self, table, tag, other=None):
        if tag not in table:
            return other
        kind, n, v, p = table[tag]
        try:
            if kind in (5, 10):
                a, b = self.read("II" if kind == 5 else "ii", v)
                return a / b if b else 0
            return self.read(FORMAT[kind], v if kind == 12 else p)[0]
        except (KeyError, struct.error):                  # written by a program that did not follow the standard: better without this than without the photo
            return other

    def list(self, table, tag):
        if tag not in table or table[tag][0] not in (3, 8):
            return None
        kind, n, v, p = table[tag]
        return [x - 65536 if x > 32767 else x for x in self.read(f"{n}{FORMAT[kind]}", v if 2 * n > 4 else p)]


def af(a):
    """The boxes that were in focus, and those that were chosen, as [x, y, w, h] from the middle of the frame."""
    n = a[2]
    words, w, h, x, y = (n + 15) // 16, *(a[8 + i * n:8 + (i + 1) * n] for i in range(4))
    on = lambda at: [[x[i], y[i], w[i], h[i]] for i in range(n) if a[at + i // 16] & (1 << (i % 16))]
    return on(8 + 4 * n), on(8 + 4 * n + words)


def read(file):
    with open(file, "rb") as f:
        head = f.read(512 * 1024)
    out = dict(orient=1, shutter=0.01, f=0, iso=0, focal=0, bias=0, lens="", foc=[], sel=[])
    try:
        t = Tags(head)
    except (ValueError, KeyError, struct.error):          # no EXIF: the file's own time has to do
        return out | dict(time=dt.datetime.fromtimestamp(os.path.getmtime(file)).isoformat(timespec="milliseconds"))
    when = t.text(t.exif, 36867) or t.text(t.main, 306)
    try:
        time = dt.datetime.strptime(when or "", "%Y:%m:%d %H:%M:%S").isoformat() + "." + (re.sub(r"\D", "", t.text(t.exif, 37521) or "") or "0")
    except ValueError:
        time = dt.datetime.fromtimestamp(os.path.getmtime(file)).isoformat(timespec="milliseconds")
    out |= dict(time=time, orient=t.number(t.main, 274, 1), shutter=t.number(t.exif, 33434) or 0.01, f=t.number(t.exif, 33437, 0), iso=t.number(t.exif, 34855, 0),
                focal=t.number(t.exif, 37386, 0), bias=t.number(t.exif, 37380, 0), lens=t.text(t.exif, 42036) or "")
    try:
        if 0x26 in t.maker:
            out["foc"], out["sel"] = af(t.list(t.maker, 0x26))
    except (IndexError, struct.error, TypeError):
        pass                                              # another camera of the same maker: go on without the focus
    return out


def collect(source):
    """[(name, file)] of all photos, folder by folder: every JPG, and every raw file that has none. Names are kept simple and different from each other."""
    aside = lambda f: any(p.name.endswith(" - Rejected") for p in f.relative_to(source).parents)      # photos that the program put aside
    every = sorted(f for f in source.rglob("*") if f.suffix.lower() in (".jpg", ".jpeg", *camera.RAWS) and not f.name.startswith(".") and not aside(f))
    have = {str(f.with_suffix("")).lower() for f in every if f.suffix.lower() not in camera.RAWS}
    files = [f for f in every if f.suffix.lower() not in camera.RAWS or str(f.with_suffix("")).lower() not in have]      # a raw file beside its JPG is the same photo
    out, used = [], set()
    for f in files:
        name = re.sub(r"[^\w-]", "_", f.stem, flags=re.A)
        if name.lower() in used:
            name = re.sub(r"[^\w-]", "_", f.parent.name, flags=re.A) + "_" + name
        while name.lower() in used:
            name += "_2"
        used.add(name.lower())
        out.append((name, f))
    return out


def when(files):
    """The times that photos were taken, by file."""
    raws = camera.notes([f for f in files if f.suffix.lower() in camera.RAWS])
    return {f: (camera.exposure(raws[f.as_posix().lower()]["all"])["time"] if f.as_posix().lower() in raws else None) if f.suffix.lower() in camera.RAWS else read(f)["time"] for f in files}


def whole(file):
    """Whether a JPG can be shown. An empty or damaged file, or something else that is only called a JPG, is left alone. A file that was cut short, by a card
    that was pulled out for example, has no mark at its end; only then it is worth looking at all of it."""
    try:
        with Image.open(file) as im, open(file, "rb") as f:          # only the head is read here
            f.seek(max(0, im.size and os.path.getsize(file) - 65536))
            return b"\xff\xd9" in f.read() or cv2.imdecode(np.fromfile(file, np.uint8), cv2.IMREAD_REDUCED_GRAYSCALE_8) is not None
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        return False


def row(name, file, notes):
    """Everything about one photo, and for a raw file without a JPG also its picture."""
    out, told = dict(name=name, file=file.relative_to(place.SRC).as_posix()), notes.get(file.as_posix().lower(), {})
    if file.suffix.lower() in camera.RAWS:
        out |= dict(camera.exposure(told.get("all", {})), raw_only=True, cr3=True)
        out["time"] = out["time"] or dt.datetime.fromtimestamp(os.path.getmtime(file)).isoformat(timespec="milliseconds")
        copy = place.CACHE / "raw" / f"{name}.jpg"
        if not copy.exists():
            try:
                camera.picture(file, copy)
            except Exception as e:                        # a damaged file, or a camera that LibRaw does not know yet
                print("no picture in", file.name, type(e).__name__, flush=True)
                return None
        w, h = Image.open(copy).size
    else:
        if not whole(file):
            print("no picture in", file.name, flush=True)
            return None
        out |= read(file)
        out["cr3"] = any(file.with_suffix(e).exists() for e in (x for r in camera.RAWS for x in (r, r.upper())))
        w = h = 0
    if told.get("foc") and not out["foc"]:                # Canon's own way is read by read(); the boxes of the others fit the size that the camera names
        k = (w or told["foc_of"][0]) / told["foc_of"][0]
        out["foc"] = [[round(v * k) for v in b] for b in told["foc"]]
    return out | {k: told[k] for k in ("camera", "roll", "bracket", "stack", "merged") if k in told}


def in_time(rows):
    """Folder by folder, and in each one in the order in which the photos were taken. The names tell another order when the numbers of a camera began again, when
    files were renamed, and when two cameras share a folder. The HDR picture that a camera makes is dated a moment before its last exposure, and stays behind it."""
    folders = {}
    for r in rows:
        folders.setdefault(r["file"].rpartition("/")[0], []).append((dt.datetime.fromisoformat(r["time"]), r))
    for all in folders.values():
        for i, (t, r) in enumerate(all):
            all[i] = (all[i - 1][0] if i and dt.timedelta(0) < all[i - 1][0] - t < dt.timedelta(seconds=1) else t, r)
        all.sort(key=lambda x: x[0])
    return [r for all in sorted(folders.values(), key=lambda all: all[0][0]) for _, r in all]


def main():
    files = collect(place.SRC)
    notes = camera.notes([f for _, f in files])
    with ThreadPoolExecutor(8) as pool:
        rows = list(pool.map(lambda x: row(*x, notes), files))
    place.DATA.mkdir(parents=True, exist_ok=True)
    (place.DATA / "unread.json").write_text(json.dumps([f.relative_to(place.SRC).as_posix() for (_, f), r in zip(files, rows) if not r]), "utf-8")
    rows = in_time([r for r in rows if r])
    if not rows:
        raise SystemExit("no photo could be read")
    part = place.DATA / "meta.part"
    part.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    part.replace(place.DATA / "meta.jsonl")
    print(len(rows), "photos,", sum(r["cr3"] for r in rows), "with a raw file,", sum(bool(r.get("raw_only")) for r in rows), "only a raw file")


if __name__ == "__main__":
    main()
