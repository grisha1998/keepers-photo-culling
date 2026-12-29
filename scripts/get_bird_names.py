"""Prepares the bird names for species.py: BioCLIP 2 (MIT) reads the name of each bird once, and only the numbers stay: models/bioclip2/birds.npz.
The birds are in birds.txt, one in a line as "common name: order family genus species": birds of towns, rivers and coasts in Europe, and the 1,000 kinds that are
photographed most in the world (iNaturalist, research grade, December 2026). A line can be added by hand. It needs open_clip_torch; the scan itself does not.
usage: get_bird_names.py [where to write it]"""
import pathlib
import sys

import numpy as np
import open_clip
import torch

HERE = pathlib.Path(__file__).resolve().parent
MODEL = HERE.parent / "models/bioclip2"
WAYS = ("Animalia Chordata Aves {taxa} with common name {name}.", "a photo of Animalia Chordata Aves {taxa} with common name {name}.",
        "a photo of a Animalia Chordata Aves {taxa} with common name {name}, a kind of bird.", "a photo of a {name}.")


def main(to=MODEL / "birds.npz"):
    model, _, _ = open_clip.create_model_and_transforms(f"local-dir:{MODEL.as_posix()}")
    words = open_clip.get_tokenizer(f"local-dir:{MODEL.as_posix()}")
    unit = lambda v: torch.nn.functional.normalize(v, dim=-1)
    birds = [line.split(": ") for line in (HERE / "birds.txt").read_text("utf-8").splitlines() if line.strip()]
    texts = [w.format(name=name, taxa=taxa) for name, taxa in birds for w in WAYS]
    model.to(at := "cuda" if torch.cuda.is_available() else "cpu")
    with torch.inference_mode():
        v = torch.cat([unit(model.encode_text(words(texts[i:i + 256]).to(at)).float()).cpu() for i in range(0, len(texts), 256)])
    v = unit(v.view(len(birds), len(WAYS), -1).mean(1)).numpy()
    np.savez_compressed(to, names=np.array([name for name, _ in birds]), v=v.astype(np.float16), scale=float(model.logit_scale.detach().exp()))
    print(len(birds), "birds,", pathlib.Path(to).stat().st_size, "bytes")


if __name__ == "__main__":
    main(*sys.argv[1:])
