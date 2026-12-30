# Keepers: quick start

Keepers scans a folder of photos, picks the best ones of every scene, and tells you why. You check, and then decide what happens to the files. This page is all you need to begin. Everything else is in the [user guide](USER_GUIDE.md).

[עברית](he/QUICK_START.md)

## 1. Install

You need Windows 10 or 11, or a Mac with an M chip and macOS 15 or later. 16 GB of memory is recommended. The first opening downloads about 10 to 12 GB, once.

| Windows | Mac |
|---|---|
| 1. Open [`Keepers-Setup.exe`](https://github.com/grisha1998/keepers-photo-culling/releases/latest/download/Keepers-Setup.exe).<br>2. If a blue window appears, click **More info**, then **Run anyway**.<br>3. Choose a folder on a fast drive with 19 GB free, and click **Install**.<br>4. In Keepers, click **Download and set up**. | 1. Open [`Keepers.dmg`](https://github.com/grisha1998/keepers-photo-culling/releases/latest/download/Keepers.dmg) and drag Keepers to **Applications**.<br>2. Open it. When the Mac says it cannot check it, click **Done**.<br>3. Go to **System Settings › Privacy & Security**, scroll down, and click **Open Anyway**.<br>4. In Keepers, click **Download and set up**. |

The warnings appear because Keepers has no paid developer signature. The [user guide](USER_GUIDE.md#2-installing-keepers) says more about them.

## 2. Scan a folder

Click **Choose a folder**, pick your photos, and click **Start the scan**. Scanning only reads. A thousand photos take roughly 20 minutes with an NVIDIA RTX 3070, and you can close the window meanwhile.

![The home page with three scanned folders](images/home.jpg)

## 3. Check the choice

**Library** shows everything: a green frame is kept, a red frame is rejected. Click the badge in the corner of a photo to change it.

**Too many photos, or too few?** Move the slider **How many to keep** at the top of the Library: left for fewer, right for more. What you decided yourself does not change.

**Review** goes through the scenes one by one, the closest calls first. Each photo has its reason and its score.

![Two photos side by side: the sharp one is kept, the soft one is rejected](images/compare.jpg)

| Key | Does |
|---|---|
| `P` / `X` | Keep / reject |
| `←` `→` | Previous / next photo |
| `C` | Compare two photos |
| `Z` | Zoom to full size |
| `Enter` | Approve the scene and go on |
| `Ctrl+Z` | Undo |
| `?` | All the shortcuts |

## 4. Finish

On **Finish**, choose where the kept photos go and what happens to the rejected ones. **What will happen** lists exactly what is about to be done. Nothing is moved or deleted before you click **Continue…** and then **Start**.

![The Finish page](images/finish.jpg)

**For the first time, choose Copy and "A separate folder".** The kept photos are copied, the rejected ones move into a folder next to the original, and nothing is deleted.

## Good to know

- Your photos never leave the computer. The internet is needed only for the first download and for updates.
- When there is a new version, the home page says so. Click **Update** and go on working: Keepers gets everything that the new version needs, and opens it when it is ready. Your scans and decisions stay. [What changed in each version](../CHANGELOG.md)
- Your decision always beats the program's, and a new scan does not erase it.
- Keepers can be wrong. Look at the scenes marked **Close call**, and keep a backup before you delete anything for good.
- Keepers is free and open source. Some of its AI models may be used only for personal, non-commercial purposes: [what that means](../THIRD_PARTY_NOTICES.md).
