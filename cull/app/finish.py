"""The last page: saves the kept photos where the user wants them, and removes the rejected ones. The only code in the whole program that may move
or delete photos, and it does so only for a plan that the user saw and confirmed:

  plan()  turns the user's options into an exact list of files. Changes nothing.
  Finish  carries out one such list, in this order: copy, check every copy against its original, and only when all of them are right, move and
          remove. The first thing that goes wrong stops everything after it.

Only the files of photos that were scanned are ever touched: a video or any other file in the folder stays. No kept photo ever loses its last file."""
import csv
import datetime as dt
import hashlib
import json
import os
import pathlib
import re
import shutil
import threading
import time

import place
import system
from bins import bin_of, binned, recycle
from library import size_of

XMP = """<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
<rdf:Description rdf:about="" xmlns:xmp="http://ns.adobe.com/xap/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/"{marks}>{words}</rdf:Description>
</rdf:RDF></x:xmpmeta>
<?xpacket end="w"?>
"""
LABEL = dict(kept="Green", call="Yellow", rejected="Red")
KIND = dict(portrait="Person", view="Place", bird="Bird", flock="Bird", chaos="Bird")
SET = dict(hdr="HDR set", pano="Panorama set", focus="Focus stack")


def xmp(said):
    """The small file that Lightroom reads beside a raw file. said: {"stars": ..., "label": ..., "words": [...]}, each of them only when it is wished."""
    text = lambda x: str(x).replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;")
    marks = "".join(f' xmp:{k}="{text(said[key])}"' for k, key in (("Rating", "stars"), ("Label", "label")) if said.get(key))
    words = "".join(f"<rdf:li>{text(w)}</rdf:li>" for w in said.get("words") or [])
    return XMP.format(marks=marks, words=f"<dc:subject><rdf:Bag>{words}</rdf:Bag></dc:subject>" if words else "")


ARRANGE = {"flat": lambda day, scene: "", "date": lambda day, scene: day, "scene": lambda day, scene: scene, "date-scene": lambda day, scene: f"{day}/{scene}"}
KEPT, REJECTED, WAYS, BINS = ("save", "leave", "remove"), ("remove", "leave"), ("copy", "move"), ("recycle", "folder", "delete")
STARS = 3                                                 # for a kept photo that the user gave no stars


class No(ValueError):
    """The plan cannot be carried out; the text is for the user."""


# ---------- the plan
def inside(a, b):
    return a == b or b in a.parents


def target(options, source):
    """The folder to save in, checked."""
    text = str(options.get("to") or "").strip().strip('"')
    if not text:
        raise No("Choose a folder for the kept photos.")
    to = pathlib.Path(text)
    if not to.is_absolute():
        raise No(f"Give the whole path of the folder, for example {system.EXAMPLE}.")
    to = to.resolve()
    if inside(to, source) or inside(source, to):
        raise No("Choose a folder outside the scanned folder.")
    if to.exists() and not to.is_dir():
        raise No("This is a file, not a folder.")
    if system.missing(to):
        raise No(f"The drive {system.called(to)} is not connected.")
    return to


def aside_for(source):
    """Where rejected photos are put when they are not deleted: beside the scanned folder."""
    return source.parent / f"{source.name} - Rejected" if source.name else source / "Photos - Rejected"


def present(project):
    """{photo: {kind: (its path as it was scanned, where it is, bytes)}}, and how many files are not the ones that were scanned: a memory card that was used
    again has other photos under the same names. Those are never touched."""
    source, moved, out, strange = project.source.resolve(), project.finished()["moved"], {}, 0
    there = place.sizes(source) if project.online else {}
    for n, r in project.rows.items():
        out[n] = {}
        for k, rel in project.files(n).items():
            size = there.get(str(source / rel).lower())
            if size is None or rel in moved:
                continue
            if size != r["bytes"][k]:
                strange += 1
            else:
                out[n][k] = (rel, source / rel, size)
    return out, there, strange


