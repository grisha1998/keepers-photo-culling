"""Gathers the program, a Python of its own and ExifTool into one folder, from which the installer for Windows or the program for the Mac is made. Nothing of the
developer's own goes in: only the files that are named here. usage: pack.py windows|mac folder [folder for downloads]"""
import ast
import hashlib
import pathlib
import shutil
import sys
import tarfile
import urllib.request
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
VERSION = (ROOT / "installer/version.txt").read_text("utf-8").strip()
PYTHON = "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.14.11%2B20261215-{}-install_only_stripped.tar.gz"
SOURCES = dict(
    windows=dict(python=(PYTHON.format("x86_64-pc-windows-msvc"), "2f672c11688b2da2978d8cdad544ae6b8260e015a913f0890b57855da0d7a69d"),
                 exiftool=("https://sourceforge.net/projects/exiftool/files/exiftool-13.71_64.zip/download", "5f3fbd6803f8e5850aa7c998e3d482b7c3cd6bd2729d642cfa3d7fd85953bd09")),
    mac=dict(python=(PYTHON.format("aarch64-apple-darwin"), "31560ea435133f1f81691492e56a84471e618ce242a835eb87e24c79c57c993c"),
             exiftool=("https://sourceforge.net/projects/exiftool/files/Image-ExifTool-13.71.tar.gz/download", "1311af6c025f3bb998a73c874a29df5684e99b2aa2f6c6cac975fa5d287bff85")))
START = "cull.py meta.py measure.py people.py blinks.py persons.py depth.py species.py align.py things.py strangers.py embed.py finegrain.py taste.py signals.py tree.py merge.py fuse.py again.py describe.py " \
        "app/previews.py app/start.py app/first.py app/server.py app/search.py".split()
TRAINING = {"fgaes", "public", "bench"}                    # what taste.py and tree.py need only to learn
MODELS = ("taste.npz", "tree.pkl", "clip/kinds.npz", "bioclip2/birds.npz", "faceid/face_landmarks_detector_Nx3x256x256.onnx", "faceid/face_blendshapes_v2.onnx")
NEEDLESS = ("Lib/test", "Lib/idlelib", "Lib/ensurepip", "Lib/turtledemo", "include", "libs", "Lib/site-packages", "lib/python3.14/test", "lib/python3.14/idlelib", "lib/python3.14/ensurepip",
            "lib/python3.14/turtledemo", "lib/python3.14/site-packages", "share", "Scripts")


def modules():
    """The files of the program that the first ones need, and those that these need."""
    folders, out, todo = [ROOT / "cull", ROOT / "cull/app", ROOT / "scripts"], set(), [ROOT / "cull" / f for f in START]
    while todo:
        f = todo.pop()
        if f in out:
            continue
        out.add(f)
        for n in ast.walk(ast.parse(f.read_text("utf-8"))):
            names = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module] if isinstance(n, ast.ImportFrom) and n.module else []
            todo += [d / f"{m.split('.')[0]}.py" for m in names for d in folders if m.split(".")[0] not in TRAINING and (d / f"{m.split('.')[0]}.py").exists()]
    return sorted(out)


def fetch(url, good, folder):
    f = folder / good[:16]
    if not f.exists():
        part = f.with_name(f.name + ".part")
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "curl/8"}), timeout=120) as r, open(part, "wb") as w:
            shutil.copyfileobj(r, w)
        part.replace(f)
    if hashlib.sha256(f.read_bytes()).hexdigest() != good:
        raise SystemExit(f"{url} is not the file that is expected")
    return f


def main(kind, out, loads):
    out, loads = pathlib.Path(out).resolve(), pathlib.Path(loads).resolve()
    if out.exists():
        raise SystemExit(f"{out} is already there")
    loads.mkdir(parents=True, exist_ok=True)
    program = out / "program"
    for f in modules():
        to = program / f.relative_to(ROOT)
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(f, to)
    shutil.copyfile(ROOT / "cull/app/needs.json", program / "cull/app/needs.json")
    shutil.copytree(ROOT / "cull/app/static", program / "cull/app/static")
    for m in MODELS:
        (program / "models" / m).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / "models" / m, program / "models" / m)
    (program / "version.txt").write_text(VERSION, "utf-8")
    for f in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
        shutil.copyfile(ROOT / f, out / f)
    shutil.copytree(ROOT / "licenses", out / "licenses")
    with tarfile.open(fetch(*SOURCES[kind]["python"], loads)) as t:
        t.extractall(out, filter="tar")                   # a folder named python
    for x in NEEDLESS:
        shutil.rmtree(out / "python" / x, ignore_errors=True)
    tool, box = fetch(*SOURCES[kind]["exiftool"], loads), out / "exif"
    if kind == "windows":
        with zipfile.ZipFile(tool) as z:
            z.extractall(box)
        inner = next(box.glob("exiftool-*"))
        (inner / "exiftool(-k).exe").rename(inner / "exiftool.exe")
    else:
        with tarfile.open(tool) as t:
            t.extractall(box, filter="data")
        inner = next(box.glob("Image-ExifTool-*"))
        for x in ("t", "html", "config_files", "arg_files", "build_geolocation", "windows_exiftool"):
            shutil.rmtree(inner / x, ignore_errors=True)
    (program / "tools").mkdir()
    inner.rename(program / "tools/exiftool")
    shutil.rmtree(box)
    print(f"{kind} {VERSION}: {sum(f.stat().st_size for f in out.rglob('*') if f.is_file()) / 1e6:.0f} MB in {out}")
    for f in modules():
        print(" ", f.relative_to(ROOT))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else ROOT / "installer/downloads")
