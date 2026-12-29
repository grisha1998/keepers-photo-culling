# Contributing

Thank you for looking at Keepers. It is a free project, made in spare time, and help is welcome.

## Reporting a problem

[Open an issue](https://github.com/grisha1998/keepers-photo-culling/issues/new/choose) and tell:

- the version, and whether you use Windows or a Mac, and which graphics card or chip,
- what you did, what you expected, and what happened,
- the last lines of `app.log`, and of `steps.log` if a scan stopped. The [user guide](docs/USER_GUIDE.md#14-privacy-and-where-things-are-stored) tells where they are. **Read them before you paste them.** They can contain the names of your folders.

Please do not attach photos of people who did not agree to it.

If a decision of the program looks wrong, a picture of the Review page with the details panel open says more than a description.

## Suggesting a change

For anything larger than a small fix, please open an issue first, so that no work is wasted.

1. Set the project up as described in [Development](docs/DEVELOPMENT.md).
2. Keep the change to one subject.
3. Add a test for what you changed, and run all the tests.
4. If the change touches a rule or a limit in `cull/decide.py`, say how you measured that it chooses better, and on which photos. A few good examples are not enough, because every rule that helps one folder can hurt another.
5. Open a pull request.

**What the code should stay like**

- Only `cull/app/finish.py` may move or delete a photo. Everything else only reads.
- No photo and no decision leaves the computer.
- No tests on real photos that somebody needs. The tests make their own files.
- Text on the screen is plain English, and one thing has one name everywhere. The wording about decisions is in `cull/app/static/js/words.js`.
- A new model or library needs a license that allows passing it on, or a line in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) that says what is not allowed.

By sending a change you agree that it is published under the project's license, the [AGPL-3.0](LICENSE).
