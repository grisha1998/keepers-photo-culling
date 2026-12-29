"""Puts together what people.py and blinks.py need: models/clip (the part of LAION's CLIP ViT-L/14 that sees, and the vectors of the kinds of photos) and
models/faceid (InsightFace's detector and outline, Google's face mesh and expressions), from files that were downloaded before. The words are read here once, with
OpenCLIP (open_clip_torch); the scan needs neither OpenCLIP nor InsightFace. usage: get_people_models.py"""
import pathlib
import shutil

import numpy as np
import open_clip
import torch
from safetensors.torch import save_file

ROOT = pathlib.Path(__file__).resolve().parents[1]
CLIP, FACE = ROOT / "models/clip", ROOT / "models/faceid"
TYPES = {"chaos": "many birds flying in the air filling the whole frame", "flock": "swans and ducks floating on the water",
         "bird": "a close photo of a single bird", "portrait": "a portrait of a person posing for the camera",
         "street": "people walking in a street", "building": "a photo of buildings and architecture",
         "landscape": "a wide view of a city and a river", "interior": "the inside of a church or a museum",
         "night": "a city street at night with lights", "food": "a photo of food or drink",
         "object": "a close photo of an object", "tree": "a decorated christmas market"}


def main():
    CLIP.mkdir(parents=True, exist_ok=True)
    FACE.mkdir(parents=True, exist_ok=True)
    model, _, _ = open_clip.create_model_and_transforms("ViT-L-14", pretrained="laion2b_s32b_b82k")
    with torch.inference_mode():
        v = torch.nn.functional.normalize(model.encode_text(open_clip.get_tokenizer("ViT-L-14")(list(TYPES.values()))).float(), dim=-1)
    np.savez(CLIP / "kinds.npz", names=np.array(list(TYPES)), v=v.numpy())
    save_file({k: t.half().contiguous() for k, t in model.state_dict().items() if k.startswith("visual.")}, str(CLIP / "visual.safetensors"))
    for folder, names in ((pathlib.Path.home() / ".insightface/models/buffalo_l", ("det_10g", "2d106det", "w600k_r50")), (ROOT / "tools/PelliInstant/models", ("face_landmarks_detector_Nx3x256x256", "face_blendshapes_v2"))):
        for n in names:
            if not (FACE / f"{n}.onnx").exists():
                shutil.copy2(folder / f"{n}.onnx", FACE)
    print(sorted(f.name for d in (CLIP, FACE) for f in d.iterdir()))


main()
