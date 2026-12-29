# Third-party notices

Keepers' own code is licensed under the [GNU Affero General Public License, version 3](LICENSE). It is built on the work of others. This file lists that work, who made it, and its terms.

> **In short.** The code is free and open source. Some of the AI models that Keepers downloads are **not**: their publishers allow them for non-commercial or research use only, and one is published without any license. Keepers as a whole, with those models, is therefore meant for **personal, non-commercial use**. This is a condition of those models, not an extra condition on Keepers' own code.

## AI models that are downloaded

These files are not in this repository and not in the installers. The first time Keepers is opened, it downloads each one from its publisher, checks its SHA-256 fingerprint, and stores it on your computer. The exact addresses are in [`cull/app/needs.json`](cull/app/needs.json).

| Model | What Keepers uses it for | Publisher | Terms |
|---|---|---|---|
| [YOLO26x-seg](https://github.com/ultralytics/ultralytics) | People, animals and vehicles | Ultralytics | AGPL-3.0 (a commercial license is sold separately) |
| [InsightFace buffalo_l](https://github.com/deepinsight/insightface) | Finding faces, and which faces are the same person | InsightFace | **Non-commercial research purposes only** |
| [BirdCull Eye Locator](https://github.com/GabrielWon230446/BirdCull) | A bird's eye and bill | GabrielWon230446 | Code AGPL-3.0. **The model: non-commercial use only**, because of the data it was trained on |
| [DINOv3 ViT-L/16](https://huggingface.co/timm/vit_large_patch16_dinov3.lvd1689m) | The structure of the picture | Meta, converted by timm | [DINOv3 License](https://ai.meta.com/resources/models-and-libraries/dinov3-license/) |
| [FGAesQ](https://huggingface.co/yzc002/FGAesQ) | Fine differences between similar photos | Its authors | **No license is stated** |
| [CLIP ViT-L/14 (LAION-2B)](https://huggingface.co/laion/CLIP-ViT-L-14-laion2B-s32B-b82K) | The kind of photo | LAION | MIT |
| [SigLIP 2 so400m](https://huggingface.co/google/siglip2-so400m-patch16-512) | Mood, similarity, and search by words | Google | Apache-2.0 |
| [GeoCalib](https://github.com/cvg/GeoCalib) (pinhole) | How far a photo is from level | Computer Vision and Geometry Group, ETH Zurich | Code Apache-2.0, weights [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| [Depth Anything V2 Small](https://huggingface.co/depth-anything/Depth-Anything-V2-Small-hf) | What stands in front of the subject | Its authors | Apache-2.0 |
| [BioCLIP 2](https://huggingface.co/imageomics/bioclip-2) | Bird species | Imageomics Institute | MIT |

## Small models in this repository

| File | Where it comes from | Terms |
|---|---|---|
| `models/faceid/face_landmarks_detector_Nx3x256x256.onnx` | MediaPipe Face Mesh V2 by Google, converted to ONNX by [PINTO0309](https://github.com/PINTO0309/PINTO_model_zoo/tree/main/410_FaceMeshV2) | [Apache-2.0](licenses/Apache-2.0.txt) |
| `models/faceid/face_blendshapes_v2.onnx` | MediaPipe Face Blendshapes V2 by Google, converted to ONNX by [Pelli Instant](https://github.com/Synapsr/Pelli-Instant) | [Apache-2.0](licenses/Apache-2.0.txt) |
| `models/bioclip2/birds.npz` | The names of 1,002 birds as read by BioCLIP 2 (MIT). The list of names, `scripts/birds.txt`, was put together with the help of [iNaturalist](https://www.inaturalist.org)'s public counts of observations | MIT |
| `models/clip/kinds.npz` | Descriptions of kinds of photos as read by CLIP ViT-L/14 of LAION (MIT) | MIT |
| `models/clip/nature.npz` | Trained for Keepers: what is a landscape, as seen by CLIP ViT-L/14 of LAION, and the average of all photos as seen by SigLIP 2. Learned from the photos of FGAesthetics. No photo is in it | See the note below |
| `models/taste.npz`, `models/tree.pkl` | Trained for Keepers. What they learned are preferences in FGAesthetics, a public research dataset for which **no license is stated**. No photo of the dataset is in them | See the note below |

**About `taste.npz`, `tree.pkl` and `nature.npz`.** They hold only numbers: the weights that came out of the training. As their dataset is published for research and without a license, treat these files as being for non-commercial use as well.

## Code that Keepers follows

| Part of Keepers | Based on | Terms |
|---|---|---|
| `scripts/eyes.py` | The eye locator of [BirdCull](https://github.com/GabrielWon230446/BirdCull) | AGPL-3.0 |
| `cull/people.py`, `cull/persons.py` | How [InsightFace](https://github.com/deepinsight/insightface) reads the answers of its face models | MIT |
| `cull/blinks.py` | The order of points in [MediaPipe](https://github.com/google-ai-edge/mediapipe)'s face blendshapes | Apache-2.0 |
| `cull/horizon.py` | Written anew after the published structure of [GeoCalib](https://github.com/cvg/GeoCalib) (Veicht, Sarlin, Lindenberger and Pollefeys, ECCV 2024), so that its weights can be loaded | Apache-2.0 |
| `cull/finegrain.py` | Written anew after the published structure of [FGAesQ](https://huggingface.co/yzc002/FGAesQ), so that its weights can be loaded | – |

## Programs inside the installers

| Program | Terms | Where its license is |
|---|---|---|
| [Python](https://www.python.org) 3.14, built by [python-build-standalone](https://github.com/astral-sh/python-build-standalone) | PSF License | `python/LICENSE.txt` |
| [ExifTool](https://exiftool.org) by Phil Harvey, on Windows together with Strawberry Perl | The same terms as Perl: Artistic License or GPL | `program/tools/exiftool` |

The Windows installer is made with [Inno Setup](https://jrsoftware.org/isinfo.php).

## Libraries that are downloaded

The first opening also downloads these Python libraries from PyPI and PyTorch. Each one brings its own license, in the folder `libraries`, under `NAME.dist-info`. All of them can be used together with AGPL-3.0 code.

| Terms | Libraries |
|---|---|
| AGPL-3.0 | ultralytics, ultralytics-platform, ultralytics-thop |
| Apache-2.0 | hf-xet, huggingface-hub, kernels, opencv-python, packaging, regex, requests, safetensors, timm, tokenizers, transformers |
| BSD | click, cloudpickle, colorama, fsspec, httpcore2, httpx2, idna, jinja2, joblib, markupsafe, mpmath, networkx, numpy, nvidia-ml-py, protobuf, psutil, pygments, scikit-learn, scipy, sympy, threadpoolctl, torch, torchvision |
| MIT and similar | annotated-doc, annotated-types, anyio, charset-normalizer, filelock, h11, markdown-it-py, mdurl, narwhals, onnxruntime, pillow, pydantic, pydantic-core, pyyaml, rawpy, rich, setuptools, shellingham, tomlkit, truststore, typer, typing-inspection, urllib3 |
| MPL-2.0 | certifi, tqdm |
| PSF | typing-extensions |

`rawpy` contains [LibRaw](https://www.libraw.org) (LGPL-2.1 or CDDL-1.0), and `opencv-python` contains FFmpeg (LGPL-2.1). PyTorch for NVIDIA cards contains NVIDIA's CUDA libraries, under NVIDIA's own terms.

## Photos in the documentation

Every photo in the documentation is in the public domain or CC0. The sources are in [docs/images/CREDITS.md](docs/images/CREDITS.md).
