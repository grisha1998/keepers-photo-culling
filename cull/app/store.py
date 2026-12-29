"""The user's choices: a log that is only ever added to, and the rounds of scenes to go through.

Kinds of lines in the log:
  choice  one photo got a verdict                      set = {name: verdict}
  rest    a scene was finished: all that was not marked  set = {name: "bad" or "equal", ...}
  duel    two photos side by side (rounds 1-2 only)    pair, result, set = what it changed
  why     the reason for an earlier choice or duel     of = its id, name, reasons, text
  undo    takes back an earlier choice or duel         of = its id
  reveal  the user has now seen the algorithm's opinion on this round, so later changes are no longer blind
"""
import csv, datetime, json, os, pathlib, random, re, threading

# 3-5 stars: kept. merge: kept as a part of a panorama or a focus stack. equal: just as good as a kept one, only one is needed. bad: thrown away.
KEPT = ("5", "4", "3", "merge")
VERDICTS = (*KEPT, "equal", "bad")
OLD = dict(best="5", good="3", aside=None, skip=None)     # the words of rounds 1-2; None: to be decided again
REASONS = ("soft", "sharp", "face", "pose", "crop", "comp", "clutter", "twin", "light", "extra", "edit", "memory")
FIRST_ROUND, ROUND, WINDOW = 10, 40, 8


class Choices:
    def __init__(self, path):
        self.path, self.lock, self.events = pathlib.Path(path), threading.Lock(), []
        self.torn = False
        if self.path.exists():
            raw = self.path.read_bytes()
            self.torn = bool(raw) and not raw.endswith(b"\n")
            for line in raw.decode("utf-8", "replace").splitlines():
                try:
                    self.events.append(json.loads(line))
                except ValueError:
                    pass  # half a line, from a power cut in the middle of a write
        self.ids = {e["id"] for e in self.events if "id" in e}

    def add(self, event):
        with self.lock:
            if event["id"] in self.ids:  # the page sent it again because it never saw the answer
                return
            event = {**event, "at": datetime.datetime.now().isoformat(timespec="milliseconds")}
            with open(self.path, "ab") as f:
                f.write((b"\n" if self.torn else b"") + json.dumps(event, ensure_ascii=False).encode() + b"\n")
                f.flush()
                os.fsync(f.fileno())
            self.torn = False
            self.ids.add(event["id"])
            self.events.append(event)

    def replay(self, number=None, blind=False):
        """Where things stand: verdicts, steps that can be undone (oldest first), reasons and duels.
        blind=True stops at the moment the algorithm's opinion was shown."""
        events = [e for e in self.events if number in (None, e["round"])]
        if blind:
            shown, kept = set(), []
            for e in events:
                if e["kind"] == "reveal":
                    shown.add(e["round"])
                elif e["round"] not in shown:
                    kept.append(e)
            events = kept
        gone = {e["of"] for e in events if e["kind"] == "undo"}
        now, steps, why, last, implied = {}, [], {}, {}, set()
        for e in events:
            if e["kind"] in ("choice", "rest", "duel") and e["id"] not in gone:
                steps.append(dict(id=e["id"], prev={n: now.get(n) for n in e["set"]}, pair=e.get("pair"), result=e.get("result")))
                now.update({n: OLD.get(v, v) for n, v in e["set"].items()})
                implied = implied | set(e["set"]) if e["kind"] == "rest" else implied - set(e["set"])
                last.update(dict.fromkeys(e["set"], e["id"]))
            elif e["kind"] == "why" and e["of"] not in gone:
                why[e["of"]] = dict(name=e["name"], reasons=e["reasons"], text=e["text"])
        current = set(last.values()) | {s["id"] for s in steps if s["pair"]}  # a reason for a verdict that was replaced is dropped
        return dict(verdicts={n: v for n, v in now.items() if v}, steps=steps, implied=sorted(implied),
                    why={k: v for k, v in why.items() if k in current})

    def forced(self, number, blind=False):
        """True for a round that was judged before "equal" existed, so a choice between two alike photos there may have been arbitrary.
        Once the user has gone over it again with "equal" (after the opinion was shown, so not blind), its choices mean what they say."""
        words = [v for e in self.events if e["round"] == number for v in e.get("set", {}).values()]
        return any(v in OLD for v in words) and (blind or "equal" not in words)


