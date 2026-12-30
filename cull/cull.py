"""One command from a folder of photos to a decision about each of them. The photos are only read; what is found out goes to collections/<name>.
Every step goes on from where it stopped, so it is safe to stop and to start again.
usage: cull.py                      opens the program
       cull.py FOLDER [--name NAME] scans a folder without the program"""
import argparse
import json
import os
import pathlib
import re
import subprocess
import sys
import threading
import time

import meta
import place
import system

ROOT = pathlib.Path(__file__).resolve().parents[1]
HERE, HOME = ROOT / "cull", place.COLLECTIONS
MAIN = pathlib.Path(system.PYTHON)                                      # each step is a program of its own, run by the same Python
# what the user reads, the script, who runs it, and the file that is complete when it has a line for every photo.
# Steps with the same title are one line on the screen.
STEPS = [("Reading dates and camera settings", "meta.py", MAIN, None),
         ("Preparing previews", "app/previews.py", MAIN, None),
         ("Finding people, birds and focus", "measure.py", MAIN, "measure.jsonl"),
         ("Checking faces and eyes", "people.py", MAIN, "people.jsonl"),
         ("Checking faces and eyes", "blinks.py", MAIN, None),
         ("Checking faces and eyes", "persons.py", MAIN, None),
         ("Checking faces and eyes", "depth.py", MAIN, None),
         ("Checking faces and eyes", "species.py", MAIN, None),
         ("Comparing photos of the same scene", "align.py", MAIN, None),
         ("Comparing photos of the same scene", "things.py", MAIN, None),
         ("Comparing photos of the same scene", "strangers.py", MAIN, None),
         ("Rating composition and mood", "horizon.py", MAIN, None),
         ("Rating composition and mood", "embed.py", MAIN, None),
         ("Rating composition and mood", "embed.py dino", MAIN, None),
         ("Rating composition and mood", "finegrain.py", MAIN, None),
         ("Rating composition and mood", "taste.py", MAIN, None),
         ("Rating composition and mood", "signals.py", MAIN, None),
         ("Rating composition and mood", "tree.py", MAIN, None),
         ("Merging HDR sets, panoramas and focus stacks", "merge.py", MAIN, None),
         ("Merging HDR sets, panoramas and focus stacks", "fuse.py", MAIN, None),
         ("Choosing the keepers", "again.py", MAIN, None),
         ("Choosing the keepers", "describe.py", MAIN, None)]
# what must be finished before a step can start; a step that is not here waits for all those before it
AFTER = {"app/previews.py": ["meta.py"], "measure.py": ["meta.py"], "people.py": ["meta.py"], "blinks.py": ["people.py"], "align.py": ["measure.py", "blinks.py"],
         **dict.fromkeys(("persons.py", "depth.py", "species.py", "horizon.py"), ["app/previews.py", "measure.py", "people.py", "blinks.py"]), "things.py": ["align.py"], "merge.py": ["measure.py", "people.py", "blinks.py", "app/previews.py"], "fuse.py": ["merge.py"], "strangers.py": ["app/previews.py", "align.py"],
         **dict.fromkeys(("embed.py", "embed.py dino", "finegrain.py"), ["app/previews.py"])}
GRAPHICS = {"measure.py", "people.py", "persons.py", "depth.py", "species.py", "horizon.py", "things.py", "embed.py", "embed.py dino", "finegrain.py"}      # work on the graphics card, one at a time


MEASURES = 2                                                             # goes up when a version finds out something that folders which were scanned before do not have. A step that measures
                                                                         # differently writes to a file with a new name, so that a second scan measures again; 2: horizon.py


WRITING = threading.Lock()                                               # two notes at once: the second one must see the first


def lines(path):
    return sum(1 for _ in open(path, encoding="utf-8")) if path.exists() else 0


def known():
    """The folders of all collections: the first one, and those that were opened later."""
    return [d for d in [place.MAIN, *sorted(p.parent for p in HOME.glob("*/project.json"))] if (d / "project.json").exists() or (d / "meta.jsonl").exists()]