def facts(project):
    """What there is to choose from: how many files of each kind, where removed files can go, and what was done before."""
    project.load()
    source, end, kinds, (here, _, _) = project.source.resolve(), project.finished(), {}, present(project)
    for n, files in here.items():
        keep = "kept" if project.choice(n)[0] else "rejected"
        for k, (rel, _, s) in files.items():
            t = kinds.setdefault(k, dict(kept=[0, 0], rejected=[0, 0], names=set()))
            t[keep][0] += 1
            t[keep][1] += s
            t["names"].add(pathlib.PurePath(rel).suffix[1:].upper())
    return dict(online=project.online, source=str(source), aside=str(aside_for(source)), bin=bin_of(source) if project.online else None, runs=end["runs"],
                joined=[j["kind"] for j in project.joined.values() if pathlib.Path(j["file"]).exists()], kinds={k: t | dict(names=sorted(t["names"])) for k, t in sorted(kinds.items())})


def plan(project, options):
    """{"steps": [[do, from, to, bytes, photo, kind], ...], "sum": what the user reads, "token": stands for exactly this list}"""
    project.load()
    o, source = options, project.source.resolve()
    if not project.online:
        raise No("The folder of the photos is not connected.")
    if not isinstance(o.get("kept"), dict) or not isinstance(o.get("rejected"), dict) or any(o["kept"].get(k) not in KEPT or o["rejected"].get(k) not in REJECTED for k in ("jpg", "raw")) \
            or o.get("how") not in WAYS or o.get("arrange") not in ARRANGE or o.get("bin") not in BINS:
        raise No("The options are not complete.")
    saves = "save" in o["kept"].values() or bool(o.get("joined") and project.joined)
    to = target(o, source) if saves else None
    (all_here, there, strange), steps, taken = present(project), [], {}
    count = dict(kept=0, rejected=0, saved=0, removed=0, only=0, lost=0, strange=strange)
    aside = aside_for(source)
    put_aside = set(place.sizes(aside)) if o["bin"] == "folder" else set()
    size_at = lambda f: there.get(str(f).lower())

    def put(folder, name, f):
        """A free name in the target: two cameras may give the same one."""
        out, n = to / folder / name, 2
        while str(out).lower() in taken:
            out, n = to / folder / f"{pathlib.PurePath(name).stem}_{n}{pathlib.PurePath(name).suffix}", n + 1
        taken[str(out).lower()] = f
        return out

    def said(n, keep):
        """What the small file beside the raw file of a photo tells."""
        r, s, out = project.rows[n], project.scenes[project.scene_of[n]], {}
        if o.get("stars") and keep:
            out["stars"] = project.review.stars.get(n) or r["stars"] or STARS
        if o.get("labels"):
            call = s["unsure"] and len(s["photos"]) > 1 and not project.done(s) and not project.choice(n)[1]
            out |= dict(label=LABEL["rejected" if not keep else "call" if call else "kept"], words=["Keepers", f"Scene {s['number']:03}", *([KIND[r["type"]]] if r["type"] in KIND else []), *([SET[r["set"]["kind"]]] if r["set"] else [])])
        return out

    def remove(f, rel, size, n, kind):
        out, i = aside / rel, 2
        while str(out).lower() in put_aside:              # a card that was used again has the same names
            out, i = (aside / rel).with_stem(f"{pathlib.PurePath(rel).stem}_{i}"), i + 1
        put_aside.add(str(out).lower())
        steps.append([o["bin"], str(f), str(out) if o["bin"] == "folder" else None, size, n, kind])

    for n, r in project.rows.items():
        keep, _ = project.choice(n)
        here = all_here[n]
        if not here:
            count["lost"] += 1                            # removed or moved by an earlier run, or by somebody else
            continue
        count["kept" if keep else "rejected"] += 1
        wish = {k: o["kept" if keep else "rejected"][k] for k in here}
        if keep and set(wish.values()) == {"remove"}:     # never the last file of a kept photo
            wish = {k: "save" if "save" in o["kept"].values() else "leave" for k in wish}
            count["only"] += 1
        folder = ARRANGE[o["arrange"]](r["time"][:10], f"Scene {project.scene_of[n]:03}")
        saved = removed = False
        for k, do in wish.items():
            rel, f, size = here[k]
            if do == "save":
                out = put(folder, f.name, rel)
                steps.append([o["how"], str(f), str(out), size, n, k])
                saved = True
                if k == "raw":                            # what Lightroom knows about a raw file is in a small file beside it
                    side, beside = f.with_suffix(".xmp"), out.with_suffix(".xmp")
                    if size_at(side) is not None:
                        steps.append([o["how"], str(side), str(put(folder, beside.name, rel)), size_of(side), n, "xmp"])
                    elif tells := said(n, keep):
                        steps.append(["stars", json.dumps(tells), str(put(folder, beside.name, rel)), 0, n, "xmp"])
            elif do == "remove":
                remove(f, rel, size, n, k)
                removed = True
                if k == "raw" and size_at(side := f.with_suffix(".xmp")) is not None:
                    remove(side, str(pathlib.PurePath(rel).with_suffix(".xmp")), size_of(side), n, "xmp")
                elif k == "raw" and o.get("labels") and o["bin"] == "folder":
                    steps.append(["label", json.dumps(said(n, keep)), str(pathlib.Path(steps[-1][2]).with_suffix(".xmp")), 0, n, "xmp"])
            if do == "leave" and k == "raw" and o.get("labels") and size_at(f.with_suffix(".xmp")) is None:
                steps.append(["label", json.dumps(said(n, keep)), str(f.with_suffix(".xmp")), 0, n, "xmp"])
        count["saved"] += saved
        count["removed"] += removed and not keep
    merged = [j for j in project.joined.values() if pathlib.Path(j["file"]).exists()] if o.get("joined") and to else []
    for j in merged:
        first = project.rows[j["photos"][0]]
        folder = ARRANGE[o["arrange"]](first["time"][:10], f"Scene {project.scene_of[first['name']]:03}")
        f = pathlib.Path(j["file"])
        steps.append(["copy", str(f), str(put(folder, f.name, j["name"])), size_of(f), None, "joined"])
    if to:
        clash = [s[2] for s in steps if s[0] in ("copy", "move") and (there := size_of(pathlib.Path(s[2]))) is not None and there != s[3]]
        if clash:
            raise No(f"The folder already holds a different file named {pathlib.Path(clash[0]).name}. Choose another folder.")
        base = next(p for p in (to, *to.parents) if p.exists())
        need = sum(s[3] for s in steps if s[0] == "copy" or s[0] == "move" and system.drive(s[1]) != system.drive(to))
        free = shutil.disk_usage(base).free
        if need > free * 0.98:
            raise No(f"There is not enough room on the drive {system.called(to)}: {need / 1e9:.1f} GB needed, {free / 1e9:.1f} GB free.")
    gone = [s for s in steps if s[0] in BINS]
    if gone and o["bin"] == "recycle":
        b, size = bin_of(source), sum(s[3] for s in gone)
        if not b["ok"]:
            raise No(b["why"] + " Choose another way to remove photos.")
        if size > b["room"]:
            raise No(f"The {system.BIN} takes up to {b['room'] / 1e9:.0f} GB, and {size / 1e9:.0f} GB are to be removed. The computer would delete the rest for good. Choose another way to remove photos.")
        if system.WINDOWS and (long := next((s for s in gone if len(s[1]) > 250), None)):
            raise No(f"The path of {pathlib.Path(long[1]).name} is too long for the Recycle Bin. Choose another way to remove photos.")
    by = lambda test: dict(files=len(x := [s for s in steps if test(s)]), size=sum(s[3] for s in x))
    text = json.dumps([o, steps], sort_keys=True)
    return dict(steps=steps, token=hashlib.sha256(text.encode()).hexdigest()[:32],
                sum=dict(count, to=str(to) if to else None, how=o["how"], bin=o["bin"], aside=str(aside), save=by(lambda s: s[0] in ("copy", "move") and s[5] != "joined"), joined=len(merged), stars=by(lambda s: s[0] == "stars")["files"], labels=by(lambda s: s[0] == "label")["files"],
                         remove=by(lambda s: s[0] in BINS), kept_removed=len({s[4] for s in gone if project.choice(s[4])[0]}),
                         example=next((str(pathlib.Path(s[2]).relative_to(to)) for s in steps if to and s[0] in ("copy", "move")), None)))


