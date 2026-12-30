# Keepers user guide

Keepers is a desktop program that chooses the best photos of a trip or an event. It scans a folder, divides the photos into scenes, decides for every photo whether to keep or reject it, and explains why. You go over the decisions, correct what is wrong, and at the end confirm what happens to the files.

This is the full guide. For one page that is enough to begin, see the [quick start](QUICK_START.md). What changed in each version is in the [changelog](../CHANGELOG.md).

**Contents**

1. [Principles](#1-principles)
2. [Installing Keepers](#2-installing-keepers)
3. [Home: your folders](#3-home-your-folders)
4. [The scan](#4-the-scan)
5. [Library: all the photos](#5-library-all-the-photos)
6. [Review: scene by scene](#6-review-scene-by-scene)
7. [The details panel](#7-the-details-panel)
8. [Finish: saving and removing](#8-finish-saving-and-removing)
9. [Keyboard shortcuts](#9-keyboard-shortcuts)
10. [How Keepers decides](#10-how-keepers-decides)
11. [Reasons and what they mean](#11-reasons-and-what-they-mean)
12. [HDR, panoramas and focus stacks](#12-hdr-panoramas-and-focus-stacks)
13. [How far you can trust it](#13-how-far-you-can-trust-it)
14. [Privacy, and where things are stored](#14-privacy-and-where-things-are-stored)
15. [Updating and removing](#15-updating-and-removing)
16. [When something does not work](#16-when-something-does-not-work)
17. [Questions and answers](#17-questions-and-answers)
18. [Glossary](#18-glossary)

The photos in the pictures are in the public domain or CC0. Some were blurred or darkened on purpose, so that there is something to choose from ([credits](images/CREDITS.md)).

---

## 1. Principles

1. **Scanning only reads.** No photo is moved, changed or deleted while you scan or review.
2. **Every photo gets a decision.** Nothing is left waiting for you. Where the decision was tight, the scene is marked **Close call** and comes up first for review.
3. **You have the last word.** Your decision overrides every rule, and scanning again does not erase it.
4. **Files move only on the Finish page**, and only after you saw a summary and confirmed it.
5. **Everything is local.** The AI models run on your computer. The photos are not sent anywhere.

---

## 2. Installing Keepers

### What you need

| | Windows | Mac |
|---|---|---|
| Computer | Windows 10 (version 1809 or later) or 11, 64-bit | M1 chip or later |
| System | | macOS 15 or later |
| Memory | 16 GB or more | 16 GB or more |
| Graphics | An NVIDIA card with 4 GB or more. Without one, Keepers runs on the processor, much more slowly | Built into the chip |
| Installer | `Keepers-Setup.exe`, 28 MB | `Keepers.dmg`, 37 MB |
| Downloaded once | 11.8 GB with an NVIDIA card, 9.8 GB without | 9.8 GB |
| Free space | 19 GB with an NVIDIA card, 13 GB without | 13 GB |

AMD and Intel graphics cards are not used. On such a computer Keepers runs on the processor.

The internet is needed only for the one-time download, and for [updates](#15-updating-and-removing).

### Windows

1. Download [`Keepers-Setup.exe`](https://github.com/grisha1998/keepers-photo-culling/releases/latest/download/Keepers-Setup.exe) and open it.
2. If a blue window says **Windows protected your PC**, click **More info** and then **Run anyway**.
3. Choose a folder. The models, the scans and the small copies of your photos are kept in it, so pick a fast drive with enough room.
4. **Create a desktop shortcut** is ticked. Clear it if you do not want one, and click **Install**. No administrator password is needed.
5. Keepers opens. Continue with [The first opening](#the-first-opening).

![The three pages of the installer](images/installer.jpg)

### Mac

1. Download [`Keepers.dmg`](https://github.com/grisha1998/keepers-photo-culling/releases/latest/download/Keepers.dmg), open it, and drag **Keepers** to **Applications**.
2. Open Keepers from Applications. The Mac says that it could not check the program. Click **Done**.
3. Open **System Settings › Privacy & Security**, scroll down, and click **Open Anyway** next to the name Keepers. This happens only once.
4. Continue with [The first opening](#the-first-opening).
5. When the Mac asks whether Keepers may read a folder or a memory card, click **Allow**.

![The first opening on a Mac](images/mac.jpg)

### Why the warning appears

Windows and macOS warn about every program whose maker did not buy a signing certificate. Keepers is a free project and has none. If you would rather not trust a ready-made installer, you can read the code and [build it yourself](DEVELOPMENT.md).

### The first opening

![The page of the first opening](images/setup1.jpg)

The page shows what Keepers found in your computer, how much it will download, and where everything will be kept. On a Mac there is also a button **Choose another folder**, for example to keep the models on an external drive. On Windows you already chose the folder in the installer.

Click **Download and set up**. Under **Models and their licenses** you can see which AI models are downloaded and on what terms. Some of them may be used only for personal, non-commercial purposes.

![The download](images/setup2.jpg)

- You can click **Pause**, close the window, or lose the connection. The download goes on from the same point.
- Every file is checked against its fingerprint before it is used.
- At the end Keepers runs a short check, and then opens the home page.

---

## 3. Home: your folders

![The home page](images/home.jpg)

| | What it is | What it does |
|---|---|---|
| 1 | **Choose a folder** | Picks a folder of photos. The folders inside it are included |
| 2 | **Or paste the path of a folder** | The same, for a path that you copied. Press `Enter` |
| 3 | A folder that was scanned | Click it to open its Library. While it is still being scanned, a click opens the scan |
| 4 | Kept and rejected | What would happen now, with your decisions included |
| 5 | The bar | How many scenes you reviewed. Scenes with a single photo in focus need no review and are not counted |
| 6 | **⋯** | Opens the folder options |

Other things that can appear here:

- **There is a memory card with photos in the computer**, with a button **Scan this card**. It is safer and faster to copy the card to the computer first, and scan the copy.
- **Keepers … is available**, with the buttons **What’s new**, **Later** and **Update**. See [Updating](#15-updating-and-removing).
- **This version finds out more than the one that scanned this folder**, on a folder, with the button **Scan again**. Your decisions stay.
- **N files could not be read and are left alone.** These are damaged or empty files. Point at the line to see their names. Keepers does not show them, move them or delete them.
- **Folder not connected.** The drive is not plugged in. You can still look at the Library, but not finish.
- **Finished.** You carried out the Finish page for this folder.

If you open a folder that was scanned before and has new photos in it, Keepers asks whether to **Scan the new photos** or to **Open without them**. Only the new ones are scanned, and your decisions stay.

### Folder options

![Folder options](images/options.jpg)

| Option | What it does |
|---|---|
| **Name in Keepers** | Changes the name on the screen. The real folder keeps its name |
| **Prefer later shots** | For photographers who repeat a photo until it is right. Among photos that are about as good, the last one is kept. It is off unless you turn it on. Folders that you open from then on start the same way |
| **Remove from list** | Hides the folder. The photos are not touched. If you open the same folder again, its scan and your decisions are still there |
| **Scan again** | Looks for new photos and decides again. Your own decisions stay |

---

## 4. The scan

![A scan that is running](images/scan.jpg)

The page shows the steps, the progress and the time that is left.

- **Stop the scan** stops it. **Continue the scan** goes on from the same point.
- You can close the window. The scan continues, and the computer does not go to sleep in the middle.
- One folder is scanned at a time. Others wait for their turn.

**Which files are read.** JPG files, and raw files of the types CR3, CR2, NEF, ARW, RAF, DNG, ORF and RW2. A raw file next to a JPG with the same name counts as the same photo. A raw file without a JPG is shown through the picture that the camera stored inside it. Other types, such as HEIC, PNG and videos, are ignored.

**How long it takes.** About one second per photo on a Windows computer with an NVIDIA RTX 3070 and the photos on an SSD, plus a minute or two to load the models. A thousand photos take roughly 20 minutes there. On the processor alone it takes many times longer. Two things help: keep the photos on an SSD inside the computer, and close games and other programs that use the graphics card.

---

## 5. Library: all the photos

![The Library page, with numbers](images/library.jpg)

| | What it is | What it does |
|---|---|---|
| 1 | **Library / Review / Finish** | The three pages of a folder |
| 2 | **Search photos…** | Finds photos by what they show. See below |
| 3 | **Photos** | Show all photos, only the kept, only the rejected, or only those that you changed |
| 4 | **Scenes** | Show the close calls, the scenes that you have not reviewed, or those that you have |
| 5 | **Content** | Show people, places, birds, or merge sets (HDR, panorama, focus stack) |
| 6 | **Bird species** | Show one kind of bird. It appears when birds were recognised, up to 12 kinds |
| 7 | **Go to date** | Jumps to a day |
| 8 | **By scene / By date** | Frames the photos of each scene together, or shows them day by day |
| 9 | The count | How many photos pass the filters |
| 10 | The slider | The size of the thumbnails |
| 11 | The title of a scene | Its number, the time, and how many photos are kept. Click it to open the scene in Review |
| 12 | The badge in the corner | ✓ on green is kept, ✕ on red is rejected. **Click it to switch** |
| 13 | **Close call** | The best photos of this scene have almost the same score. Your look matters most here |
| 14 | **?** | The keyboard shortcuts |
| 15 | **How many to keep** | A slider that keeps fewer or more photos of the whole folder. See below |

On a photo you can also see:

- **The number on the right** is the score, from 0 to 100. It compares photos of the same scene only. A photo that is alone in its scene has none.
- **You** marks a decision that you made.
- **HDR, Panorama, Focus stack** mark the photos of a set.
- **Stars**, if you gave any.

A click on a photo opens it in Review. You can also work here with the keyboard alone: the arrow keys move the white frame from photo to photo, `P` keeps, `X` rejects, and `Enter` opens the scene.

### How many to keep

![Fewer photos: 17 of 43 are kept](images/slider.jpg)

This slider sets how much of the folder stays. Move it to the left to keep fewer photos, and to the right to keep more. The frames and the numbers follow while you move it.

- **The middle is what Keepers recommends.** A mark on the line shows where it is, and **Recommended** goes back to it.
- **To the left**, scenes first give up the photos that they can do without: the weaker ones, and those that look like another one that stays. When every scene has one photo left, whole scenes are left out, beginning with those whose photos people usually like less. At the end about a tenth of the recommended photos is left. The line beside the slider tells how many scenes have no kept photo.
- **To the right**, the best of the rejected photos come back. Near-duplicates, photos out of focus and birds with a hidden head never do.
- **A move only adds photos, or only takes some away.** So you can move it back and forth without losing track of what you saw.
- **Your own decisions do not change**, and neither do scenes that you approved. The line beside the slider tells how many photos that is.
- `Ctrl+Z` takes back a move, like any other decision.

Nothing happens to the files. The slider only decides what is kept and rejected, until you go to the Finish page.

> A good way to work: first set the slider so that the number of photos feels right, and then go over the scenes in Review.

### By date

![The photos of a day](images/date.jpg)

**By date** shows the photos of each day in the order in which they were taken, without the frames of the scenes.

### Search

![Searching for an eagle in flight](images/search.jpg)

Describe in English what you are looking for, for example `red tram at night` or `an eagle in flight`, and press `Enter`. The best matches come first. The first search takes some seconds, because a model has to be loaded. The search understands what a photo looks like. It does not read file names.

### Faces

![The photos of one person](images/faces.jpg)

**Faces** at the side shows up to 12 people who appear in several photos. Click a face to see the photos in which it was recognised, and click it again to see everything. A photo in which the face is small, turned away or blurred can be missing. The faces have no names, and they stay on your computer.

---

## 6. Review: scene by scene

![The Review page, with numbers](images/review.jpg)

| | What it is | What it does |
|---|---|---|
| 1 | **‹ 4 of 10 ›** | The previous and the next scene, without approving |
| 2 | Which scenes to go through | See the table below |
| 3 | The scene | Its number, date and time, and how many photos are kept |
| 4 | **Photo / Compare / All** | One photo, two side by side, or the whole scene |
| 5 | **Focus** | Shows on the photo where the camera focused |
| 6 | **Detected** | Shows on the photo what was found in it |
| 7 | The panel button | Shows or hides the details panel |
| 8 | **Approve and go on** | Confirms the decisions of this scene and opens the next one. For a scene that you approved before there is **Reopen**, which marks it as not reviewed. Your decisions stay |
| 9 | The close-ups | **Eyes** for people, **Bird's head** for birds, and **Where the camera focused**. Click one to zoom in there |
| 10 | The strip | All the photos of the scene, with the decision and the score of each |
| 11 | The details panel | Everything about the photo that is shown. See [section 7](#7-the-details-panel) |

If the same view was photographed again in another scene, a link **Same view: Scene N** appears next to the title, so that you can compare the two visits. Nothing is rejected because of it.

**Which scenes to go through**

| Choice | Scenes |
|---|---|
| Not reviewed, close calls first | The usual choice. If you have little time, go through the close calls and stop there |
| Not reviewed, by time | In the order in which they were taken |
| All close calls | Also those that you reviewed |
| Scenes you changed | Where your decision is not the program's |
| Reviewed scenes | Those that you approved |
| All scenes, by time | Everything |

### Compare

![Compare: one photo is kept, and one is rejected](images/compare.jpg)

**Compare** (`C`) puts two photos side by side: one that is kept and one that is rejected, if the scene has both. Above each photo you see the decision, the score and the reason in short.

- The two are zoomed and moved together, so you can compare the same detail in both.
- **Keep** and **Reject** above each photo change its decision.
- **Show details** (`Tab`) chooses which of the two the panel describes.
- Click another photo in the strip to put it in the comparison.

### All

![All the photos of a scene](images/all.jpg)

**All** (`N`) shows the whole scene at once. It is a good way to see whether the kept photo is really the one you like. Double-click a photo to see it alone.

### Zoom

![Zoomed in at the eye](images/zoom.jpg)

`Z`, a double-click or the mouse wheel zooms to full resolution. Drag to move around. When you go to another photo of the scene, the zoom stays in the same place, so you can flip between two photos and see which one is sharper.

### Focus and Detected

![What was detected in a photo](images/detected.jpg)

**Focus** (`F`) draws the focus points that the camera wrote into the file. They are read from Canon, Nikon Z, Sony, Fujifilm and Panasonic files. Other cameras, and photos that went through an editing program, often do not have them. Then the button has nothing to show.

**Detected** (`D`) draws a frame around everything that was found: yellow for faces, and blue for people, birds, vehicles, bags and other things. A dashed white frame marks the main subject. An orange frame marks a flaw: something that the edge of the photo cuts, or a stranger's face.

---

## 7. The details panel

### Decision and score

<img align="right" width="330" src="images/panel_decision.jpg" alt="The upper part of the details panel">

- **The histogram** shows how the light is spread, from dark on the left to bright on the right, with the exposure settings below it.
- **Kept or Rejected**, and who decided: **The software's choice** or **Your choice**.
- **The reason**, in a sentence. [Section 11](#11-reasons-and-what-they-mean) lists all of them.
- **Compare with …** appears on a rejected photo. It opens the kept photo that it lost to.
- **Reject** and **Keep** change the decision. After you changed one, **Use the software's choice** takes it back.
- **Stars**, from 1 to 5, for a kept photo. They are saved for Lightroom if you ask for it on the Finish page.
- **The score** and its place in the scene. The lines on the bar are the other photos of the scene: green for kept, grey for rejected, white for this one.
- **What the score is made of.** Every photo starts at 50. Blue bars add points and orange bars take points away.
- **The sentences below the bars** name the flaws that this photo or another one has.

<br clear="all">

### Detected and photo details

<img align="right" width="330" src="images/panel_detected.jpg" alt="The middle part of the details panel">

- **Kind of photo**: Person, Place, Bird, Flock of birds or Crowd of birds. The rules depend on it.
- **Focus**: Sharp, Borderline, Soft, Head not visible, or Could not be measured.
- **The labels** name what was found. Point at one to see it on the photo. An orange label is a warning, such as something that the edge cuts.
- **Photo details** come from the camera: aperture, shutter speed, ISO, focal length, exposure compensation, lens, time, size, camera, the files and their folder.

<br clear="all">

### Measurements

<img align="right" width="330" src="images/panel_measurements.jpg" alt="The lower part of the details panel">

Everything that was measured in the photo. The white line is this photo, and the grey lines are the other photos of the scene, from the lowest value to the highest. Point at a name to read what it means.

| Group | What is measured |
|---|---|
| **Sharpness** | Blur of the whole frame, the main subject and the eyes, as the width of an edge in pixels. Lower is sharper: up to 1.5 is sharp, from 2.1 is soft |
| **Light** | Brightness, burnt-out highlights, blocked shadows, contrast and colourfulness |
| **People** | Closed eyes, smile, looking away, head turned, loose hair, the number of faces and the largest one |
| **Frame** | Size and place of the main subject, what the edges cut, a stranger's face or a foreign object at the edge, busy edges, leaning lines and tilt |

Only the measures that fit the photo are shown. A landscape has no "Eyes closed".

<br clear="all">

---

## 8. Finish: saving and removing

![The Finish page](images/finish.jpg)

This is the only page that touches your files.

### Your selection

How many photos are kept and rejected, how much room they take, and how many scenes you reviewed. If some scenes are not reviewed, **Review them** takes you there. You can also go on without it. Then the program's choice is used for them.

### Kept photos

You choose separately for the JPG files and for the raw files:

| Option | Meaning |
|---|---|
| **Save to a folder** | They are saved in the folder that you choose below |
| **Leave where they are** | They stay in the scanned folder |
| **Remove** | This kind of file is removed, for example the JPG when you want to keep only the raw file |

When you save to a folder:

| Option | Meaning |
|---|---|
| **Folder** | Where to. **Browse…** opens a window to choose it. It must be outside the scanned folder |
| **Method** | **Copy** leaves the originals in the scanned folder. **Move** takes them out of it |
| **Organise** | One folder, by date (`2026-05-02`), by scene (`Scene 043`), or by date and then scene. An example is shown below the buttons |
| **Also save** | The HDR pictures, panoramas and focus stacks that Keepers merged. With raw files, also star ratings that Lightroom can read, in a small XMP file next to each raw file. A kept photo without stars gets 3 |

### Rejected photos

Here too you choose separately for JPG and raw: **Remove** them, or **Leave where they are**. Removed files go to one of three places:

| Place | What happens |
|---|---|
| **Recycle Bin** (on a Mac, the Trash) | You can restore them until you empty it, and only then the room is freed. Memory cards have none, and the program tells you when that is so |
| **A separate folder** | They move to a folder next to the scanned one, with "Rejected" added to its name. Nothing is deleted |
| **Delete for good** | They cannot be restored. You have to type `DELETE` to confirm. This choice is never remembered for the next time |

> **For the first time, choose Copy and A separate folder.** Nothing is deleted, and you can look at the result in peace.

### Lightroom

With raw files there is one more option: **Write colour labels and keywords next to the raw files**. Kept photos get green, close calls that you did not review get yellow, and rejected photos get red, with the scene number as a keyword. It is off unless you turn it on. An XMP file that already exists is never changed.

### What will happen, and Start

The box on the right lists exactly what is going to be done, with the number of files and their size. **Continue…** shows the same list once more, and only **Start** begins.

![The last question before anything happens](images/confirm.jpg)

![Done](images/done.jpg)

At the end you can open the saved photos, the rejected photos, or the list of all the files and where each one went.

### What protects your photos

1. Exactly what you confirmed is carried out. If anything changed in the meantime, the program stops and asks you to confirm again.
2. The order is fixed. First everything is copied. Then every copy is read again and compared with its original. Only after that are files moved or removed.
3. The first problem stops everything after it.
4. A kept photo never loses its last file.
5. A file that changed since the scan is left alone.
6. An existing file is never overwritten.
7. Videos and all other files in the folder stay where they are.
8. You can stop in the middle and go on later. Every file is either in its old place or in its new one.

Keepers cannot know whether you have another copy of your photos. **Keep a backup before you delete anything for good.**

---

## 9. Keyboard shortcuts

`?` shows this list inside the program. On a Mac, use `⌘` instead of `Ctrl`.

![The shortcuts inside the program](images/shortcuts.jpg)

| Key | What it does | Where |
|---|---|---|
| `P` | Keep the photo | Library, Review |
| `X` | Reject the photo | Library, Review |
| `Space` | Switch between keep and reject | Library, Review |
| `U` | Go back to the software's choice | Library, Review |
| `1` to `5` | Give stars to a kept photo. `0` removes them | Library, Review |
| `Ctrl+Z` | Undo the last decision, or the last move of the slider | Library, Review |
| `←` `→` | Previous or next photo | Library, Review |
| `↑` `↓` | Move between rows | Library |
| `Enter` | Open the photo in its scene | Library |
| `Enter` | Approve the scene and go to the next one | Review |
| `PgUp` `PgDn` | Previous or next scene, without approving | Review |
| `Z`, double-click, mouse wheel | Zoom | Review |
| `E` / `C` / `N` | One photo / compare two / all photos of the scene | Review |
| `Tab` | Switch the panel to the other photo in Compare | Review |
| `F` / `D` | Focus points / what was detected | Review |
| `I` | Show or hide the details panel | Review |
| `G` | Back to the Library | Review |

---

## 10. How Keepers decides

### Scenes

A **scene** is a run of photos of the same thing. Two photos in a row belong to the same scene if at most one second passed between them, if at most 6 seconds passed and they look alike, or if at most a minute passed and they look very much alike.

**Landscapes** are joined over a longer time. Somebody who photographs a sunrise walks a little, waits for the light, and changes the direction. So photos of nature that show the same place belong to one scene as long as no more than 20 minutes pass from one to the next.

Photos are compared only with others of their scene. A photo that is alone in its scene is kept.

### The main subject

In every photo Keepers looks for the main subject. What counts is how close it is to the focus point, how large and how central it is, and whether it stays through the whole scene. Sharpness is left out on purpose, so that a blurred subject does not disappear.

Sharpness is then measured where it matters: at the eyes of a person, at the head and the eye of a bird, and in the sharp areas of a landscape. A sharp landscape with blurred people in front of it counts as sharp.

### The order of the rules

The first rule that fits decides.

| | The rule | The result |
|---|---|---|
| 1 | You decided about it yourself | Your decision |
| 2 | It is the camera's own HDR picture, and Keepers merged the same exposures again | Rejected |
| 3 | It is part of an HDR set, a panorama or a focus stack | The whole set is kept |
| 4 | It is a photo of birds | The rules for birds, below |
| 5 | It has a better near-duplicate | Rejected |
| 6 | Another photo with the same framing has a higher score | Rejected |
| 7 | It is a landscape, and enough photos of this place are kept that are better or show more | Rejected |
| 8 | Everything else | Kept |

### People and places

**Near-duplicates** are two photos of the same frame, with nothing entering, leaving or moving. One of them stays, and everything about them is weighed together: sharpness, light, haze, noise and tilt.

**What cannot be repaired counts the most.** A photo that is a little dark or a little tilted is repaired in seconds in Lightroom. A photo that is out of focus is not. So every flaw has a price, by how hard it is to repair:

| | The flaw | Can it be repaired? | Price |
|---|---|---|---|
| 1 | Closed eyes | No | 30 points |
| 2 | A stranger's face at the edge | Hardly | 25 |
| 3 | The person is less sharp, although the camera focused on them | No | 20 |
| 4 | A person or a vehicle cut by the edge | Sometimes, by cropping | 15 |
| 5 | Less sharp at the focus point | Hardly | 10, and more the softer it is |
| 6 | Light that is burnt out, also in the raw file | No | 8, and more the larger it is |
| 7 | Haze, or the sun in the lens | Partly | Up to 10 |
| 8 | Darker | Easily, up to a point | 3, and more the darker it is |
| 9 | Noise | Mostly | 3 for a clear difference |
| 10 | Tilt | In a second | Half a point for each degree |

**The brighter photo does not simply win.** A little more light does not make up for a visible loss of focus. Much more light does make up for a loss that is hardly seen. Beyond a normal brightness, more light is no advantage at all.

Flaws are checked against other photos with the same framing. In a crowd, people who are cut by the edge are part of the scene and do not count.

**One photo of each framing is kept**, the one with the highest score. A different framing, closer or from another angle, is a view of its own. That is why several photos of one scene can be kept.

### Landscapes

In a landscape almost every step gives a new framing, so the rule above would keep nearly everything. For photos of nature in which nobody poses, one more rule therefore applies: **only the best few photos of a place are kept, and they have to differ from each other.**

- The first one is the photo with the highest score. Each of the next ones is chosen for being good and for showing something else: other light, another direction, another foreground.
- The number grows slowly with the number of photos: about 5 out of 16, and about 14 out of 100. The slider **How many to keep** makes it smaller or larger.
- A really different picture does not count against this number, and is kept.

### Birds

With birds there are often hundreds of photos, moment after moment. So the best photo of each moment is kept:

1. A photo with a soft head and body is rejected, unless the whole scene is soft. Then one stays.
2. The others get a score from three things of about equal weight: how sharp the head is, how well it can be seen, and what people prefer.
3. From the highest score down, a photo is kept if it shows a different moment, is not much weaker than the best one, and there are not enough already. Out of 100 photos of one scene, up to 12 are kept.

### The score

The score goes from 0 to 100, and every photo starts at 50. **It compares only photos of the same scene.** 60 in one scene is not better than 55 in another.

| Part | Points | What it is |
|---|---|---|
| **People and places** | | |
| Flaws | 0 and down | The prices above, for each kind of flaw once |
| Light and focus | −16 to +16 | Next to the photos with the same framing |
| Tilt | 0 to −7 | Half a point for each degree, if it is surely tilted |
| What people prefer | −20 to +20 | A model that learned from choices that people made between similar photos |
| Taken later | 0 to +10 | Only if **Prefer later shots** is on |
| **Birds** | | |
| Sharpness of the head | about −17 to +17 | Including the rim of the eye |
| Head visible | about −17 to +17 | How clearly the head can be seen |
| What people prefer | about −17 to +17 | Empty space, or a blurred bird in front, lowers it |

**Close call** appears when the gap between the last photo that stayed and the first that went out is smaller than about 5 points, or about 3 for birds. The choice really could have gone either way.

### Fewer or more

The rules above say what Keepers recommends: the middle of the slider **How many to keep**. For every other place on it, Keepers puts all the photos of the folder in one order.

- **What goes first.** In each scene the photos are put in order by their score. The score is lowered by up to 20 points, the more a photo looks like one that stays, and it is lowered further for every photo that the scene already has. So a scene gives up its second view of the same thing before another scene gives up something different.
- **Which scenes go first.** Scores compare only photos of one scene, so they say nothing here. Two other things count: how much people usually like such a picture, by two models that learned it from choices of people, and how many photos you took of it, because that says that it mattered to you. A scene that looks like another one that stays goes earlier. A photo that is alone in its scene and out of focus goes before everything else.
- **What comes back.** Photos that were rejected because better ones of this place, this moment or this framing are kept, and photos with a flaw, such as closed eyes or something cut off. The best come first.
- **Sets stay together.** The photos of an HDR set, a panorama or a focus stack are kept or left out as one.

---

## 11. Reasons and what they mean

| Kept | Meaning |
|---|---|
| **Best of its framing** | The highest score among the photos with this framing |
| **Only photo of this scene** | There is nothing to compare it with. If it may be out of focus, the panel says so |
| **Another strong moment** | A different moment from the other photos that were kept |
| **Part of an HDR set / a panorama / a focus stack** | The photos of a set are always kept together |
| **You chose to keep more photos** | The slider **How many to keep** is to the right of the middle. The panel says why the photo is rejected at the recommended amount |

| Rejected | Meaning |
|---|---|
| **You chose to keep fewer photos** | The slider **How many to keep** is to the left of the middle. At the recommended amount the photo is kept. The panel names the photo that stays for this scene, or says that the whole scene was left out |
| **Near-duplicate** | Almost the same picture as another one that is kept |
| **A better photo has this framing** | Another photo with the same framing has a higher score |
| **You kept another photo of this framing** | You chose another one, so this one is not needed |
| **Better photos of this place are kept** | It is a landscape, and photos of the same place are kept that are better or show more. The panel names the most similar one |
| **You kept a similar photo of this place** | The same, and the similar one was your choice |
| **Eyes closed** | The eyes are closed here and open in another photo |
| **Stranger's face at the edge** | A stranger's face shows at the edge of the frame |
| **Something cut off at the edge** | The edge cuts a person or a vehicle, and another photo does not have this |
| **Person is less sharp** | The person is sharper in another photo |
| **Less sharp** | Another photo is sharper where the camera focused |
| **Highlights burnt out** | Another photo has the same framing, and its bright parts still hold detail |
| **Darker** | Another photo has the same framing and is brighter, without losing anything for it |
| **Enough moments are kept** | Other moments of this bird scene are already kept |
| **Head not visible** | The bird's head is hidden or turned away |
| **Out of focus** | The subject is not sharp |
| **Camera's HDR version** | The camera merged this one, and Keepers has its own version |

---

## 12. HDR, panoramas and focus stacks

Keepers recognises photos that belong together, keeps all of them, and merges them into one picture. The originals do not change. The merged picture appears at the end of the strip as **Merged by Keepers**, and on the Finish page you can save it with your kept photos.

**HDR**: the same view with different exposures. Whatever moved between the exposures is taken from one of them only, so that nobody appears twice.

![A merged HDR picture](images/hdr.jpg)

**Panorama**: photos taken within 25 seconds that overlap, with the same zoom and similar light.

![A merged panorama](images/panorama.jpg)

**Focus stack**: photos of one frame, focused at different distances. The result is sharp from front to back.

If the parts do not fit well enough, there is no merged picture, and the photos are still kept as a set. Sometimes two photos that only overlap are taken for a panorama. Then both are kept, and you can reject one yourself.

The merged pictures are a good start, not a replacement for merging by hand in Lightroom or in a panorama program.

---

## 13. How far you can trust it

Keepers saves work. It does not have your eye. These are the results of our tests, on photos that it had not learned from:

| What was tested | Result |
|---|---|
| Pairs of photos of people and places, against the choice of one photographer (264 pairs) | The same choice in 79%. What sharpness is worth next to light was set with 31 of these pairs |
| Pairs of similar photos from a public dataset, two groups | The same choice as people in 70% and 84% |
| 893 public scenes, two groups | The photo that people preferred was kept in 89% and 93%. A random choice that keeps as many gives 82% and 80% |
| The slider **How many to keep** on the same scenes, halfway to the left | It keeps 44% of the photos, and the one that people preferred stays in 71% of the scenes. A random choice gives 55% |
| Closed eyes, 600 public faces | 99% right |
| Smile, 800 public faces | 90% right |

When Keepers chose differently, most of the time an almost identical photo stayed instead.

**What is still weak**

- **Birds are harder** than people and places. Taste there depends on the pose and the moment.
- **A bird photo that is much too dark** can be kept as another strong moment, if its head is sharp.
- **Faces in profile** are measured less well.
- **Small things at the edge**, such as a hat or a bag, are not always found.
- **A detail that makes a photo special** is something the program does not understand. It only knows how photos usually compare.
- **Bird species** come from a list of 1,002 birds from all over the world. A bird that is not on the list gets a similar name or none. The names help to find photos. They are not a scientific identification.
- **Far to the left of the slider, taste decides.** Which scene matters to you is something the program can only guess. In a test with the scenes of one photographer, the photos that it left out below the middle were hardly better chosen than by chance. Mark the photos that you must have as kept, and then move the slider: what you decided stays.
- **Two scans are not exactly alike.** If you scan a large folder from the start again, a few decisions between nearly identical photos can change.
- **Focus points** were tested on whole folders only with Canon, and on sample files with other makes.
- **On a Mac** the program was tested on an M2 Pro computer in the cloud with a small folder of photos.

---

## 14. Privacy, and where things are stored

- The scan, the search and the merging run on your computer. No photo, face or decision is sent anywhere.
- There is no account, no statistics and no advertising.
- Keepers goes online only to download the models and the libraries, from their publishers: GitHub, Hugging Face, PyTorch and PyPI, and to look for a new version on its page on GitHub, once a day. Nothing about you or your photos is sent. You can switch this off with **Updates**, at the bottom of the home page.
- The window talks to a small server inside your computer (`127.0.0.1`). It cannot be reached from other computers.

Everything is in one folder: on Windows the one that you chose in the installer, and on a Mac `Library/Application Support/Keepers` in your home folder, or the one that you chose.

| Folder or file | What is in it |
|---|---|
| `collections` | For every scanned folder: the results, your decisions, small copies of the photos and the merged pictures |
| `models`, `libraries` | What was downloaded |
| `updates` | Newer versions of the program, and what they need besides |
| `app.log` | The log of the program |

**To back up your decisions**, copy the folder `collections`. The file `review.jsonl` in each collection is the one with your decisions.

---

## 15. Updating and removing

### Updating

Once a day, Keepers looks on its page on GitHub for a newer version. When there is one, the home page says **Keepers … is available**, and how much will be downloaded:

- **What’s new** lists the changes. Those of all versions are in the [changelog](../CHANGELOG.md).
- **Update** gets the new version with everything that it needs, such as another AI model. Only what is different from your version is downloaded, usually about 7 MB. There is no installer and no warning, and you never have to go back to the download page.
- **Later** hides the line for a week.

While it is prepared, the line shows how far it is, and you can go on working in Keepers. **Stop** ends it. What was downloaded stays, and the next click on **Update** goes on from there, also after the connection was cut or the computer was turned off.

When everything is there and was tried on your computer, the new version opens by itself, which takes a few seconds. If you went to another page meanwhile, Keepers does not interrupt you: the home page says **Keepers … is ready**, with the button **Open it now**, and otherwise it opens the next time. The models, the scans and your decisions stay. An update cannot begin, and a new version is not opened, while a scan is running.

**If something goes wrong, nothing changes.** When a file does not arrive, there is not enough room, or the new version does not start on your computer, the home page says why, and you go on with the version that you have. If a version stops working later, the one before it opens instead.

**To go back**, click **Updates** at the bottom of the home page, and then **Go back to …**. The scans and your decisions stay. The next new version is offered by itself. To get the same one again, click **Updates** and **Look now**. After a new version was opened for the second time, Keepers removes what only the older one needed. You can still go back, and Keepers downloads that part again. On a Mac there is no way back after an update that brought a new Keepers app.

**Updates** also looks for a new version now, or switches off looking for one. The number of your version is next to it. The list of programs in Windows and **About Keepers** on a Mac can show an older number, the one that you installed.

When a new version needs a newer Windows or macOS than the one that you have, the home page says so, and you go on with your version.

**Folders that you scanned before.** A new version can find out more about photos than the one that scanned a folder. Then the folder says so on the home page, with the button **Scan again**. You can do that at any time or not at all. Your decisions stay.

**On a Mac**, a new version can bring a new Keepers app. It takes the place of the old one in Applications the second time that you open the new version: the window closes and opens again within a few seconds. If macOS does not allow that, Keepers opens the new app from its own folder, and everything works the same.

**From version 1.0**, which does not update itself, install the new version once by hand: on Windows, open the new `Keepers-Setup.exe` and choose the same folder. On a Mac, drag the new Keepers to Applications and replace the old one.

### Removing

**Removing on Windows.** Settings › Apps › Installed apps › Keepers › Uninstall. You are asked whether to delete the scans and decisions as well.

**Removing on a Mac.** Move Keepers from Applications to the Trash, and also the folder `Library/Application Support/Keepers` in your home folder.

Your photos are not touched, whichever you choose.

---

## 16. When something does not work

| What happens | What to do |
|---|---|
| The download stopped | Open Keepers again, and it goes on from the same point. Check that there is enough free space |
| An update did not work | You still have the version from before. Try again later: what was downloaded stays |
| **Keepers … did not open on this computer** | You are back in the version before it. **Try again** gets the new one once more. A newer one is offered by itself |
| A new version does not work well for you | **Updates**, at the bottom of the home page, and **Go back to …** |
| **Folder not connected** | Connect the drive or the memory card. Your decisions are saved |
| **The scan stopped because of a problem** | Click **Continue the scan**. If it happens again, look at `steps.log` in the folder of that collection |
| **N files could not be read** | These files are damaged or empty. Try to copy them again from the card. Then use **Scan again** in the folder options |
| The scan is very slow | Close games and other programs that use the graphics card. Copy the photos to an SSD. Without an NVIDIA card or a Mac with an M chip, slow is normal |
| **Keepers is closed** | Open it again. Every decision is saved the moment you make it |
| The window is empty or shows an error | Close it and open Keepers again |
| The Mac does not let Keepers read a folder | System Settings › Privacy & Security › Files and Folders, and allow it for Keepers |
| A raw file does not appear | The camera may be too new for the library that reads raw files. The JPG next to it works as usual |

If that did not help, please [open an issue](https://github.com/grisha1998/keepers-photo-culling/issues). Say which system you have, what you did, and what the last lines of `app.log` are. Look at them first, because the log can contain names of your folders.

---

## 17. Questions and answers

**Does it change my photos?** No. It never writes into a photo.

**Does it delete my photos?** Only on the Finish page, only what you confirmed, and for good only after you typed `DELETE`.

**Can I use it straight from the memory card?** Yes, but copy the card to the computer first. It is faster, and the card stays as a backup.

**Does it work with raw files only?** Yes. It looks at the picture that the camera stored inside each raw file.

**Does it learn from my corrections?** No. It remembers every decision of yours, but the way it judges stays the same.

**Can I use it together with Lightroom?** Yes. Save the kept photos with Keepers, with star ratings or colour labels if you like, and import that folder.

**Can I scan several folders?** Yes, each one appears on the home page. They are scanned one after the other.

**Can I use it for paid work?** Keepers' own code allows it. Some of the AI models that it downloads do not: they are for non-commercial use only. See the [third-party notices](../THIRD_PARTY_NOTICES.md).

---

## 18. Glossary

| Word | Meaning |
|---|---|
| **Scene** | A run of photos of the same thing |
| **Framing** | The angle and the crop. Two photos from the same spot with a different zoom are two framings |
| **Close call** | A tight decision that is worth checking |
| **Near-duplicate** | Almost the same picture |
| **Moment** | In bird photos: one pose. Photos of the same pose are one moment |
| **Stop** | A unit of light. One stop more is twice the light |
| **Burnt out** | So bright that there is only white, with no detail |
| **Raw file** | What the camera's sensor saw, before it became a JPG: CR3, NEF, ARW and others |
| **XMP** | A small text file next to a raw file, from which Lightroom reads stars, labels and keywords |
| **Model** | Software that learned from examples to recognise things |