def about(data):
    """{"source": the folder of the photos, "title": its name on the screen, "hidden": not shown in the list}"""
    said = place.note(data / "project.json")
    source = pathlib.Path(said.get("source") or data)
    return dict(said, source=str(source), title=said.get("title") or named(source), hidden=bool(said.get("hidden")))


def note(data, **more):
    """Writes something down about a collection."""
    file = data / "project.json"
    with WRITING:
        system.save(file, json.dumps(place.note(file) | more, ensure_ascii=False))


def named(source):
    """A name for a folder of photos. The camera's own folder names say nothing, so the folder above them is taken."""
    dull = lambda n: not n or n.lower() == "dcim" or re.fullmatch(r"\d{3}[A-Z0-9_]{5}", n)
    return next((p.name for p in (source, *source.parents) if not dull(p.name)), f"Card {source.drive}" if source.drive else "Photos")


def behind(data):
    """Whether this collection was scanned by a version that found out less than this one, so that a second scan is worth it."""
    done = place.note(data / "scan.json").get("measures") or (2 if (data / "horizon.jsonl").exists() else 1)
    return (data / "catalog.json").exists() and done < MEASURES


def scanned(data):
    """[(file, time)] of the photos that a collection was made of."""
    if not (data / "meta.jsonl").exists():
        return []
    return [(r.get("file") or f"{r['name']}.JPG", r["time"]) for r in map(json.loads, open(data / "meta.jsonl", encoding="utf-8"))]


def photos_in(there):
    """The files that are photos of their own: every JPG, and every raw file without a JPG beside it. there: place.sizes()."""
    jpgs = {f for f in there if f.endswith((".jpg", ".jpeg"))}
    have = {f.rsplit(".", 1)[0] for f in jpgs}
    return jpgs | {f for f in there if f.endswith(place.RAWS) and f.rsplit(".", 1)[0] not in have}


