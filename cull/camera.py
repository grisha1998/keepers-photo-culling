"""What the camera itself wrote down about a photo, whatever its make: where it focused, how it was held, and whether the photo is one of a bracket.
Reads with ExifTool, many files in one go. And the picture that every raw file carries inside, for photos that have no JPG.

    notes(files)         {file: {"foc": [[x, y, w, h], ...], "roll": degrees, "bracket": ..., "stack": ..., "merged": ..., "all": ...}}
    picture(raw, to)     writes the photo that a raw file holds as a JPG"""
import concurrent.futures as cf
import io
import json
import os
import pathlib
import re
import subprocess

import place
import system


def exiftool():
    """How ExifTool is started: the one that comes with the program, or one that is installed on the computer."""
    places = [os.environ.get("KEEPERS_EXIFTOOL", "none"), place.TOOLS / "exiftool/exiftool.exe", place.TOOLS / "hugin/app/Hugin/bin/exiftool.exe"] if system.WINDOWS else [os.environ.get("KEEPERS_EXIFTOOL", "none"), place.TOOLS / "exiftool/exiftool"]
    here = next((str(f) for f in places if pathlib.Path(f).exists()), None)
    return [*([] if system.WINDOWS else ["/usr/bin/perl"]), here] if here else ["exiftool"]


EXIFTOOL = exiftool()
RAWS = place.RAWS
TAGS = ("Make Model Orientation DateTimeOriginal SubSecTimeOriginal ExposureTime FNumber ISO FocalLength ExposureCompensation LensModel LensID ImageWidth ImageHeight ExifImageWidth ExifImageHeight "
        "RollAngle PitchAngle FocusDistanceUpper FocusDistanceLower "
        "AFAreaXPosition AFAreaYPosition AFAreaWidth AFAreaHeight AFImageWidth AFImageHeight FocusLocation FocusFrameSize FocusPixel AFPointPosition "
        "AFAreaXPositions AFAreaYPositions AFAreaWidths AFAreaHeights AFPointsInFocus AFPointsSelected "
        "AEBBracketValue BracketMode AutoExposureBracketing ExposureBracketValue ReleaseMode2 AutoBracketing BurstMode HDR FocusBracketing").split()
LEAST = 3500                  # a picture inside a raw file with a longer side below this is too small to judge sharpness on
TURN = {0: 1, 3: 3, 5: 8, 6: 6}                           # how LibRaw and how EXIF say that the camera was held


def ask(files):
    """What ExifTool says about these files, as it says it."""
    if not files or not pathlib.Path(EXIFTOOL[-1]).exists():
        return []
    r = subprocess.run([*EXIFTOOL, "-json", "-n", "-fast", "-q", "-charset", "filename=utf8", *(f"-{t}" for t in TAGS), "-@", "-"], input="\n".join(map(str, files)), capture_output=True,
                       text=True, encoding="utf-8", errors="replace", **system.QUIET)
    if not r.stdout:
        print("ExifTool said nothing:", r.stderr[:500])
    try:
        return json.loads(r.stdout or "[]")
    except ValueError:
        return []


