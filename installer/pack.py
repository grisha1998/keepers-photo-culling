"""Gathers the program, a Python of its own and ExifTool into one folder, from which the installer for Windows or the program for the Mac is made. Nothing of the
developer's own goes in: only the files that are named here.
usage: pack.py windows|mac FOLDER [folder for downloads]
       pack.py update FOLDER [version] [Keepers.dmg]      makes Keepers-update.zip and update.json, which every release needs besides the installers: with them an installed Keepers
                                            updates itself (cull/app/update.py). They are the same for Windows and the Mac. The disk image of the release is needed when its window is newer"""
import ast
import hashlib
import json
import pathlib
import re
import shutil
import sys
import urllib.request
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "cull/app")]
import first

VERSION = (ROOT / "installer/version.txt").read_text("utf-8").strip()
BASE = 1                                                  # stays 1: versions before 1.3 read it, and sent the user to the download page when it was higher. A version gets what it needs by itself, see first.py
NEEDS = json.loads((ROOT / "cull/app/needs.json").read_text("utf-8"))
START = "cull.py meta.py measure.py people.py blinks.py persons.py depth.py species.py align.py things.py strangers.py horizon.py embed.py finegrain.py taste.py signals.py tree.py merge.py fuse.py again.py describe.py " \
        "app/previews.py app/start.py app/first.py app/server.py app/search.py".split()
TRAINING = {"fgaes", "public", "bench"}                    # what taste.py and tree.py need only to learn
MODELS = ("taste.npz", "tree.pkl", "clip/kinds.npz", "clip/nature.npz", "bioclip2/birds.npz", "faceid/face_landmarks_detector_Nx3x256x256.onnx", "faceid/face_blendshapes_v2.onnx")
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


def gather(program, version):
    """The code of Keepers and its small models: what an update brings."""
    for f in modules():
        to = program / f.relative_to(ROOT)
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(f, to)
    (program / "cull/app/needs.json").write_text(json.dumps(NEEDS, indent=1), "utf-8")
    shutil.copyfile(ROOT / "cull/app/icon.ico", program / "cull/app/icon.ico")
    shutil.copytree(ROOT / "cull/app/static", program / "cull/app/static")
    for m in MODELS:
        (program / "models" / m).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / "models" / m, program / "models" / m)
    (program / "version.txt").write_text(version, "utf-8")


def news(version):
    """What the changelog says about a version, in plain sentences: (date, [...])"""
    m = re.search(rf"^## {re.escape(version)}(?: \((.+?)\))?\n(.*?)(?=^## |\Z)", (ROOT / "CHANGELOG.md").read_text("utf-8"), re.M | re.S)
    return (m[1] or "", [re.sub(r"[*`]", "", re.sub(r"\[(.+?)\]\(.+?\)", r"\1", t)).strip() for t in re.findall(r"^- (.+)$", m[2], re.M)]) if m else ("", [])


def update(out, version=VERSION, dmg=None):
    out, (date, said) = pathlib.Path(out).resolve(), news(version)
    window = dict(size=pathlib.Path(dmg).stat().st_size, sha256=hashlib.sha256(pathlib.Path(dmg).read_bytes()).hexdigest()) if dmg else None
    if not dmg and NEEDS["parts"]["mac"]["window"] > 1:
        raise SystemExit("This version has a newer window for the Mac, so the update needs its Keepers.dmg")
    program = out / "update"
    if program.exists():
        raise SystemExit(f"{program} is already there")
    gather(program, version)
    if window:
        (program / "cull/app/window.json").write_text(json.dumps(window), "utf-8")
    with zipfile.ZipFile(out / "Keepers-update.zip", "w") as z:
        for f in sorted(p for p in program.rglob("*") if p.is_file()):
            z.writestr(zipfile.ZipInfo(f.relative_to(program).as_posix(), (2026, 1, 1, 0, 0, 0)), f.read_bytes(), zipfile.ZIP_DEFLATED, 9)
    data = (out / "Keepers-update.zip").read_bytes()
    (out / "update.json").write_text(json.dumps(dict(version=version, date=date, news=said, base=BASE, size=len(data), sha256=hashlib.sha256(data).hexdigest(), needs=first.sizes(NEEDS), least=NEEDS["least"], dmg=window), indent=1), "utf-8")
    print(f"update {version}: {len(data) / 1e6:.1f} MB in {out}")


def fetch(w, folder):
    url, good, f = w["url"], w["sha256"], folder / w["sha256"][:16]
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
    gather(program, VERSION)
    (program / "base.txt").write_text(str(BASE), "utf-8")
    for f in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
        shutil.copyfile(ROOT / f, out / f)
    shutil.copytree(ROOT / "licenses", out / "licenses")
    first.python_from(fetch(NEEDS["parts"][kind]["python"], loads), out / "python")
    for x in NEEDLESS:
        shutil.rmtree(out / "python" / x, ignore_errors=True)
    (program / "tools").mkdir()
    first.exiftool_from(fetch(NEEDS["parts"][kind]["exiftool"], loads), program / "tools/exiftool")
    print(f"{kind} {VERSION}: {sum(f.stat().st_size for f in out.rglob('*') if f.is_file()) / 1e6:.0f} MB in {out}")
    for f in modules():
        print(" ", f.relative_to(ROOT))


if __name__ == "__main__":
    if sys.argv[1] == "update":
        sys.exit(update(*sys.argv[2:5]))
    main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else ROOT / "installer/downloads")
