<p align="center"><img src="installer/mac/icon.png" width="96" alt=""></p>
<h1 align="center">Keepers</h1>
<p align="center"><b>Chooses the best photos of every scene, and tells you why.</b><br>
Free, open source, and everything runs on your own computer.</p>
<p align="center">
<a href="https://github.com/grisha1998/keepers-photo-culling/releases/latest">Download</a> ·
<a href="docs/QUICK_START.md">Quick start</a> ·
<a href="docs/USER_GUIDE.md">User guide</a> ·
<a href="CHANGELOG.md">What is new</a> ·
<a href="docs/he/QUICK_START.md">עברית</a>
</p>

![The Review page: a photo, close-ups, and the reason for the decision](docs/images/review.jpg)

You come home from a trip with two thousand photos, and most of them are five versions of the same thing. Keepers scans the folder, groups the photos into scenes, decides which ones to keep, and explains every decision. You go over the choice, change what you like, and only then decide what happens to the files.

## What it does

- **Finds what matters in each photo**: people, faces, eyes, birds, what is in focus, and what the edge of the photo cuts.
- **Compares photos of the same scene**: sharpness where it counts, closed eyes, a stranger's face at the edge, light, composition, and what people usually prefer.
- **Decides everything, and hides nothing.** Every photo gets a decision, a reason and a score. Tight decisions are marked **Close call** and come first for review.
- **Keeps as many as you want.** One slider for the whole folder, from only the very best to almost everything.
- **Handles birds and wildlife**: long bursts, one best photo for each moment, and the names of 1,002 species.
- **Keeps sets together**: HDR brackets, panoramas and focus stacks are recognised, kept whole, and merged.
- **Finds photos by words**, by face, by bird or by date.
- **Works with JPG and raw files**: CR3, CR2, NEF, ARW, RAF, DNG, ORF and RW2, and writes stars and colour labels for Lightroom.
- **Is careful with your files.** Scanning only reads. Files move once, at the end, after you confirmed an exact list, and every copy is checked against its original before anything is removed.

| Two photos side by side | The whole folder |
|---|---|
| ![Compare](docs/images/compare.jpg) | ![Library](docs/images/library.jpg) |
| **What was detected** | **What will happen to the files** |
| ![Detected](docs/images/detected.jpg) | ![Finish](docs/images/finish.jpg) |

## Install

| | Windows | Mac |
|---|---|---|
| Download | [`Keepers-Setup.exe`](https://github.com/grisha1998/keepers-photo-culling/releases/latest/download/Keepers-Setup.exe) | [`Keepers.dmg`](https://github.com/grisha1998/keepers-photo-culling/releases/latest/download/Keepers.dmg) |
| Computer | Windows 10 or 11, 64-bit | M1 chip or later, macOS 15 or later |
| Memory | 16 GB | 16 GB |
| Graphics | NVIDIA with 4 GB or more. Without one it runs on the processor, much more slowly | Built in |
| Downloaded once, at the first opening | 11.8 GB (9.8 GB without NVIDIA) | 9.8 GB |
| Free space | 19 GB (13 GB without NVIDIA) | 13 GB |

Keepers has no paid developer signature, so both systems show a warning the first time.

- **Windows**: click **More info**, then **Run anyway**.
- **Mac**: click **Done**, then go to **System Settings › Privacy & Security** and click **Open Anyway**.

Step by step, with pictures: [Installing Keepers](docs/USER_GUIDE.md#2-installing-keepers).

## Use

1. **Choose a folder** and start the scan. A thousand photos take roughly 20 minutes with an RTX 3070.
2. Set **How many to keep** with the slider in the Library, if you want fewer or more than recommended.
3. Go over the scenes in **Review**. `P` keeps, `X` rejects, `Enter` approves and goes on.
4. On **Finish**, choose where the kept photos go and what happens to the rest. The first time, choose **Copy** and **A separate folder**: nothing is deleted.

## What is new

**1.3.0** (30 December 2026): updates bring everything that a new version needs, such as new models, with one click and while you go on working. You can go back to the version before.

What changed in every version, and whether it is worth scanning a folder again: [Changelog](CHANGELOG.md).

## Good to know

- **Privacy.** No photo leaves your computer. There is no account and no statistics. The internet is used only to download the models, and to look for a new version once a day, which you can switch off. [More](SECURITY.md)
- **Updates.** When there is a new version, the home page says so. One click on **Update** gets it with everything that it needs, while you go on working. Your scans and decisions stay, and you can go back to the version before.
- **It can be wrong.** On pairs of photos of people and places it made the same choice as a photographer in 79% of the cases, and with birds it is harder. [The test results, and what is still weak](docs/USER_GUIDE.md#13-how-far-you-can-trust-it)
- **Keep a backup** before you delete anything for good. Keepers comes without any warranty.

## Documentation

| | |
|---|---|
| [Quick start](docs/QUICK_START.md) | One page, enough to begin. Also in [Hebrew](docs/he/QUICK_START.md) |
| [User guide](docs/USER_GUIDE.md) | Every page and every button, how the decisions are made, and troubleshooting |
| [Development](docs/DEVELOPMENT.md) | How it is built, running it from the source, the tests, and making the installers |
| [Changelog](CHANGELOG.md) | All versions in one table, and everything that changed in each of them |
| [Contributing](CONTRIBUTING.md) | How to report a problem or suggest a change |

## License

Copyright © 2026 grisha1998. Keepers' own code is free software under the [GNU Affero General Public License, version 3](LICENSE). You may use it, change it and pass it on. If you pass on a changed version, or let others use it over a network, you have to give them its source under the same license.

**The AI models are not all free in the same way.** Keepers downloads them from their publishers, and some of them allow only non-commercial or research use. One was published without any license. So the program together with its models is for **personal, non-commercial use**. The [third-party notices](THIRD_PARTY_NOTICES.md) list every model and library with its terms.

Keepers stands on the work of many people: [Ultralytics YOLO](https://github.com/ultralytics/ultralytics), [InsightFace](https://github.com/deepinsight/insightface), [BirdCull](https://github.com/GabrielWon230446/BirdCull), [SigLIP 2](https://huggingface.co/google/siglip2-so400m-patch16-512), [DINOv3](https://github.com/facebookresearch/dinov3), [CLIP](https://github.com/mlfoundations/open_clip), [FGAesQ](https://github.com/yzc-ippl/FG-IAA), [BioCLIP 2](https://huggingface.co/imageomics/bioclip-2), [Depth Anything](https://github.com/DepthAnything/Depth-Anything-V2), [MediaPipe](https://github.com/google-ai-edge/mediapipe), [ExifTool](https://exiftool.org), [LibRaw](https://www.libraw.org), [OpenCV](https://opencv.org) and [PyTorch](https://pytorch.org). Thank you.

The photos in the screenshots are in the public domain or CC0: [credits](docs/images/CREDITS.md).