def beater(reason):
    """The photo that won over a rejected one, from the algorithm's explanation."""
    m = re.search(r"(?:duplicate of|frame as|pose as|view as) ([\w-]+)", reason)
    return m and m[1]


CAUSES = (("merg", "merge"), ("sharper in other places", "elsewhere"), ("exposed differently", "exposure"), ("near-duplicate", "twin"), ("head not visible", "hidden"), ("HDR", "hdr"), ("expression decides", "face"), ("the birds differ", "birds"), ("the user", "twin"), ("eyes not sharp", "eyes"), ("best of a scene with no sharp", "soft"),
          (" soft", "soft"), ("unclear", "unclear"), ("too ", "unmeasured"), ("sharp", "sharp"))


def cause(reason):
    """The algorithm's explanation as one of a few kinds, for filtering."""
    return next((kind for words, kind in CAUSES if words in reason), "other")


def window(photos, why, rng):
    """Up to WINDOW photos of a long scene, in the order they were taken."""
    if len(photos) <= WINDOW:
        return photos
    if why == "unsure":  # the different moments the algorithm could not choose between
        photos = [p for p in photos if p["decision"] != "reject"] if sum(p["decision"] != "reject" for p in photos) >= 2 else photos
        i = rng.randrange(max(1, len(photos) - WINDOW + 1))
        return photos[i:i + WINDOW]
    names = [p["name"] for p in photos]
    if why == "sure_reject":  # one rejected photo, the one that beat it, and their neighbours
        lost = rng.choice([p for p in photos if p["decision"] == "reject"])
        must = {names.index(lost["name"])} | ({names.index(b)} if (b := beater(lost["reason"])) in names else set())
        near = sorted(range(len(photos)), key=lambda i: (i not in must, min(abs(i - j) for j in must)))
        return [photos[i] for i in sorted(near[:WINDOW])]
    i = rng.randrange(len(photos) - WINDOW + 1)
    return photos[i:i + WINDOW]


