"""Finds photos by words: "red tram at night", "swans on the river". SigLIP 2 puts texts and photos into one space; the photos are there since the scan
(data/embed_siglip.npz), so only the words are read here. Runs as a program of its own, because the model needs seconds to load and a gigabyte of memory.

    python search.py            reads lines of JSON {"data": folder, "text": words} and answers each with {"photos": [name, ...]}, the best first
    Finder().find(data, text)   the side of the server: starts that program when it is needed and ends it after a few quiet minutes"""
import json
import pathlib
import subprocess
import sys
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import place
import system

MODEL = place.MODELS / "siglip2_text"
QUIET = 300                   # seconds without a question after which the model leaves the memory
NEAR = 0.6                    # a photo fits the words when it is at least so far on the way from the photos that surely do not to the one that does best


def photos(data, kept={}):
    import numpy as np
    file = pathlib.Path(data) / "embed_siglip.npz"
    now = file.stat().st_mtime_ns
    if kept.get("of") != (str(file), now):
        with np.load(file) as z:
            v = z["whole"][:, 0].astype(np.float32)
            kept.update(of=(str(file), now), names=z["names"].tolist(), v=v / (np.linalg.norm(v, axis=1, keepdims=True) + 1e-9))
    return kept["names"], kept["v"]


def reader():
    """words -> their place in the space of the photos."""
    import torch
    from safetensors.torch import load_file
    from tokenizers import Tokenizer
    from transformers import Siglip2TextConfig, Siglip2TextModel
    said = json.loads((MODEL / "config.json").read_text("utf-8")).get("text_config", {})
    with torch.device("meta"):
        net = Siglip2TextModel(Siglip2TextConfig(**said))
    w = {k: v.float() for k, v in load_file(MODEL / "text.safetensors").items() if k.startswith("text_model.")}
    names = set(net.state_dict())
    w = {k if k in names else k.removeprefix("text_model."): v for k, v in w.items()}
    net.load_state_dict(w, strict=False, assign=True)
    if lost := names - set(w):
        for part in {n.rsplit(".", 1)[0] for n in lost if not n.endswith("position_ids")}:
            raise RuntimeError(f"no weights for {part}")
    emb = net.text_model.embeddings if hasattr(net, "text_model") else net.embeddings
    emb.register_buffer("position_ids", torch.arange(64)[None], persistent=False)
    net.eval()
    words = Tokenizer.from_file(str(MODEL / "tokenizer.json"))

    @torch.inference_mode()
    def read(texts):
        ids = torch.zeros(len(texts), 64, dtype=torch.long)
        for i, t in enumerate(texts):
            got = words.encode(t.lower()).ids[:64]
            ids[i, :len(got)] = torch.tensor(got)
        v = net(input_ids=ids).pooler_output
        return (v / v.norm(dim=1, keepdim=True)).numpy()
    return read


def answer(read, data, text):
    """The photos that fit, the best first. The words are read in a few usual sentences. The model's own certainty depends on the words more than on the
    photos, so the best photo here sets the scale; what the model itself calls certain is always in."""
    import numpy as np
    from safetensors import safe_open
    names, v = photos(data)
    with safe_open(str(MODEL / "text.safetensors"), "np") as f:
        scale, bias = float(np.exp(f.get_tensor("logit_scale")).ravel()[0]), float(f.get_tensor("logit_bias").ravel()[0])
    t = read([text, f"a photo of {text}", f"This is a photo of {text}."])
    sure, middle = (1 / (1 + np.exp(-(scale * (v @ t.T) + bias)))).max(1), t.mean(0)
    s = v @ (middle / np.linalg.norm(middle))
    low, top = np.percentile(s, 10), s.max()
    near = (s - low) / max(1e-6, top - low)
    return [names[i] for i in np.argsort(-s) if near[i] >= NEAR or sure[i] >= 0.1]


class Finder:
    def __init__(self):
        self.lock, self.program, self.last = threading.Lock(), None, 0.0

    @property
    def there(self):
        return (MODEL / "text.safetensors").exists()

    def find(self, data, text):
        with self.lock:
            if self.program is None or self.program.poll() is not None:
                self.program = subprocess.Popen([system.PYTHON, "-X", "utf8", "-W", "ignore", str(HERE / "search.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                                stderr=subprocess.DEVNULL, text=True, encoding="utf-8", **system.QUIET)
                threading.Thread(target=self.rest, daemon=True).start()
            self.last = time.time()
            self.program.stdin.write(json.dumps(dict(data=str(data), text=text)) + "\n")
            self.program.stdin.flush()
            line = self.program.stdout.readline()
            self.last = time.time()
            if not line:
                self.program = None
                raise RuntimeError("The search could not start.")
            return json.loads(line)

    def rest(self):
        """Ends the program when nobody has asked for a while."""
        while True:
            time.sleep(20)
            with self.lock:
                if self.program is None or self.program.poll() is not None:
                    return
                if time.time() - self.last > QUIET:
                    self.end()
                    return

    def end(self):
        if self.program is not None and self.program.poll() is None:
            self.program.stdin.close()                    # it ends by itself when nothing more can come
            self.program.wait(10)
        self.program = None


if __name__ == "__main__":
    read = reader()
    for line in sys.stdin:
        q = json.loads(line)
        try:
            out = dict(photos=answer(read, q["data"], q["text"]))
        except Exception as e:
            out = dict(error=f"{type(e).__name__}: {e}")
        print(json.dumps(out), flush=True)
