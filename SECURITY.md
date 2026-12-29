# Security and privacy

## What Keepers does with your data

- Photos, faces, searches and decisions stay on your computer. Nothing is sent anywhere, and there are no statistics.
- At the first opening it downloads libraries and AI models over HTTPS from PyPI, PyTorch, GitHub and Hugging Face. The addresses are fixed in [`cull/app/needs.json`](cull/app/needs.json), and every file is checked against a fingerprint (SHA-256) before it is used.
- After that it needs no internet. It does not look for updates by itself.
- Faces are compared only within one folder, to show the photos of the same person together. They have no names. To delete this information, delete the folder of that collection.

## How the program is protected

- The window talks to a server that listens only on `127.0.0.1`, inside your computer. It checks that each request comes from its own page, so other websites that you visit cannot use it.
- Photos are moved or deleted only by the Finish page, after you confirmed the exact list.
- The installers are not signed. Get them only from the [releases page](https://github.com/grisha1998/keepers-photo-culling/releases) of this repository. The release notes contain their SHA-256 fingerprints.

## Reporting a weakness

Please do not open a public issue for it. Use **Report a vulnerability** under the **Security** tab of this repository, and describe how it can be repeated. Only the latest version gets fixes.
