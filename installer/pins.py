"""Makes cull/app/needs.json: everything that Keepers downloads the first time it is opened, with the exact address, size and fingerprint of each file.
Run by the developer when a library or a model changes, never by the program. usage: pins.py"""
import concurrent.futures as cf
import hashlib
import json
import pathlib
import re
import struct
import urllib.parse
import urllib.request

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]
MODELS = ROOT / "models"
TORCH = "2.14.1"
# what the program imports, and what those libraries import themselves; the versions are those in requirements.txt, with which everything was tested
LIBRARIES = """annotated-doc annotated-types anyio certifi charset-normalizer click cloudpickle filelock fsspec h11 hf-xet httpcore2 httpx2 huggingface-hub idna jinja2 joblib kernels
markdown-it-py markupsafe mdurl mpmath narwhals networkx numpy onnxruntime opencv-python packaging pillow protobuf psutil pydantic pydantic-core pygments pyyaml rawpy regex requests rich
safetensors scikit-learn scipy setuptools shellingham sympy threadpoolctl timm tokenizers tomlkit torch torchvision tqdm transformers truststore typer typing-extensions typing-inspection
ultralytics ultralytics-platform ultralytics-thop urllib3""".split()
ONLY = dict(nvidia=["colorama", "nvidia-ml-py"], processor=["colorama", "nvidia-ml-py"], mac=["nvidia-ml-py"])
FITS = dict(nvidia=r"-(cp314-(cp314|abi3)|cp3\d+-abi3|py3|py2\.py3)-(win_amd64|none-any|none-win_amd64)\.whl$", mac=r"-(cp314-(cp314|abi3)|cp3\d+-abi3|py3|py2\.py3)-(macosx_1[0-5]_\d+_(arm64|universal2)|none-any|none-macosx_1[0-5]_\d+_(arm64|universal2))\.whl$")
FITS["processor"] = FITS["nvidia"]
HF = "https://huggingface.co/{}/resolve/{}/{}"


def get(url, start=None, end=None, method="GET"):
    r = urllib.request.Request(url, method=method, headers={"User-Agent": "Mozilla/5.0"} | ({"Range": f"bytes={start}-{end}"} if end is not None else {}))
    with urllib.request.urlopen(r, timeout=60) as f:
        return f.headers if method == "HEAD" else f.read()


def versions():
    own = dict(re.findall(r"^([\w.\-]+)==(\S+)$", (ROOT / "requirements.txt").read_text("utf-8"), re.M))
    own = {re.sub(r"[-_.]+", "-", k).lower(): v for k, v in own.items()}
    return own | {"onnxruntime": own["onnxruntime-gpu"], "torch": TORCH, "torchvision": own["torchvision"].split("+")[0]}


def wheel(name, kind, version):
    """{"url", "size", "sha256"} of the file of a library that fits this kind of computer."""
    if kind == "nvidia" and name == "onnxruntime":
        name = "onnxruntime-gpu"
    if name in ("torch", "torchvision") and kind != "mac":
        flavour = "cu130" if kind == "nvidia" else "cpu"
        page = get(f"https://download.pytorch.org/whl/{flavour}/{name}/").decode()
        for link in re.findall(r'href="([^"]+)"', page):
            path, _, print_ = link.partition("#sha256=")
            file = urllib.parse.unquote(path.rsplit("/", 1)[-1])
            if file == f"{name}-{version}+{flavour}-cp314-cp314-win_amd64.whl":
                url = urllib.parse.urljoin("https://download.pytorch.org/", path)
                return dict(url=url, size=int(get(url, method="HEAD")["Content-Length"]), sha256=print_)
        raise SystemExit(f"no {name} {version} for {kind}")
    files = [f for f in json.loads(get(f"https://pypi.org/pypi/{name}/{version}/json"))["urls"] if re.search(FITS[kind], f["filename"]) and not f["yanked"]]
    if not files:
        raise SystemExit(f"no file of {name} {version} fits {kind}")
    best = max(files, key=lambda f: ("cp314-cp314" in f["filename"], "none-any" not in f["filename"], "arm64" in f["filename"], [int(x) for x in re.findall(r"macosx_(\d+)_(\d+)", f["filename"])[-1:] or [(0, 0)] for x in x]))
    return dict(url=best["url"], size=best["size"], sha256=best["digests"]["sha256"])


def print_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(1 << 22):
            h.update(b)
    return h.hexdigest()


def whole(to, url, own=None):
    """A file that is taken as it is. Its fingerprint is that of the file with which the program was tested."""
    f = own or MODELS / to
    size = int(get(url, method="HEAD").get("X-Linked-Size") or get(url, method="HEAD")["Content-Length"])
    if f.stat().st_size != size:
        raise SystemExit(f"{to}: {size} bytes at the source, {f.stat().st_size} here")
    return dict(to=f"models/{to}", url=url, size=size, sha256=print_of(f))


