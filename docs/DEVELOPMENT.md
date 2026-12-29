# Development

How Keepers is built, how to run it from the source, and how to test and package it. To use the program, see the [user guide](USER_GUIDE.md).

## How it is built

- **A small local server** in Python (`cull/app/server.py`, only the standard library) listens on `127.0.0.1:8377`.
- **The pages** are plain HTML, CSS and JavaScript modules in `cull/app/static`, with no framework and no build step.
- **The window** is Microsoft Edge in app mode on Windows, and a small Swift program with a web view on the Mac (`installer/mac/Keepers.swift`).
- **The scan** is a chain of small programs in `cull/`. Each one reads the results of those before it and writes a file of its own, so a scan can be stopped and continued at any point. Two steps run side by side when neither needs the other: one on the graphics card and one on the processor.
- **The decision** is made at the end from those files, without any model (`cull/decide.py`). Changing a rule and deciding again takes about a second.

```
photos (only read)
  │
  ▼
the scan, 21 steps         writes collections/NAME/*.jsonl and *.npz
  │
  ▼
decide.py, describe.py     write decisions.json and catalog.json
  │
  ▼
the server and its pages   write your decisions to review.jsonl, which is only added to
  │
  ▼
finish.py                  the only code that moves or deletes photos
```

| Folder | What is in it |
|---|---|
| `cull/` | The steps of the scan, the decision, the training of the two preference models, and the tests |
| `cull/app/` | The server, the first opening (`first.py`), the scan's manager, Finish, and their tests |
| `cull/app/static/` | The pages |
| `cull/app/needs.json` | Every file that the first opening downloads, with address, size and fingerprint |
| `models/` | The small models that belong to the program. The large ones are downloaded |
| `scripts/` | The bird eye locator, and the preparation of a few models |
| `installer/` | What makes `Keepers-Setup.exe` and `Keepers.dmg` |
| `docs/` | The guides |

## Running from the source

