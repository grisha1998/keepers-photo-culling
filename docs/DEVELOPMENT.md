# Development

How Keepers is built, how to run it from the source, and how to test and package it. To use the program, see the [user guide](USER_GUIDE.md).

## How it is built

- **A small local server** in Python (`cull/app/server.py`, only the standard library) listens on `127.0.0.1:8377`.
- **The pages** are plain HTML, CSS and JavaScript modules in `cull/app/static`, with no framework and no build step.
- **The window** is Microsoft Edge in app mode on Windows, and a small Swift program with a web view on the Mac (`installer/mac/Keepers.swift`).
- **The scan** is a chain of small programs in `cull/`. Each one reads the results of those before it and writes a file of its own, so a scan can be stopped and continued at any point. Two steps run side by side when neither needs the other: one on the graphics card and one on the processor.
- **The decision** is made at the end from those files, without any model (`cull/decide.py`). Changing a rule and deciding again takes about a second.
- **The slider "How many to keep"** does not decide again. `cull/amount.py` gives every photo one place between 0 and 100, from which on it is kept, and 50 is what `decide.py` recommends. The page and the server compare that place with the slider, so a move takes a few milliseconds.

```
photos (only read)
  │
  ▼
the scan, 22 steps         writes collections/NAME/*.jsonl and *.npz
  │
  ▼
decide.py, describe.py     write decisions.json and catalog.json, and amount.py writes order.json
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
| `cull/app/` | The server, the first opening (`first.py`), updates (`update.py`), the scan's manager, Finish, and their tests |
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
python -X utf8 -m unittest test_cull test_measures test_tool test_sets test_finding test_amount
cd app
python -X utf8 -m unittest test_app test_first test_update
```

