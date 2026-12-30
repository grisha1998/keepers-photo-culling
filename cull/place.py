"""Where things are. Every collection of photos has a folder of its own for what was learned about it; the photos themselves are only read.
The collection is chosen by the environment variable CULL_DATA; without it, it is cull/data, the first collection of the developer. project.json in that folder names the source."""
import collections
import contextlib
import itertools
import json
import os
import pathlib
import time


def note(file):
    """What a small file of notes says; {} when there is none. On Windows it cannot be read in the moment in which a new one takes its place."""
    for wait in (0.02, 0.05, 0.1, 0.3, 1, None):
        try:
            return json.loads(file.read_text("utf-8")) if file.exists() else {}
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


ROOT = pathlib.Path(__file__).resolve().parents[1]         # the program
HOME = pathlib.Path(os.environ.get("KEEPERS_HOME") or ROOT)  # what it keeps on this computer: models, tools and collections; an installed program has them beside it
MODELS, COLLECTIONS = HOME / "models", HOME / "collections"
TOOLS = pathlib.Path(os.environ.get("KEEPERS_BASE") or ROOT) / "tools"       # those that were installed; for a version that needs another ExifTool, first.py says where it is
MAIN = HOME / "cull/data"                                 # the first collection, from before there were others
DATA = pathlib.Path(os.environ.get("CULL_DATA") or MAIN)
CACHE = HOME / "cull/cache" if DATA == MAIN else DATA / "cache"
_project = note(DATA / "project.json")
SRC = pathlib.Path(_project.get("source", DATA))
LATER = float(_project.get("later", DATA == MAIN))      # for a photographer who goes on until it comes out right, later is better; not everybody does, so it can be chosen for each folder
LABELS = HOME / "labels.csv" if DATA == MAIN else DATA / "labels.csv"      # what was said about photos outside the program
RAWS = (".cr3", ".cr2", ".nef", ".arw", ".raf", ".dng", ".orf", ".rw2")
_files = {}


def ours(file):
    """A small model that comes with the program itself and is not downloaded."""
    return ROOT / "models" / file


def settings():
    """What the user chose for the whole program: {"updates": whether to look for new versions}, and with what new folders start: {"later": "Prefer later shots"}"""
    f = HOME / "settings.json"
    return dict(later=(MAIN / "project.json").exists(), updates=True) | (json.loads(f.read_text("utf-8")) if f.exists() else {})


def choose(**more):
    (HOME / "settings.json").write_text(json.dumps(settings() | more), "utf-8")


def file(name):
    """The photo's own file: its JPG, or the raw file of a photo that has no JPG. A collection from several folders keeps the way to each in meta.jsonl."""
    if not _files and (DATA / "meta.jsonl").exists():
        with open(DATA / "meta.jsonl", encoding="utf-8") as f:
            for r in map(json.loads, f):
                _files[r["name"]] = r.get("file") or f"{r['name']}.JPG"
    return SRC / _files.get(name, f"{name}.JPG")


def jpg(name):
    """The picture to look at: the JPG, and for a photo that is only a raw file the picture that meta.py took out of it."""
    f = file(name)
    return CACHE / "raw" / f"{name}.jpg" if f.suffix.lower() in RAWS else f


def ahead(pool, work, items, keep):
    """The results of work(item) in the order of the items, like pool.map, but only as many as keep are made before they are asked for: whole photos are large."""
    items = iter(items)
    waiting = collections.deque(pool.submit(work, x) for x in itertools.islice(items, keep))
    while waiting:
        got = waiting.popleft().result()
        waiting.extend(pool.submit(work, x) for x in itertools.islice(items, 1))
        yield got


@contextlib.contextmanager
def awake():
    """The computer does not go to sleep in the middle of a long work. The screen may turn off."""
    import system
    end = system.stay_awake()
    try:
        yield
    finally:
        end()


def hands(most):
    """How many programs may work side by side on whole photos: not more than most, and two cores and enough memory stay free for the rest of the computer."""
    import system
    return max(1, min(most, (os.cpu_count() or 4) - 2, int(system.memory() / 2e9) - 1))


def sizes(folder):
    """{path in small letters: bytes} of every file in the folder; much faster than asking about each one."""
    out, todo = {}, [str(folder)]
    while todo:
        try:
            with os.scandir(todo.pop()) as rows:
                for r in rows:
                    if r.is_dir(follow_symlinks=False):
                        todo.append(r.path)
                    elif r.is_file(follow_symlinks=False) and not r.name.startswith("._"):      # what a Mac leaves beside every file on a memory card
                        out[r.path.lower()] = r.stat(follow_symlinks=False).st_size
        except OSError:                                   # a folder of Windows itself, or none at all: there is nothing of ours in it
            pass
    return out


def screen(name, how=1):
    """The screen-size copy of a photo, upright; the photo itself where no copies were made."""
    import cv2
    import numpy as np
    copy = CACHE / "view" / f"{name}.jpg"
    return cv2.imdecode(np.fromfile(copy if copy.exists() else jpg(name), np.uint8), how)


def small(shape):
    """How a photo compares with the 6000-pixel ones that all distances in pixels were set on; never above 1."""
    return min(1.0, max(shape[:2]) / 6000)


def raw(name):
    """The camera's raw file beside the photo, or the photo itself when it is nothing else; or None."""
    f = file(name)
    return f if f.suffix.lower() in RAWS else next((r for end in RAWS for r in (f.with_suffix(end.upper()), f.with_suffix(end)) if r.exists()), None)
