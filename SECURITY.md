# Security and privacy

## What Keepers does with your data

- Photos, faces, searches and decisions stay on your computer. Nothing is sent anywhere, and there are no statistics.
- At the first opening it downloads libraries and AI models over HTTPS from PyPI, PyTorch, GitHub and Hugging Face. The addresses are fixed in [`cull/app/needs.json`](cull/app/needs.json), and every file is checked against a fingerprint (SHA-256) before it is used.
- After that it needs no internet. Once a day it reads a small file, `update.json`, from the releases of this repository, to see whether there is a newer version. Nothing about you, your photos or your computer is in that request, but GitHub sees your internet address, as with every page that you open. **Updates** at the bottom of the home page switches it off.
- Faces are compared only within one folder, to show the photos of the same person together. They have no names. To delete this information, delete the folder of that collection.

## How the program is protected

- The window talks to a server that listens only on `127.0.0.1`, inside your computer. It checks that each request comes from its own page, so other websites that you visit cannot use it.
- Photos are moved or deleted only by the Finish page, after you confirmed the exact list.
- An update is downloaded only when you click **Update**. The program comes over HTTPS from the releases of this repository, and what it needs besides (libraries, models, Python, ExifTool) from the same publishers as at the first opening. Every file is checked against its fingerprint, and the new version takes over only after it was tried. It is not signed: like the installers, it is as safe as the GitHub account of this project.
- The installers are not signed. Get them only from the [releases page](https://github.com/grisha1998/keepers-photo-culling/releases) of this repository. The release notes contain their SHA-256 fingerprints.

## Reporting a weakness

Please do not open a public issue for it. Use **Report a vulnerability** under the **Security** tab of this repository, and describe how it can be repeated. Only the latest version gets fixes.
