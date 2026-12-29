"""Fetches only the part of SigLIP 2 that reads text (for the search box of the Library): its tensors are cut out of the published file by byte ranges.
usage: get_text_tower.py"""
import json, pathlib, struct, urllib.request
import numpy as np
from safetensors.numpy import save_file
REPO, ROOT = "https://huggingface.co/google/siglip2-so400m-patch16-512/resolve/main/", pathlib.Path(__file__).resolve().parents[1] / "models/siglip2_text"
def get(name, a=None, b=None):
    r = urllib.request.Request(REPO + name, headers={"User-Agent": "Mozilla/5.0", **({"Range": f"bytes={a}-{b}"} if b is not None else {})})
    with urllib.request.urlopen(r, timeout=120) as f:
        return f.read()
def main():
    ROOT.mkdir(parents=True, exist_ok=True)
    n = struct.unpack("<Q", get("model.safetensors", 0, 7))[0]
    head = json.loads(get("model.safetensors", 8, 7 + n))
    head.pop("__metadata__", None)
    mine = {k: v for k, v in head.items() if k.startswith("text_model.") or k.startswith("logit")}
    lo, hi = min(v["data_offsets"][0] for v in mine.values()), max(v["data_offsets"][1] for v in mine.values())
    print(len(mine), "of", len(head), "tensors,", round(sum(v["data_offsets"][1] - v["data_offsets"][0] for v in mine.values()) / 1e9, 2), "GB, span", round((hi - lo) / 1e9, 2), {v["dtype"] for v in mine.values()})
    out, step = {}, 64 << 20
    spans = sorted((v["data_offsets"][0], v["data_offsets"][1], k) for k, v in mine.items())
    import concurrent.futures as cf
    def tensor(s):
        a, b, k = s
        raw = b"".join(get("model.safetensors", 8 + n + i, 8 + n + min(i + step, b) - 1) for i in range(a, b, step))
        x = np.frombuffer(raw, dict(F32=np.float32, F16=np.float16)[mine[k]["dtype"]]).reshape(mine[k]["shape"])
        return k, x.astype(np.float16) if x.ndim > 1 else x.astype(np.float32)
    with cf.ThreadPoolExecutor(8) as pool:
        for k, x in pool.map(tensor, spans):
            out[k] = x
    save_file(out, ROOT / "text.safetensors")
    for f in ("tokenizer.json", "tokenizer_config.json", "config.json"):
        (ROOT / f).write_bytes(get(f))
    print("ready", sorted(f.name for f in ROOT.iterdir()))
if __name__ == "__main__":
    main()