def pick_round(scenes, used, number):
    """Half scenes the algorithm is unsure of (spread over photo types), a quarter with a sure reject, a quarter random."""
    rng, size = random.Random(number), FIRST_ROUND if number == 1 else ROUND
    free = [s for s in scenes if len(s["photos"]) >= 2 and not used & {p["name"] for p in s["photos"]}
            and not any("HDR" in p["reason"] for p in s["photos"])]
    rng.shuffle(free)
    chosen = []

    def take(why, count, test):
        for s in [s for s in free if test(s)][:count]:
            free.remove(s)
            chosen.append(dict(scene=s["scene"], why=why, photos=[p["name"] for p in window(s["photos"], why, rng)]))

    unsure = lambda s: sum(p["decision"] == "look" for p in s["photos"]) >= 2
    for _ in range(size // 10):
        for t in ("bird", "portrait", "view", "flock", "chaos"):
            take("unsure", 1, lambda s: unsure(s) and s["photos"][0]["type"] == t)
    take("unsure", size // 2 - len(chosen), unsure)
    take("sure_reject", size // 4, lambda s: any(p["decision"] == "reject" for p in s["photos"]))
    take("random", size - len(chosen), lambda s: True)
    rng.shuffle(chosen)
    return chosen


CHECKS = 150        # so many checks without a mistake show that fewer than 2% of the rejects are wrong
ANSWERS = ("agree", "swap", "both")     # throw it / it is the better one / both are needed


class Checks:
    """Rejects the user goes over one by one. A batch is fixed when it is made; when the rule is repaired, a new batch starts the count again."""
    def __init__(self, folder, scenes):
        self.path, self.scenes, self.log, self.lock = pathlib.Path(folder) / "checks.json", scenes, Choices(pathlib.Path(folder) / "checks.jsonl"), threading.Lock()
        self.batches = json.loads(self.path.read_text("utf-8")) if self.path.exists() else []

    def add(self, seen):
        """A new batch: rejected duplicates from scenes in which the user has seen nothing yet, in a random order."""
        with self.lock:
            seen = seen | {n for b in self.batches for pair in b["pairs"] for n in pair}
            free = [[p["name"], beater(p["reason"])] for s in self.scenes if not seen & {p["name"] for p in s["photos"]}
                    for p in s["photos"] if p["decision"] == "reject" and p["type"] in ("view", "portrait") and beater(p["reason"])]
            random.Random(len(self.batches)).shuffle(free)
            if free:
                self.batches.append(dict(batch=len(self.batches) + 1, pairs=free[:CHECKS]))
                part = self.path.with_suffix(".part")
                part.write_text(json.dumps(self.batches, indent=1), encoding="utf-8")
                os.replace(part, self.path)

    def suspect(self, judged):
        """A new batch of suspects, and of rejects that nobody checked: [photo, better one] with the reason, scene by scene.
        judged: the photos that already have a verdict. The better one may have one, so the user is asked about the pair all the same."""
        with self.lock:
            asked = {out for b in self.batches for out, _ in b["pairs"]}
            pairs = []
            for p in (p for s in self.scenes for p in s["photos"]):
                better, why = p.get("suspect") or ((beater(p["reason"]), "twin") if p["decision"] == "reject" and "the user" not in p["reason"] else (None, None))
                if better and p["type"] in ("view", "portrait") and p["name"] not in judged | asked:
                    pairs.append([p["name"], better, why])
            if pairs:
                self.batches.append(dict(batch=len(self.batches) + 1, kind="suspects", pairs=[p[:2] for p in pairs], why={p[0]: p[2] for p in pairs}))
                part = self.path.with_suffix(".part")
                part.write_text(json.dumps(self.batches, indent=1), encoding="utf-8")
                os.replace(part, self.path)
            return len(pairs)

    def answers(self, batch):
        """{thrown photo: answer}. The last answer counts, unless it was taken back."""
        now = {}
        for e in self.log.events:
            if e["batch"] == batch:
                now[e["out"]] = e["answer"]
        return {n: a for n, a in now.items() if a}


class Review:
    """What the user decides in the program. One log, only ever added to:
      photo  one photo      name, keep = True, False or None (back to the software's choice), stars = 1 to 5 or None
      scene  a whole scene  number, kept = {photo: kept?} for everything in it, or None to take it back
    before: the log of scenes that were approved with the older tool."""
    def __init__(self, path, before=None):
        self.log, self.picks, self.stars, self.scenes, self.open = Choices(path), {}, {}, {}, set()      # open: scenes that were taken back
        for e in Choices(before).events if before else []:
            self.play(dict(kind="scene", number=e["number"], kept=e["kept"]))
        for e in self.log.events:
            self.play(e)

    def play(self, e):
        if e["kind"] == "photo":
            self.picks[e["name"]] = e["keep"]
            self.stars.pop(e["name"], None)
            if e.get("stars"):
                self.stars[e["name"]] = e["stars"]
        elif e["kept"]:
            self.scenes[e["number"]] = e["kept"]
            self.open.discard(e["number"])
            self.picks |= {n: v for n, v in e["kept"].items() if self.picks.get(n) is not None}
        else:
            self.scenes.pop(e["number"], None)
            self.open.add(e["number"])

    def add(self, e):
        if e["id"] not in self.log.ids:                   # the page sends it again when it did not see the answer
            self.log.add(e)
            self.play(e)


class Approvals:
    """Whole scenes the user went over: what they keep of each, and what the algorithm had kept, so that its mistakes can be counted."""
    def __init__(self, path):
        self.log = Choices(path)

    def add(self, e, was):
        self.log.add(dict(id=e["id"], number=e["number"], by="tool", kept=e["kept"], was=was))


class Rounds:
    def __init__(self, path, scenes, labels=None):
        self.path, self.scenes, self.lock = pathlib.Path(path), scenes, threading.Lock()
        self.rounds = json.loads(self.path.read_text("utf-8")) if self.path.exists() else []
        text = pathlib.Path(labels).read_text("utf-8").splitlines() if labels else []
        self.judged = {r["name"] for r in csv.DictReader(text)}

    def names(self):
        return [n for r in self.rounds for s in r["scenes"] for n in s["photos"]]

    def add(self, after):
        """Start the round that follows number `after`; asking twice gives the same round."""
        with self.lock:
            if len(self.rounds) == after:
                chosen = pick_round(self.scenes, self.judged | set(self.names()), after + 1)
                if chosen:
                    self.rounds.append(dict(round=after + 1, scenes=chosen))
                    part = self.path.with_suffix(".part")
                    part.write_text(json.dumps(self.rounds, indent=1), encoding="utf-8")
                    os.replace(part, self.path)
            return self.rounds[-1]