def same(data, source, there):
    """Whether the folder still holds the photos that this collection was made of. A memory card that was used again has the same path and other photos."""
    rows = scanned(data)
    if not rows:
        return True
    here = [r for r in rows if str(source / r[0]).lower() in there]
    if not here:
        return not photos_in(there)
    some = here[::max(1, len(here) // 12)]
    now = meta.when([source / file for file, _ in some])
    return 2 * sum(now[source / file] == time for file, time in some) > len(some)


def fresh(data, source, there):
    """How many photos came into the folder since it was scanned."""
    old = {str(source / file).lower() for file, _ in scanned(data)}
    return sum(f not in old and f" - rejected{os.sep}" not in f for f in photos_in(there))


def collection(source, name=None, there=None):
    """The folder of this collection. The same photos always get the same one."""
    there = place.sizes(source) if there is None else there
    for d in known():
        if pathlib.Path(about(d)["source"]) == source and same(d, source, there):
            return d
    title = name or named(source)
    name = re.sub(r'[<>:"/\\|?*]', "_", name or named(source)).strip(". ") or "Photos"
    data, n = HOME / name, 2
    while data.exists():
        data, n = HOME / f"{name} {n}", n + 1
    data.mkdir(parents=True)
    note(data, source=str(source), title=title + data.name[len(name):], later=place.settings()["later"])      # see place.py
    return data


def mend(data):
    """Cuts off the half row that a scan which was stopped in the middle of writing may have left at the end of a file."""
    for name in ("measure", "pairs", "things", "faint", "strangers", "depth"):
        file = data / f"{name}.jsonl"
        if file.exists() and file.stat().st_size:
            with open(file, "rb+") as f:
                f.seek(max(0, file.stat().st_size - (1 << 20)))
                at, end = f.tell(), f.read()
                if not end.endswith(b"\n"):
                    f.truncate(at + end.rfind(b"\n") + 1)


def ready(i, ended, running):
    """Whether a step can start: what it needs is there, and nothing else keeps the same part of the computer busy."""
    script = STEPS[i][1]
    needs = [k for k, s in enumerate(STEPS) if s[1] in AFTER[script]] if script in AFTER else range(i)
    return ended.issuperset(needs) and all((script in GRAPHICS) != (STEPS[k][1] in GRAPHICS) for k in running)


def end(p):
    system.end(p)


def run(data, tell, hold=None):
    """All the steps, each in a program of its own; one that works on the graphics card and one that does not run side by side.
    tell(number of the step, None) before each one and tell(None, text) when it ends badly. Returns whether it is all done.
    hold: a dict for whoever watches. hold["stop"] = True ends everything; hold["ended"] and hold["running"] = {step: since when} say how far it is."""
    env, hold = os.environ | dict(CULL_DATA=str(data), PYTHONUTF8="1", HF_HOME=str(place.MODELS / "hf"), HF_HUB_OFFLINE="1", PYTORCH_ENABLE_MPS_FALLBACK="1"), hold if hold is not None else {}
    programs, wrong, logs = {}, None, data / "logs"
    ended, running = hold.setdefault("ended", set()), hold.setdefault("running", {})
    logs.mkdir(exist_ok=True)
    mend(data)
    try:
        while True:
            for i, (_, script, python, whole) in enumerate(STEPS):
                if hold.get("stop") or wrong or i in ended or i in running or not ready(i, ended, running):
                    continue
                if whole and lines(data / whole) == lines(data / "meta.jsonl") > 0:
                    ended.add(i)
                    continue
                script, *more = script.split() if not (HERE / script).exists() else [script]
                tell(i, None)
                with open(logs / f"{i}.log", "w", encoding="utf-8") as log:
                    programs[i] = subprocess.Popen([str(python), "-W", "ignore", str(HERE / script), *more], cwd=HERE, env=env, stdout=log, stderr=log, **system.QUIET)
                running[i] = time.time()
            if not programs:
                return not wrong and not hold.get("stop") and len(ended) == len(STEPS)
            time.sleep(0.05)
            for i in [i for i, p in programs.items() if p.poll() is not None]:
                code, since = programs.pop(i).returncode, running.pop(i)
                with open(data / "steps.log", "a", encoding="utf-8") as log:
                    log.write(f"--- {STEPS[i][1]} {time.strftime('%H:%M:%S', time.localtime(since))}, {time.time() - since:.1f} s\n" + (logs / f"{i}.log").read_text("utf-8", "replace"))
                if hold.get("stop") or wrong:
                    continue
                if code:
                    wrong = f"The scan stopped while: {STEPS[i][0]}. Start it again and it continues from this point. Details are in {data / 'steps.log'}"
                elif STEPS[i][1] == "meta.py" and not lines(data / "meta.jsonl"):
                    wrong = "There are no photos in this folder. Keepers reads JPG files and the raw files of Canon, Nikon, Sony, Fujifilm, Olympus, Panasonic and DNG."
                else:
                    ended.add(i)
                if wrong:
                    hold["failed"] = i
                    tell(None, wrong)
            if hold.get("stop") or wrong:
                for p in programs.values():
                    end(p)
    finally:
        for p in programs.values():                       # only when something unexpected ended this function
            end(p)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("folder", nargs="?")
    a.add_argument("--name")
    a = a.parse_args()
    if not a.folder:
        sys.path.insert(0, str(HERE / "app"))
        import server
        return server.main([])
    source = pathlib.Path(a.folder).resolve()
    if not source.is_dir():
        sys.exit(f"There is no such folder: {source}")
    start = time.time()
    if not run(collection(source, a.name), lambda i, text: print(text or f"{i + 1}/{len(STEPS)} {STEPS[i][0]}", flush=True)):
        sys.exit(1)
    print(f"Done in {round(time.time() - start)} s")


if __name__ == "__main__":
    main()