def numbers(x):
    return [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", str(x))] if x is not None else []


def focus(t, w, h):
    """Where the camera focused, as [x, y, w, h] from the middle of the frame with y up, like Canon writes it. w, h: the picture before it is turned.
    Cameras that only give the number of a point in a table of their own (older Nikons with a mirror) give nothing here."""
    box = None
    if t.get("AFAreaXPosition") is not None and t.get("AFImageWidth"):                             # Nikon Z
        k = w / t["AFImageWidth"]
        box = [t["AFAreaXPosition"] * k, t["AFAreaYPosition"] * k, t.get("AFAreaWidth", 0) * k, t.get("AFAreaHeight", 0) * k]
    elif len(v := numbers(t.get("FocusLocation"))) == 4 and v[0] and (v[2] or v[3]):                # Sony
        k, size = w / v[0], numbers(t.get("FocusFrameSize"))
        box = [v[2] * k, v[3] * k, *((size[0] * k, size[1] * k) if len(size) >= 2 and size[0] else (0, 0))]
    elif len(v := numbers(t.get("FocusPixel"))) == 2 and any(v) and t.get("ExifImageWidth"):        # Fujifilm
        k = w / t["ExifImageWidth"]
        box = [v[0] * k, v[1] * k, 0, 0]
    elif len(v := numbers(t.get("AFPointPosition"))) == 2 and all(0 < x < 1 for x in v):            # Panasonic
        box = [v[0] * w, v[1] * h, 0, 0]
    if box is None or not (0 <= box[0] <= w and 0 <= box[1] <= h):
        return []
    x, y, bw, bh = box
    bw, bh = bw or 0.04 * w, bh or 0.04 * w               # only a point: a box of a usual size around it
    return [[round(x - w / 2), round(h / 2 - y), round(bw), round(bh)]]


def canon(t):
    """(the boxes that were in focus, those that were chosen) from a raw file of Canon; meta.py reads the same from a JPG by itself."""
    x, y, w, h = (numbers(t.get(k)) for k in ("AFAreaXPositions", "AFAreaYPositions", "AFAreaWidths", "AFAreaHeights"))
    on = lambda words: [[int(v[i]) for v in (x, y, w, h)] for i in range(min(map(len, (x, y, w, h)))) if i // 16 < len(words) and int(words[i // 16]) & 65535 & 1 << i % 16]
    return tuple(on(numbers(t.get(k))) for k in ("AFPointsInFocus", "AFPointsSelected"))


def bracket(t):
    """Whether the camera was changing the exposure on purpose from photo to photo. None: it does not say so. False: perhaps, this may be the middle one
    of a set (Nikon only writes how far this photo was moved)."""
    if t.get("BracketMode") == 1 or t.get("AutoExposureBracketing") not in (None, 0) or t.get("AEBBracketValue") or t.get("ReleaseMode2") in (2, 23) or t.get("AutoBracketing") == 1 or t.get("BurstMode") == 2:
        return True
    return bool(t["ExposureBracketValue"]) if t.get("ExposureBracketValue") is not None else None


def note(t):
    out, w, h = {}, t.get("ExifImageWidth") or t.get("ImageWidth") or 0, t.get("ExifImageHeight") or t.get("ImageHeight") or 0
    if w and h and not str(t.get("Make", "")).lower().startswith("canon") and (f := focus(t, w, h)):
        out["foc"], out["foc_of"] = f, [w, h]
    make, model = str(t.get("Make") or "").strip(), str(t.get("Model") or "").strip()
    if model:
        out["camera"] = model if make.split(" ")[0].lower() in model.lower() else f"{make} {model}"
    if isinstance(t.get("RollAngle"), (int, float)):
        out["roll"] = round(float(t["RollAngle"]), 2)
    if (b := bracket(t)) is not None:
        out["bracket"] = b
    if str(t.get("Make", "")).lower().startswith("canon") and t.get("HDR") == 2:
        out["merged"] = True                              # the camera made this picture of several
    if t.get("FocusBracketing") == 1 or t.get("BurstMode") == 3:
        out["stack"] = True                               # the camera moved the focus from photo to photo
    return out


def notes(files, workers=6):
    """The notes of many files, and with "all" everything that meta.py needs of a photo that is only a raw file."""
    files = [str(f) for f in files]
    with cf.ThreadPoolExecutor(workers) as pool:
        rows = [t for part in pool.map(ask, [files[i::workers] for i in range(workers)]) for t in part]
    return {t["SourceFile"].replace("\\", "/").lower(): note(t) | dict(all=t) for t in rows}


def exposure(t):
    """The row of meta.py for a photo without a JPG."""
    text, part = str(t.get("DateTimeOriginal") or ""), re.sub(r"\D", "", str(t.get("SubSecTimeOriginal") or "")) or "0"
    good = re.fullmatch(r"(\d{4}):(\d\d):(\d\d) (\d\d:\d\d:\d\d).*", text)
    num = lambda k, other=0: t[k] if isinstance(t.get(k), (int, float)) else other
    return dict(time=f"{good[1]}-{good[2]}-{good[3]}T{good[4]}.{part}" if good else None, orient=num("Orientation", 1), shutter=num("ExposureTime", 0.01) or 0.01, f=num("FNumber"), iso=num("ISO"),
                focal=num("FocalLength"), bias=num("ExposureCompensation"), lens=str(t.get("LensModel") or "")) | dict(zip(("foc", "sel"), canon(t)))


def picture(raw, to):
    """The photo that a raw file holds, as a JPG: the camera's own one when it is large enough, otherwise developed. Returns (width, height)."""
    import rawpy
    from PIL import Image
    to.parent.mkdir(parents=True, exist_ok=True)
    with rawpy.imread(str(raw)) as r:
        turn, im = TURN.get(r.sizes.flip, 1), None
        try:
            t = r.extract_thumb()
            if t.format == rawpy.ThumbFormat.JPEG:
                im = Image.open(io.BytesIO(t.data))
                if max(im.size) < min(LEAST, 0.9 * max(r.sizes.width, r.sizes.height)):
                    im = None
        except (rawpy.LibRawNoThumbnailError, rawpy.LibRawUnsupportedThumbnailError, OSError):
            pass
        exif = Image.Exif()
        exif[274] = turn
        part = to.with_suffix(".part")
        if im is not None and im.getexif().get(274, 1) == turn:
            part.write_bytes(t.data)                      # exactly as the camera made it
        else:                                             # not turned as the camera was held, or too small
            im = im.convert("RGB") if im is not None else Image.fromarray(r.postprocess(use_camera_wb=True, user_flip=0))
            im.save(part, "JPEG", quality=95, exif=exif)
        size = im.size
    part.replace(to)
    return size
