"""One collection of photos as the program shows it: what the software decided (data/catalog.json, made by describe.py) and what the user decided
(data/review.jsonl). Nothing here changes a photo."""
import json
import logging
import pathlib
import threading
import zlib

import amount
import cull
import meta
import place
import previews
import store

LOOK = ("soft", "borderline")                             # a single photo is worth a look only when it may be out of focus


def number(data):
    """A short name for a collection, for the address of its pages."""
    return f"{zlib.crc32(str(data).encode()):08x}"


def size_of(f):
    try:
        return f.stat().st_size
    except OSError:
        return None


class Project:
    def __init__(self, data):
        self.data, self.id = pathlib.Path(data), number(data)
        self.cache = place.HOME / "cull/cache" if self.data == place.MAIN else self.data / "cache"
        self.lock, self.read, self.end = threading.RLock(), None, (None, None)
        self.review = store.Review(self.data / "review.jsonl", self.data / "scenes.jsonl")

    @property
    def info(self):
        return cull.about(self.data)

    @property
    def source(self):
        return pathlib.Path(self.info["source"])

    @property
    def online(self):
        """Whether the folder of the photos can be reached; a memory card can be pulled out."""
        return self.source.is_dir()

    @property
    def ready(self):
        return (self.data / "catalog.json").exists()

    def load(self):
        """The catalog, read again when a new scan has written it."""
        file = self.data / "catalog.json"
        with self.lock:
            now = file.stat().st_mtime_ns
            if self.read != now:
                c = json.loads(file.read_text("utf-8"))
                self.rows, self.scenes, self.joined = {r["name"]: r for r in c["photos"]}, {s["number"]: s for s in c["scenes"]}, {j["name"]: j for j in c["joined"]}
                self.persons = c.get("persons") or []
                self.scene_of = {n: s["number"] for s in c["scenes"] for n in s["photos"]}
                self.made, self.order, self.read = c.get("made", ""), self.places(now), now
            self.amount, gone = self.wanted(), self.finished()["gone"]
            self.gone = {n for n in gone if n in self.rows and set(gone[n]) >= set(self.files(n))}
            return self

    def places(self, now):
        """Where on the slider "How many to keep" each photo comes in (amount.py); worked out here for a folder that was scanned before there was one."""
        file = self.data / "order.json"
        try:
            if file.exists() and file.stat().st_mtime_ns >= now:
                return json.loads(file.read_text("utf-8"))
            return amount.write(self.data)
        except Exception:                                 # without it the folder is as it was: only the slider is not there
            logging.exception("no slider for %s", self.data)
            return {}

    def wanted(self):
        """Where the user put the slider for this folder."""
        n = self.info.get("amount")
        return n if type(n) is int and 0 <= n <= amount.END else amount.MIDDLE

    # ---------- what stands about a photo
    def software(self, r):
        """[kept?, why, the better photo]: the software's own choice where the slider is now, also where the user has decided since."""
        base, (at, other) = amount.software(r), self.order.get(r["name"], (None, None))
        return base if at is None or (at <= self.amount) == base[0] else other

    def alone(self, r):
        """Whether the photo is kept where the user did not decide. One that the last page removed is not there any more, wherever the slider is put."""
        return self.software(r)[0] and r["name"] not in self.gone

    def choice(self, name):
        """(kept?, by the user?)"""
        r, of = self.rows[name], self.review
        if name in of.picks:
            return (self.alone(r), False) if of.picks[name] is None else (of.picks[name], True)
        scene = of.scenes.get(self.scene_of[name], {})
        if name in scene:
            return scene[name], True
        return (r["said"], True) if r["said"] is not None else (self.alone(r), False)

    def own(self, name):
        """Whether the user decided about this photo itself, and not only about its whole scene."""
        return self.review.picks.get(name, self.rows[name]["said"]) is not None

    def sealed(self, name):
        """Whether the photo is part of a scene that the user went over: the slider does not reach it, and it is compared with what is recommended."""
        scene = self.scene_of[name]
        return self.review.picks.get(name, True) is not None and (name in self.review.scenes.get(scene, {}) or self.done(self.scenes[scene]))

    def asks(self, s):
        """Whether a scene is worth going over: a single photo that is in focus is not."""
        return len(s["photos"]) > 1 or self.rows[s["photos"][0]]["focus"][0] in LOOK

    def done(self, s):
        """Whether the user went over this scene, with all the photos that are in it now: new photos, or a scene that was joined to it, open it again."""
        seen = self.review.scenes.get(s["number"], {})
        return s["number"] not in self.review.open and all(n in seen or self.rows[n]["said"] is not None for n in s["photos"])

    def kept(self):
        return [n for n in self.rows if self.choice(n)[0]]

    def finished(self):
        """What the page Finish did so far: {"runs": [...], "gone": {photo: [formats]}, "moved": {file: where it is now}}"""
        f = self.data / "finished.json"
        now = f.stat().st_mtime_ns if f.exists() else 0
        if self.end[0] != now:
            self.end = now, json.loads(f.read_text("utf-8")) if now else dict(runs=[], gone={}, moved={})
        end = self.end[1]
        return end | dict(gone={}, moved={}) if end["runs"] and getattr(self, "made", "") > end["runs"][-1]["at"] else end      # scanned again since: what is listed is there

    def light(self, name):
        r = self.rows[name]
        keep, mine = self.choice(name)
        plain, sealed, (at, other) = amount.software(r), self.sealed(name), self.order.get(name, (None, None))
        ours = plain if sealed else self.software(r)
        return dict(name=name, w=r["w"], h=r["h"], time=r["time"], type=r["type"], keep=keep, mine=mine, own=self.own(name), sealed=sealed, changed=mine and keep != ours[0], ours=ours, plain=plain, at=at, other=other, better=r["twin"], score=r["score"],
                    stars=self.review.stars.get(name) or (r["stars"] if keep else None), focus=r["focus"][0], chosen=bool(r["final"] and r["final"][1] == "user"), set=r["set"] and r["set"]["kind"], kinds=r.get("kinds") or [], formats=[*(["JPG"] if r["file"] else []), *([pathlib.PurePath(r["raw"]).suffix[1:].upper()] if r["raw"] else [])],
                    gone=name in self.gone)

    def catalog(self):
        """All that the lists need. The details of a photo come one by one (detail)."""
        self.load()
        end = self.finished()
        return dict(id=self.id, title=self.info["title"], source=str(self.source), online=self.online, runs=[{k: v for k, v in r.items() if k != "log"} for r in end["runs"]],
                    amount=self.amount if self.order else None, photos=[self.light(n) for n in self.rows],
                    scenes=[dict(number=s["number"], sure=s["sure"], unsure=s["unsure"], photos=s["photos"], asks=self.asks(s), done=self.done(s), again=s.get("again") or []) for s in self.scenes.values()],
                    persons=[p["photos"] for p in self.persons],
                    joined=[{k: j[k] for k in ("name", "kind", "photos", "w", "h")} for j in self.joined.values()])

    def summary(self):
        """For the first page."""
        self.load()
        ask = [s for s in self.scenes.values() if self.asks(s)]
        times, end = [r["time"] for r in self.rows.values()], self.finished()
        kept = self.kept()
        step = max(1, len(kept) // 4)
        return dict(photos=len(self.rows), scenes=len(ask), done=sum(self.done(s) for s in ask), kept=len(kept), first=min(times)[:10], last=max(times)[:10], cover=kept[step // 2::step][:4],
                    finished=end["runs"][-1]["at"] if end["runs"] else None)

    def details(self, number):
        """What was measured and found in the photos of one scene, and what their scores are made of."""
        return {n: {k: self.rows[n][k] for k in ("score", "parts", "against", "ahead", "measures", "found", "af", "close", "aimed", "shot", "set", "focus")} for n in self.scenes[number]["photos"]}

    def on_disk(self, name):
        """The files of one photo and the camera that took it, read from the photo itself."""
        r, files = self.rows[name], []
        for kind, f in self.files(name).items():
            here = self.where(f)
            files.append(dict(kind=pathlib.PurePath(f).suffix[1:].upper(), name=pathlib.PurePath(f).name, size=size_of(here)))
        return dict(files=files, folder=str(self.where(r["file"] or r["raw"]).parent), camera=self.camera(name))

    def camera(self, name):
        if known := self.rows[name]["shot"].get("camera"):
            return known
        f = self.where(self.rows[name]["file"])
        try:
            with open(f, "rb") as h:
                t = meta.Tags(h.read(256 * 1024))
            maker, model = t.text(t.main, 271) or "", t.text(t.main, 272) or ""
            return model if maker.split(" ")[0].lower() in model.lower() else f"{maker} {model}".strip()
        except Exception:                                 # no such file now, or no such tag
            return ""

    # ---------- files
    def files(self, name):
        """{"jpg": ..., "raw": ...}: the files of a photo, from the folder that was scanned."""
        r = self.rows[name]
        return {k: v for k, v in (("jpg", r["file"]), ("raw", r["raw"])) if v}

    def where(self, file):
        """Where a file of the source is now: it may have been moved by the last page."""
        return pathlib.Path(self.finished()["moved"].get(file) or self.source / file)

    def look_at(self, r):
        """The picture of a photo in full size: its JPG, or the copy that the scan took out of its raw file."""
        return self.where(r["file"]) if r["file"] else self.cache / "raw" / f"{r['name']}.jpg"

    def picture(self, size, name):
        """The file to show: a small copy, or the photo itself. Without the card the screen-size copy has to do."""
        if size == "full":
            r = self.rows[name]
            f = self.look_at(r)
            whole = size_of(f) == r["bytes"]["jpg"] if r["file"] else f.exists()
            return f if whole else self.cache / "view" / f"{name}.jpg"
        f = self.cache / size / f"{name}.jpg"
        if not f.exists():
            with self.lock:                               # one at a time: the page asks for the same photo in two sizes at once
                previews.make(name, self.look_at(self.rows[name]), self.cache)
        return f

    def face(self, i):
        """A small picture of a person, for the list of people."""
        name, (x0, y0, x1, y1) = self.persons[i]["cover"]
        out = self.cache / "face" / f"{name}-{x0}-{y0}.jpg"
        with self.lock:
            if not out.exists():
                previews.face(self.picture("view", name), [x0 / self.rows[name]["w"], y0 / self.rows[name]["h"], x1 / self.rows[name]["w"], y1 / self.rows[name]["h"]], out)
        return out

    def merges(self):
        """The joined pictures to save: not those of a set that the slider left out."""
        left_out = lambda j: all(n in self.rows and not self.choice(n)[0] and self.software(self.rows[n])[1] in amount.LEFT for n in j["photos"])
        return [j for j in self.joined.values() if pathlib.Path(j["file"]).exists() and not left_out(j)]

    def merged(self, size, name):
        file = pathlib.Path(self.joined[name]["file"])
        with self.lock:
            return file if size == "full" else previews.reduced(file, self.cache)

    # ---------- what the user decides
    def decide(self, e):
        def need(ok):
            if not ok:
                raise ValueError("bad event")
        need(isinstance(e, dict) and isinstance(e.get("id"), str) and 8 <= len(e["id"]) <= 64)
        self.load()
        with self.lock:
            if e.get("kind") == "photo":
                need(e.get("name") in self.rows and e.get("keep") in (True, False, None) and e.get("stars") in (None, 1, 2, 3, 4, 5) and not isinstance(e.get("stars"), bool))
                self.review.add(dict(id=e["id"], kind="photo", name=e["name"], keep=e["keep"], stars=e["stars"]))
            elif e.get("kind") == "scene":
                s = self.scenes.get(e.get("number"))
                need(s and isinstance(e.get("done"), bool))
                kept = {n: self.choice(n)[0] for n in s["photos"]} if e["done"] else None
                self.review.add(dict(id=e["id"], kind="scene", number=s["number"], kept=kept, was={n: self.software(self.rows[n])[0] for n in s["photos"]}))
            elif e.get("kind") == "amount":               # where the slider stands is a setting of the folder, not a decision about photos
                need(type(e.get("amount")) is int and 0 <= e["amount"] <= amount.END)
                cull.note(self.data, amount=e["amount"])
            else:
                need(False)