| File | What is tested |
|---|---|
| `test_cull.py` | Sharpness, scenes, near-duplicates and the rules of the decision |
| `test_measures.py` | The measures, the preference tree and the merging |
| `test_sets.py` | Raw files, exposure brackets, focus stacks, damaged files and the notes of the cameras |
| `test_finding.py` | Search, bird species, people who come back, and views that were photographed again |
| `test_tool.py` | Reading a folder, and running, stopping and continuing the steps |
| `test_amount.py` | The slider: the order in which photos are left out and come back |
| `app/test_app.py` | Decisions, the slider, the library, the server, and every way to finish, on made-up files |
| `app/test_first.py` | The first opening, downloading only what changed, and that nothing of the developer gets into the package |
| `app/test_update.py` | Updates: finding a newer version, preparing it with all that it needs, stopping, a connection that is cut, opening it, and going back |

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
| 9 | Comparing photos of the same scene | `align.py` | Lays every two photos over each other: shift, zoom, turn, light, sharpness, haze, noise, and what moved. In a large landscape only the pairs that matter | OpenCV |
| 10 | | `things.py` | People, vehicles and bags that the edge cuts | YOLO26 |
| 11 | | `strangers.py` | Things at the edge that the other photos do not have | OpenCV |
| 12 | Rating composition and mood | `horizon.py` | How far the photo is from level, and how sure that is | GeoCalib |
| 13 | | `embed.py` | The scene and the mood as numbers, also for the search | SigLIP 2 |
| 14 | | `embed.py dino` | The structure of the picture as numbers | DINOv3 |
| 15 | | `finegrain.py` | Fine differences between similar photos | FGAesQ |
| 16 | | `taste.py` | What people would prefer | `models/taste.npz` |
| 17 | | `signals.py` | The measures that the panel shows | |
| 18 | | `tree.py` | Weighs the measures together, and explains what counted | `models/tree.pkl` |
| 19 | Merging HDR sets, panoramas and focus stacks | `merge.py` | Finds panoramas and focus stacks | OpenCV |
| 20 | | `fuse.py` | Merges the sets. Uses the tools of [Hugin](https://hugin.sourceforge.io) if they are in `tools/hugin`, and OpenCV otherwise | LibRaw, OpenCV |
| 21 | Choosing the keepers | `again.py` | Finds views that were photographed again in another scene | SigLIP 2, OpenCV |
| 22 | | `describe.py` | Decides, and writes everything that the screen shows | |

## The limits of the decision

All of them are at the top of `cull/decide.py`, with a comment. The most important ones:

| Name | Value | Meaning |
|---|---|---|
| `SHARP`, `SOFT` | 1.5, 2.1 | Width of an edge in pixels: sharp up to, soft from |
| `FRAME`, `CONTENT` | 0.02, 0.0008 | A near-duplicate: how far the frame may have moved, and the largest spot that may have changed |
| `EDGE`, `KNEE`, `LOST` | 1.3, 0.2, 4.0 | Sharpness: twice as sharp is worth this much light. From `KNEE` on, where it is seen at once, the rest counts `LOST` more |
| `TOP`, `OVER` | 145, 0.7 | Mean brightness (0 to 255) up to which more light is better, and what each step beyond it costs |
| `SPILT` | 0.3, 3.0 | Burnt-out light that the raw file does not hold either: a price for having it, and for each share of the photo |
| `MIST`, `GRAIN`, `LEAN` | 1.0, 0.3, 0.02 | Haze, noise and a degree of tilt, next to a photo of the same frame |
| `VIEW` | 0.06, 0.12 | The same framing: shift and zoom |
| `CUT` | 0.002, 0.015 | Something cut by the edge, as a share of the photo: usually, and when somebody poses |
| `PEEK` | 0.002 | A stranger's face at the edge |
| `SHUT`, `MORE` | 0.27, 0.11 | Closed eyes: how far down, and how much more than in the other photo |
| `WHITE` | 0.02 | Burnt-out highlights are a flaw from this share of the photo |
| `PRICE` | 3.0 to 0.3 | What each kind of flaw costs, the hardest to repair first |
| `BETTER`, `MOSTLY`, `LIKED` | 1.0, 1.6, 1.0 | Weights of light and focus, with their limit, and of what people prefer |
| `SKEWED` | 0.05 | What a degree of tilt costs in any photo |
| `LINGER`, `PLACE` | 1200, 0.76 | Landscapes of one place are one scene: seconds from one photo to the next, and similarity |
| `FEW`, `GROWS` | 0.9, 0.6 | How many photos of a landscape are kept: 0.9 · n^0.6 |
| `CLOSE`, `OTHER` | 0.93, 0.60 | Landscapes: from `CLOSE` on one of two is enough; below `OTHER` it is a different picture and does not count against the number |
| `MOMENT` | 0.97 | From this similarity on, two bird photos are the same moment |
| `MANY`, `EACH` | 1.2, 0.85 | How many bird photos of a scene and of a burst are kept, times the square root of their number |
| `UNSURE` | 0.5 | Close call |
| `LEAST` (in `amount.py`) | 0.1 | The lowest end of the slider: this share of what is recommended |
| `PULL`, `NEXT` (in `amount.py`) | 20, 20 | Points that a photo loses for looking the same as one that stays, and for each time that the photos of its scene grow e-fold |
| `APART`, `EFFORT` (in `amount.py`) | 2.0, 0.5 | The same between scenes, and what it counts that many photos were taken of one |

One unit of a weight is 10 points of the score for people and places, and about 6.7 for birds.

## The files of a collection

| File | What is in it |
|---|---|
| `project.json` | Where the photos are, the name on the screen, and where the slider stands (`amount`) |
| `review.jsonl` | The user's decisions, stars and approvals. It is only added to |
| `catalog.json`, `decisions.json` | The result: scenes, decisions, reasons and scores |
| `order.json` | The place of every photo on the slider. It is made again when it is missing or older than the catalog |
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

The files from which a few models were prepared: `scripts/get_people_models.py` (kinds of photos for CLIP), `scripts/get_nature.py` (what is a landscape, and what all photos have in common), `scripts/get_text_tower.py` (the part of SigLIP 2 that reads words) and `scripts/get_bird_names.py` (the birds in `scripts/birds.txt`, one per line).

## Making the installers

The version is in `installer/version.txt`. After a change of a library or a model, `installer/pins.py` writes `needs.json` again.

**Windows**, with [Inno Setup 6](https://jrsoftware.org/isinfo.php):

```powershell
python installer\pack.py windows OUT DOWNLOADS
ISCC.exe /DPack=OUT /DVersion=1.3.0 /OFOLDER installer\windows\keepers.iss
```

**Mac**, on a Mac with Apple's command line tools:

```bash
bash installer/mac/build.sh OUT
```

GitHub does the same for every tag that begins with `mac-` (`.github/workflows/mac.yml`), and tries the result: it installs the program, downloads the models, runs the tests, scans a folder of free photos, and takes a trial update in which everything is different, from the published version and from this one. The disk image is the artifact **Keepers** of that run.

Neither installer is signed with a paid certificate.

## Updates and releases

An installed Keepers updates itself (`cull/app/update.py`), and everything can change in an update. Nobody has to install again. A release is made of four files: `Keepers-Setup.exe`, `Keepers.dmg`, and the two that this writes:

```powershell
python installer\pack.py update OUT 1.3.0 Keepers.dmg
```

`Keepers-update.zip` is the code and the small models, the same for Windows and the Mac. `update.json` has the version, the fingerprint of that file, what is new (from `CHANGELOG.md`), what the version needs, and the oldest Windows and macOS. The installed program reads it from the latest release. Upload all four to a draft, and publish it when they are all there.

### What to write for a new version

[CHANGELOG.md](../CHANGELOG.md) is the one place that tells what changed in every version. The program shows the points of a version under **What’s new**, so write them for the people who use it.

1. The number in `installer/version.txt`.
2. In the changelog, a section with the changes, and a row in the table at its top.
3. The line under **What is new** in the README, and the row in the [Hebrew quick start](he/QUICK_START.md).
4. The guides, for every page or button that changed.

`test_update.py` fails when the first three do not fit together.

### What happens after a click on Update

1. The code is unpacked to `updates/VERSION`, beside the scans. The installed program is not changed.
2. The old version starts `first.py --prepare` of the new one, which downloads what is missing and tries all of it, while the old version stays open. What it says about its progress goes to the page. Stopping it, or a cut connection, costs at most the pieces that were on their way.
3. Only now `updates/state.json` names the new version. The program ends, and the `start.py` that was installed opens the new one.
4. When it does not open, the version before it is opened: at once after an error, and after three silent ends.
5. The second time that it opens, `update.tidy()` removes what only older versions needed.

Versions 1.1 and 1.2 do only the first and the third step. Then the new version finds at its start that something is missing, and gets it on the page of the first time, with a way back.

### What can change, and where it goes

| What | How to change it | Where it is on the user's computer |
|---|---|---|
| Code, pages, colours, small models | Just change it | `updates/VERSION` |
| The icon on Windows | `cull/app/icon.ico` | `Keepers.ico` is written again |
| Libraries | `installer/pins.py` writes `needs.json` | `updates/lib-…`. Only wheels that changed are downloaded. The files of the others are linked, and take no room |
| A large model | `installer/pins.py`. **A changed model needs a new file name**, because the older version may still need the old one | `models` |
| Python, ExifTool | `parts` in `needs.json`: address, size, SHA-256 | `updates/python-…`, `updates/exiftool-…` |
| The Mac window (`Keepers.swift`, `Info.plist`, its icon) | Raise `window` in `needs.json`, and give `pack.py update` the `Keepers.dmg` | `Keepers.app` is replaced, or opened from `updates/window-…` when macOS does not allow that |
| The oldest Windows or macOS | `least` in `needs.json` | Older ones are told, and keep their version |
| What the scan finds out | A step that measures something else writes to **a file with a new name**. Raise `MEASURES` in `cull.py`, and scanned folders offer **Scan again** | `collections` |

### Rules that keep every older version able to update

- What is in `update.json` is only added to. Versions 1.1 and 1.2 read `base`, and would ask for a new installation if it were not 1. So `BASE` in `pack.py` stays 1.
- `start.py`, `first.py`, `update.py`, `system.py` and `place.py` of a new version begin in the Python that was installed long ago. They use only what comes with Python, and no newer syntax than that of 3.14.
- A new version has to work in an older Mac window too: it runs in it until the window is replaced.
- An older version may open a collection again after the user went back. So fields in its files are only added, never renamed or given another meaning.
- Old releases stay online. A version that was skipped is not needed, because every update is complete.

### Trying an update before it is published

`installer/trial/newer.py` makes an update in which everything is different, and serves it. The installed Keepers finds it with `KEEPERS_UPDATES`:

```powershell
python installer\trial\newer.py make SHELF 9.9.9 python exiftool library model design
python installer\trial\newer.py serve SHELF
$env:KEEPERS_UPDATES = "http://127.0.0.1:9100"      # and open the installed Keepers from here
```

It can also make updates that must not be taken: `broken`, `gone` and `huge`. The files `speed` and `cut` beside the folder make the line slow or break it. Always try an update from the version that people have, and not only from the last code.