You need [Python 3.14](https://www.python.org) (64-bit) and, for the notes of the camera and raw files, [ExifTool](https://exiftool.org) on the path.

The simplest way downloads the libraries and the models by itself, exactly like the installed program. Choose a folder with 19 GB free:

```powershell
git clone https://github.com/grisha1998/keepers-photo-culling
cd keepers-photo-culling
$env:KEEPERS_HOME = "D:\KeepersHome"
python -X utf8 cull\app\start.py
```

On a Mac the server opens in the browser:

```bash
KEEPERS_HOME=~/KeepersHome python3.14 -X utf8 cull/app/start.py
```

`KEEPERS_HOME` is where libraries, models and scans are kept. The next time it opens at once. A change in the pages shows after you reload the page. After a change in Python, start the program again.

To work with an environment of your own instead (Windows with an NVIDIA card):

```powershell
py -3.14 -m venv venv
venv\Scripts\pip install -r requirements.txt --extra-index-url https://download.pytorch.org/whl/cu130
```

### Without the window

With `KEEPERS_HOME` set as above, and `PYTHONPATH` set to its folder `libraries` unless you use an environment of your own:

```powershell
cd cull
python -X utf8 cull.py "D:\Photos\Trip" --name "Trip"       # scan a folder

$env:CULL_DATA = "$env:KEEPERS_HOME\collections\Trip"        # work on that collection
python -X utf8 describe.py                                   # decide again, after a change in decide.py
python -X utf8 fuse.py hdr                                   # merge again: hdr, pano, focus, or nothing for all
```

## Tests

The tests make their own photos and folders, and touch no others. Those that need a downloaded model are skipped when it is not there.

```powershell
cd cull
python -X utf8 -m unittest test_cull test_measures test_tool test_sets test_finding
cd app
python -X utf8 -m unittest test_app test_first
```

| File | What is tested |
|---|---|
| `test_cull.py` | Sharpness, scenes, near-duplicates and the rules of the decision |
| `test_measures.py` | The measures, the preference tree and the merging |
| `test_sets.py` | Raw files, exposure brackets, focus stacks, damaged files and the notes of the cameras |
| `test_finding.py` | Search, bird species, people who come back, and views that were photographed again |
| `test_tool.py` | Reading a folder, and running, stopping and continuing the steps |
| `app/test_app.py` | Decisions, the library, the server, and every way to finish, on made-up files |
| `app/test_first.py` | The first opening, and that nothing of the developer gets into the package |

## The steps of the scan

| # | On the screen | Script | What it does | With |
|---|---|---|---|---|
| 1 | Reading dates and camera settings | `meta.py` | Time, exposure, lens, focus points, brackets; matches raw files to JPGs; puts the photos in order | Pillow, ExifTool |
| 2 | Preparing previews | `app/previews.py` | Smaller copies | Pillow |
| 3 | Finding people, birds and focus | `measure.py` | Subjects and their outlines, a bird's eye and bill, sharpness in 54 areas, light | YOLO26, BirdCull |
| 4 | Checking faces and eyes | `people.py` | Faces, points of the eyes, the kind of photo | InsightFace, CLIP |
| 5 | | `blinks.py` | Eyelids, smile, direction of the eyes | MediaPipe |
| 6 | | `persons.py` | Which faces are the same person | InsightFace |
| 7 | | `depth.py` | Which blurred things really stand in front | Depth Anything V2 |
| 8 | | `species.py` | Kinds of birds | BioCLIP 2 |
| 9 | Comparing photos of the same scene | `align.py` | Lays every two photos over each other: shift, zoom, light, sharpness, and what moved | OpenCV |
| 10 | | `things.py` | People, vehicles and bags that the edge cuts | YOLO26 |
| 11 | | `strangers.py` | Things at the edge that the other photos do not have | OpenCV |
| 12 | Rating composition and mood | `embed.py` | The scene and the mood as numbers, also for the search | SigLIP 2 |
| 13 | | `embed.py dino` | The structure of the picture as numbers | DINOv3 |
| 14 | | `finegrain.py` | Fine differences between similar photos | FGAesQ |
| 15 | | `taste.py` | What people would prefer | `models/taste.npz` |
| 16 | | `signals.py` | The measures that the panel shows | |
| 17 | | `tree.py` | Weighs the measures together, and explains what counted | `models/tree.pkl` |
| 18 | Merging HDR sets, panoramas and focus stacks | `merge.py` | Finds panoramas and focus stacks | OpenCV |
| 19 | | `fuse.py` | Merges the sets. Uses the tools of [Hugin](https://hugin.sourceforge.io) if they are in `tools/hugin`, and OpenCV otherwise | LibRaw, OpenCV |
| 20 | Choosing the keepers | `again.py` | Finds views that were photographed again in another scene | SigLIP 2, OpenCV |
| 21 | | `describe.py` | Decides, and writes everything that the screen shows | |

## The limits of the decision

All of them are at the top of `cull/decide.py`, with a comment. The most important ones:

| Name | Value | Meaning |
|---|---|---|
| `SHARP`, `SOFT` | 1.5, 2.1 | Width of an edge in pixels: sharp up to, soft from |
| `FRAME`, `CONTENT` | 0.02, 0.0008 | A near-duplicate: how far the frame may have moved, and the largest spot that may have changed |
| `STOPS` | 0.125 | From this difference in light the brighter near-duplicate stays |
| `VIEW` | 0.06, 0.12 | The same framing: shift and zoom |
| `CUT` | 0.002, 0.015 | Something cut by the edge, as a share of the photo: usually, and when somebody poses |
| `PEEK` | 0.002 | A stranger's face at the edge |
| `SHUT`, `MORE` | 0.27, 0.11 | Closed eyes: how far down, and how much more than in the other photo |
| `FAULT`, `BETTER`, `LIKED` | 1.5, 0.5, 1.0 | Weights of flaws, of light and focus, and of what people prefer |
| `MOMENT` | 0.97 | From this similarity on, two bird photos are the same moment |
| `MANY`, `EACH` | 1.2, 0.85 | How many bird photos of a scene and of a burst are kept, times the square root of their number |
| `UNSURE` | 0.5 | Close call |

One unit of a weight is 10 points of the score for people and places, and about 6.7 for birds.

## The files of a collection

| File | What is in it |
|---|---|
| `project.json` | Where the photos are, and the name on the screen |
| `review.jsonl` | The user's decisions, stars and approvals. It is only added to |
| `catalog.json`, `decisions.json` | The result: scenes, decisions, reasons and scores |
| `numbers.json` | The number of every scene, which never changes |
| `unread.json` | Files that could not be read |
| `scan.json`, `steps.log`, `logs/` | The state of the scan, and its logs |
| `finished.json`, `finish DATE.csv` | What the Finish page did |
| `cache/`, `merged/` | Smaller copies, and the merged pictures |
| Everything else | The results of the steps |

## Training the preference models

`models/taste.npz` and `models/tree.pkl` learned from [FGAesthetics](https://huggingface.co/datasets/yzc002/FGAesthetics), in which people chose between similar photos. The dataset has no stated license, and is not part of this repository. With it unpacked in `datasets/fgaes`:

```powershell
cd cull
python -X utf8 taste.py --train
python -X utf8 tree.py --train
python -X utf8 public.py check        # the whole process on scenes that nothing learned from
```

`bench.py` compares ways of choosing with the decisions of the person who used a collection.

The files from which a few models were prepared: `scripts/get_people_models.py` (kinds of photos for CLIP), `scripts/get_text_tower.py` (the part of SigLIP 2 that reads words) and `scripts/get_bird_names.py` (the birds in `scripts/birds.txt`, one per line).

## Making the installers

The version is in `installer/version.txt`. After a change of a library or a model, `installer/pins.py` writes `needs.json` again.

**Windows**, with [Inno Setup 6](https://jrsoftware.org/isinfo.php):

```powershell
python installer\pack.py windows OUT DOWNLOADS
ISCC.exe /DPack=OUT /DVersion=1.0.1 /OFOLDER installer\windows\keepers.iss
```

**Mac**, on a Mac with Apple's command line tools:

```bash
bash installer/mac/build.sh OUT
```

GitHub does the same for every tag that begins with `mac-` (`.github/workflows/mac.yml`), and tries the result: it installs the program, downloads the models, runs the tests, and scans a folder of free photos. The disk image is the artifact **Keepers** of that run.

Neither installer is signed with a paid certificate.
