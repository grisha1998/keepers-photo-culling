# Changelog

## 1.2.0 (29 December 2026)

**How many to keep**

- New at the top of the Library: a slider that sets how many photos are kept. All the way to the left only the best few of the folder stay, all the way to the right almost everything that is in focus and not a duplicate. The photos and the numbers follow while you move it.
- The middle is what Keepers recommends, the same as before. **Recommended** goes back to it.
- A move only adds photos or only takes some away. To the left, the photos that a scene can do without go first, and later whole scenes, the least interesting first.
- What you decided yourself, and scenes that you approved, do not change.
- It works at once in folders that are already scanned. There is nothing to scan again.
- It replaces **Landscapes** in the folder options, which did this for landscapes alone. If you had set it to Fewer or More, the folder stays that way until its next scan.

**Fixed**

- Saving a folder's name or an option could fail when the program read the same file at that moment.

## 1.1.0 (29 December 2026)

**Updates**

- Keepers now updates itself. When there is a new version, the home page says so, and one click installs it in a few seconds. This is the last version that has to be installed by hand.
- Once a day it reads a small file on GitHub to find out. Nothing about you or your photos is sent, and it can be switched off under Updates, at the bottom of the home page.

**Landscapes**

- Photos of one place are now one scene, also when some minutes pass between them, and only the best few that differ from each other are kept. Before, nearly every photo of a sunrise or a hike was kept, because each one was a framing of its own.
- New in the folder options: **Landscapes** sets how many are kept (Fewer, Standard, More).

**How photos are compared**

- Every flaw has a price, by how hard it is to repair afterwards. Closed eyes cost the most, a dark or a tilted photo the least. When all photos of a scene have a flaw, the one that is the easiest to repair stays.
- A brighter photo no longer wins by itself. How much brighter it is, how bright it already is, and how much sharpness is lost for it are weighed together.
- Highlights that are burnt out, also in the raw file, are a flaw of their own. A darker photo beside them is no longer marked as **Darker**.
- Haze, and the sun in the lens, are no longer taken for light.
- Noise is no longer taken for sharpness.
- The tilt of a photo is measured, also when the camera did not write it down. It decides only between photos that are about as good.

**Good to know**

- One more model is downloaded at the first opening after the update (116 MB).
- Folders that were scanned before keep their scenes and decisions. **Scan again** in the folder options measures what is new and decides again. Your own decisions stay. When scenes are joined, a scene that you already reviewed comes up again if there are photos in it that you have not seen there.

## 1.0.1 (29 December 2026)

**Fixed**

- The scan stopped in a folder in which no photo has a face.
- The scan stopped with photos that do not tell their focal length, such as photos from an old lens or after an edit.
- The scan stopped when a JPG was damaged, cut short or empty. Such files are now left alone, and the home page tells how many there are and which.
- Photos of different days could end up in one scene when the numbers of the camera began again, when files were renamed, or when two cameras shared a folder. Photos are now put in the order in which they were taken.
- The first download could stop, or begin a large file again, when a virus scanner held a file for a moment.
- The label with the number of birds counted one large bird several times.

**Better**

- Bird species: 1,002 birds from all over the world instead of 83 from Europe. What is common in the folder now helps to tell similar birds apart.
- The first opening says plainly that some of the models are for non-commercial use only.
- A full user guide with pictures, a quick start in English and in Hebrew, and all licenses in one place.

## 1.0.0 (29 December 2026)

The first version that can be installed on Windows and on a Mac.