# ---------- carrying it out
def digest(f, go=lambda n: None):
    h = hashlib.blake2b()
    with open(f, "rb") as s:
        while block := s.read(4 << 20):
            h.update(block)
            go(len(block))
    return h.digest()


def copy(f, to, go=lambda n: None):
    """Copies one file and reads the copy again to be sure that it is the same. Never replaces a file."""
    to.parent.mkdir(parents=True, exist_ok=True)
    if to.exists():
        if digest(to) != digest(f):
            raise OSError(f"{to} already exists and is a different file")
        return go(2 * f.stat().st_size)
    part, h = to.with_name(to.name + ".part"), hashlib.blake2b()
    with open(f, "rb") as s, open(part, "wb") as d:
        while block := s.read(4 << 20):
            h.update(block)
            d.write(block)
            go(len(block))
        d.flush()
        os.fsync(d.fileno())
    if digest(part, go) != h.digest():
        part.unlink()
        raise OSError(f"The copy of {f.name} is not the same as the original")
    shutil.copystat(f, part)
    part.rename(to)


class Finish:
    def __init__(self, project, made, options):
        self.project, self.steps, self.options = project, made["steps"], options
        self.sum, self.stopped, self.error, self.phase, self.over = made["sum"], False, None, "", False
        self.all = sum(2 * s[3] for s in self.steps if s[0] == "copy") or 0
        self.bytes, self.files, self.log, self.begun = 0, 0, [], time.time()
        self.gone, self.moved = {}, {}

    def state(self):
        return dict(phase=self.phase, files=self.files, of=len(self.steps), share=round(self.share(), 4), error=self.error, over=self.over, stopped=self.stopped, seconds=round(time.time() - self.begun), sum=self.sum)

    def share(self):
        copies = sum(s[0] == "copy" for s in self.steps) / max(1, len(self.steps))
        done = self.bytes / self.all if self.all else 1.0
        rest = (len(self.log) - sum(x[0] == "copy" for x in self.log)) / max(1, sum(s[0] != "copy" for s in self.steps))
        return min(1.0, done * copies + rest * (1 - copies)) if not self.over else 1.0

    def add(self, n):
        self.bytes += n

    def did(self, *steps):
        for s in steps:
            self.log.append(s)
            self.files += 1
            if s[5] in ("jpg", "raw") and s[0] in BINS:
                self.gone.setdefault(s[4], []).append(s[5])
            if s[5] in ("jpg", "raw") and s[0] in ("move", "folder"):
                self.moved[self.project.files(s[4])[s[5]]] = s[2]

    def run(self):
        try:
            with place.awake():
                self.work()
        except Exception as e:
            self.error = str(e) or type(e).__name__
        finally:
            self.write()
            self.over = True

    def work(self):
        kind = lambda *names: [s for s in self.steps if s[0] in names]
        self.phase = "copying"
        for s in kind("copy"):
            if self.stopped:
                return
            copy(pathlib.Path(s[1]), pathlib.Path(s[2]), self.add)
            self.did(s)
        self.tell(kind("stars"))
        if self.stopped:
            return
        for s in self.steps:                              # nothing may have changed since the plan was made
            if s[0] in ("move", *BINS) and size_of(pathlib.Path(s[1])) != s[3]:
                raise OSError(f"{pathlib.Path(s[1]).name} has changed or is missing. Nothing was removed.")
        self.phase = "moving"
        for s in kind("move", "folder"):
            if self.stopped:
                return
            f, to = pathlib.Path(s[1]), pathlib.Path(s[2])
            to.parent.mkdir(parents=True, exist_ok=True)
            if system.drive(f) == system.drive(to):
                if to.exists():
                    raise OSError(f"{to} already exists")
                f.rename(to)
            else:
                copy(f, to)
                f.unlink()
            self.did(s)
        self.phase = "removing"
        out = kind("recycle")
        for i in range(0, len(out), 40):
            if self.stopped:
                return
            files = [pathlib.Path(s[1]) for s in out[i:i + 40]]
            before = binned(files[0])
            try:
                recycle(files)
            finally:                                      # also when it fails in the middle: what is gone from the folder is written down
                self.did(*(s for s in out[i:i + 40] if not pathlib.Path(s[1]).exists()))
            if before is not None and binned(files[0]) < before + len(files):
                raise OSError(f"Some files did not reach the {system.BIN}, so removing was stopped.")
        for s in kind("delete"):
            if self.stopped:
                return
            pathlib.Path(s[1]).unlink()
            self.did(s)
        if not self.stopped:
            self.phase = "labelling"
            self.tell(kind("label"))

    def tell(self, steps):
        """Writes the small files for Lightroom. One that exists is never replaced: it may hold the user's own work."""
        for s in steps:
            to = pathlib.Path(s[2])
            to.parent.mkdir(parents=True, exist_ok=True)
            if not to.exists():
                to.write_text(xmp(json.loads(s[1])), encoding="utf-8")
            self.did(s)

    def write(self):
        """What was done, for the program and as a list that the user can open."""
        if not self.log:
            return
        data, now = self.project.data, dt.datetime.now()
        name = f"finish {now:%Y-%m-%d %H-%M-%S}.csv"
        with open(data / name, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["What was done", "File", "Now at", "Bytes"])
            words = dict(copy="Copied", move="Moved", stars="Lightroom file written", label="Lightroom file written", recycle=f"Moved to the {system.BIN}", folder="Moved to the Rejected folder", delete="Deleted for good")
            w.writerows([words[s[0]], "" if s[0] in ("stars", "label") else s[1], s[2] or "", s[3]] for s in self.log)
        end = json.loads(json.dumps(self.project.finished()))
        for n, kinds in self.gone.items():
            end["gone"][n] = sorted({*end["gone"].get(n, []), *kinds})
        end["moved"] |= self.moved
        count = lambda *names: sum(s[0] in names and s[5] != "xmp" for s in self.log)
        end["runs"].append(dict(at=f"{now:%Y-%m-%dT%H:%M:%S}", to=self.sum["to"], copied=count("copy"), moved=count("move"), removed=count(*BINS), bin=self.options["bin"], aside=self.sum["aside"], error=self.error, stopped=self.stopped, log=name))
        part = data / "finished.part"
        part.write_text(json.dumps(end, ensure_ascii=False), encoding="utf-8")
        system.swap(part, data / "finished.json")


def begin(project, options, token, word):
    """Starts what the user confirmed. The list is made again, and it must be the very same one that they saw."""
    made = plan(project, options)
    if made["token"] != token:
        raise No("Something changed since you opened this page. Look at the summary again.")
    if made["sum"]["remove"]["files"] and options["bin"] == "delete" and word != "DELETE":
        raise No("Type DELETE to confirm.")
    if not made["steps"]:
        raise No("There is nothing to do with these options.")
    f = Finish(project, made, options)
    threading.Thread(target=f.run, daemon=True).start()
    return f
