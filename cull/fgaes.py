"""The public FGAesthetics series: people chose between photos of one series. Used to learn what makes the better one better.
natural: photos of one scene. crop: different framings of one photo, so only the composition differs.
    series(part, kind) -> [(series, better, worse, how sure 0.5..1)] with names as in paths()"""
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1] / "datasets/fgaes"
IMAGES = dict(natural=(ROOT / "natural/natural-img/img", "JPG"), crop=(ROOT / "crop/crop-img/img", "jpg"))
PARTS = ("train", "val", "test")


def series(part, kind="natural"):
    out = []
    for line in open(ROOT / f"labels/label/{kind}_{part}.txt"):
        s, i, j, p, *_ = line.split()
        a, b, p = f"{int(s):06d}-{int(i):02d}", f"{int(s):06d}-{int(j):02d}", float(p)
        if p != 0.5:
            out.append((int(s), a, b, p) if p > 0.5 else (int(s), b, a, 1 - p))
    return out


def paths(part, kind="natural"):
    folder, end = IMAGES[kind]
    return {n: folder / f"{n}.{end}" for n in sorted({n for _, a, b, _ in series(part, kind) for n in (a, b)})}