def part(to, url, begins, half):
    """Only the tensors of a safetensors file whose names begin with one of begins: the rest is a part of the model that the program does not use.
    half: kept in 16 bits, as in the version with which everything was tested. Each range is [first byte, last byte]."""
    n = struct.unpack("<Q", get(url, 0, 7))[0]
    head = json.loads(get(url, 8, 7 + n))
    mine = {k: v for k, v in head.items() if k != "__metadata__" and k.startswith(tuple(begins))}
    ranges = []
    for a, b in sorted(v["data_offsets"] for v in mine.values()):
        if ranges and ranges[-1][1] + 1 == a + 8 + n:
            ranges[-1][1] = b + 7 + n
        else:
            ranges.append([a + 8 + n, b + 7 + n])
    from safetensors import safe_open
    h, made, tensors = hashlib.sha256(), 0, {}
    with safe_open(str(MODELS / to), "np") as f:          # the file with which everything was tested tells what must come out
        for k, v in sorted(mine.items()):
            x = f.get_tensor(k)
            tensors[k] = [v["dtype"], v["shape"], v["data_offsets"][0] + 8 + n, {4: "F32", 2: "F16"}[x.dtype.itemsize]]
            h.update(k.encode() + x.tobytes())
            made += x.nbytes
    if not half and any(t[0] != t[3] for t in tensors.values()):
        raise SystemExit(f"{to}: other numbers than published")
    table, at = {}, 0
    for k, (_, shape, _, kind) in tensors.items():        # the size of the file that first.py builds
        size = int(np.prod(shape, dtype=np.int64)) * (4 if kind == "F32" else 2)
        table[k] = dict(dtype=kind, shape=shape, data_offsets=[at, at + size])
        at += size
    head = len(json.dumps(table, separators=(",", ":")).encode())
    return dict(to=f"models/{to}", url=url, size=sum(b - a + 1 for a, b in ranges), ranges=ranges, made=8 + head + -head % 8 + made, sum=h.hexdigest(), tensors=tensors)


def models():
    face = "https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_l.zip"
    sig, dino = (next((MODELS / "hf").rglob(f"models--timm--{n}*/snapshots/*/model.safetensors")).resolve() for n in ("vit_so400m_patch16_siglip_512.v2_webli", "vit_large_patch16_dinov3"))
    depth = "depth-anything/Depth-Anything-V2-Small-hf", "5426e4f0f36572d16453bbda7a8389317b1bef99"
    text = "google/siglip2-so400m-patch16-512", "ceea1cba8130d8271436da4828633198c176a775"
    jobs = [
        lambda: whole("yolo26x-seg.pt", "https://github.com/ultralytics/assets/releases/download/v8.4.0/yolo26x-seg.pt"),
        lambda: whole("geocalib/geocalib-pinhole.tar", "https://github.com/cvg/GeoCalib/releases/download/v1.0/geocalib-pinhole.tar"),
        lambda: whole("birdcull/eye_locator.pth", "https://raw.githubusercontent.com/GabrielWon230446/BirdCull/4a89c874242b7df35b0ffb8d8483f70ce6f0727f/models/eye_locator.pth"),
        lambda: whole("fgaesq/FGAesQ.pt", HF.format("yzc002/FGAesQ", "75df5481b05bf6d086df017aa2fb04be00aa39f9", "FGAesQ.pt")),
        lambda: whole("siglip/model.safetensors", HF.format("timm/vit_so400m_patch16_siglip_512.v2_webli", "273e5aa0ba7bd1d2e878f55688b1af8cdfbf8ee5", "model.safetensors"), sig),
        lambda: whole("dino/model.safetensors", HF.format("timm/vit_large_patch16_dinov3.lvd1689m", "30c1109559f65dea34316b0d4842d35c5771fe11", "model.safetensors"), dino),
        *(lambda f=f: whole(f"depth/v2small/{f}", HF.format(*depth, f)) for f in ("model.safetensors", "config.json")),
        *(lambda f=f: whole(f"siglip2_text/{f}", HF.format(*text, f)) for f in ("tokenizer.json", "config.json")),
        lambda: part("clip/visual.safetensors", HF.format("laion/CLIP-ViT-L-14-laion2B-s32B-b82K", "1627032197142fbe2a7cfec626f4ced3ae60d07a", "open_clip_pytorch_model.safetensors"), ["visual."], True),
        lambda: part("bioclip2/open_clip_model.safetensors", HF.format("imageomics/bioclip-2", "2957b322090f9cb17ae72c71981c7218a28d81e0", "open_clip_model.safetensors"), ["visual."], False),
        lambda: part("siglip2_text/text.safetensors", HF.format(*text, "model.safetensors"), ["text_model.", "logit"], True),
        lambda: dict(to="models/faceid", url=face, size=int(get(face, method="HEAD")["Content-Length"]), take={f: print_of(MODELS / "faceid" / f) for f in ("det_10g.onnx", "2d106det.onnx", "w600k_r50.onnx")}),
    ]
    with cf.ThreadPoolExecutor(6) as pool:
        return list(pool.map(lambda j: j(), jobs))


if __name__ == "__main__":
    v = versions()
    with cf.ThreadPoolExecutor(12) as pool:
        libraries = {kind: list(pool.map(lambda n: wheel(n, kind, v[n]), LIBRARIES + more)) for kind, more in ONLY.items()}
    file = ROOT / "cull/app/needs.json"
    had = json.loads(file.read_text("utf-8"))              # Python, ExifTool, the number of the window and the oldest systems are written there by hand
    needs = had | dict(libraries=libraries, models=models())
    old, new = ({m["to"]: m.get("sum") or m.get("sha256") or m["take"] for m in n["models"]} for n in (had, needs))
    if changed := [k for k in new if k in old and new[k] != old[k]]:
        raise SystemExit(f"{', '.join(changed)}: a model that changes needs a new name, or an installed Keepers takes the one it has for the new one")
    file.write_text(json.dumps(needs, indent=1), "utf-8")
    for kind, files in libraries.items():
        print(f"{kind}: {len(files)} libraries, {sum(f['size'] for f in files) / 1e9:.2f} GB")
    for m in needs["models"]:
        print(f"{m['to']:45} {m['size'] / 1e9:.3f} GB", len(m.get("ranges", [])) or "")
    print(f"models: {sum(m['size'] for m in needs['models']) / 1e9:.2f} GB")
