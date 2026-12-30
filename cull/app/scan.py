"""Scans run here, one after the other: they share the graphics card. What a scan is doing is read from the log that its steps write."""
import json
import re
import threading
import time

import cull
import place

# seconds that each step takes: to start, and for every photo (RTX 3070, 24-megapixel photos). Only the proportions matter: the speed of this scan corrects them
COST = {"meta.py": (1, .007), "previews.py": (2, .07), "measure.py": (8, .26), "people.py": (8, .08), "blinks.py": (2, .012), "persons.py": (8, .013), "depth.py": (8, .038), "species.py": (9, .021), "align.py": (6, .19), "things.py": (8, .068),
        "strangers.py": (4, .095), "horizon.py": (7, .045), "embed.py": (12, .043), "embed.py dino": (12, .046), "finegrain.py": (10, .01), "taste.py": (2, .001), "signals.py": (3, .014), "tree.py": (5, .002), "merge.py": (3, .014), "fuse.py": (4, .25), "again.py": (6, .009), "describe.py": (2, .002)}


def cost(step, photos):
    a, b = COST[cull.STEPS[step][1].split("/")[-1]]
    return a + b * photos


class Scans:
    def __init__(self):
        self.lock, self.waiting, self.now, self.said = threading.Lock(), [], None, {}

    def busy(self):
        return self.now is not None

    def start(self, data):
        with self.lock:
            if data in self.waiting or self.now and self.now["data"] == data:
                return
            self.said.pop(data, None)
            self.waiting.append(data)
            if self.now is None:
                self.next()

    def next(self):
        """Called with the lock held."""
        self.now = dict(data=self.waiting.pop(0), step=0, begun=time.time(), hold=dict(ended=set(), running={})) if self.waiting else None
        if self.now:
            threading.Thread(target=self.work, args=(self.now,), daemon=True).start()

    def work(self, scan):
        data, wrong = scan["data"], []

        def tell(i, text):
            if text:
                return wrong.append(text)
            scan["step"] = max(scan["step"], i)
        try:
            with place.awake():
                done = cull.run(data, tell, scan["hold"])
        except Exception as e:                            # a full disk, a card that was pulled out
            done = wrong.append(f"The scan stopped: {e}")
        stopped = bool(scan["hold"].get("stop"))
        (data / "scan.json").write_text(json.dumps(dict(done=bool(done), stopped=stopped, error=wrong[-1] if wrong and not stopped else None, step=scan["hold"].get("failed", scan["step"]), measures=cull.MEASURES if done else place.note(data / "scan.json").get("measures"), seconds=round(time.time() - scan["begun"]))), encoding="utf-8")
        with self.lock:
            self.next()

    def stop(self, data):
        with self.lock:
            if data in self.waiting:
                self.waiting.remove(data)
            elif self.now and self.now["data"] == data:
                self.now["hold"]["stop"] = True

    def end(self):
        """Stops everything, so that no program of a scan stays open after the server."""
        with self.lock:
            self.waiting.clear()
            if self.now:
                self.now["hold"]["stop"] = True
        for _ in range(60):
            if self.now is None:
                return
            time.sleep(0.25)

    def photos(self, data):
        return cull.lines(data / "meta.jsonl")

    def part(self, data, step):
        """How far a step that runs now is, 0 to 1, from the last "120 of 400" in its log."""
        try:
            with open(data / "logs" / f"{step}.log", "rb") as f:
                f.seek(0, 2)
                f.seek(max(0, f.tell() - 4000))
                last = re.findall(r"(\d+) of (\d+)", f.read().decode("utf-8", "replace"))
        except OSError:
            return 0.0
        return min(1.0, int(last[-1][0]) / max(1, int(last[-1][1]))) if last else 0.0

    def state(self, data):
        """{"state": waiting, scanning, ready, stopped, failed or new, ...} of a collection."""
        scan = self.now
        if scan and scan["data"] == data:
            photos, ended, running = self.photos(data), set(scan["hold"]["ended"]), sorted(scan["hold"]["running"].copy())
            step = running[0] if running else scan["step"]                    # two may run side by side: the page shows the first
            parts = {i: self.part(data, i) for i in running}
            meant, whole = sum(cost(i, photos) for i in ended) + sum(cost(i, photos) * p for i, p in parts.items()), sum(cost(i, photos) for i in range(len(cull.STEPS)))
            on = time.time() - scan["begun"]
            speed = on / meant if meant > 20 else None                        # this computer and these photos, against the table above
            left = None if speed is None or not photos else max(5, (whole - meant) * speed)
            return dict(state="scanning", step=step, part=round(parts.get(step, 0.0), 3), photos=photos, share=round(min(.99, meant / whole), 4), seconds=round(on), left=left and round(left))
        if data in self.waiting:
            return dict(state="waiting", step=0, part=0, share=0, photos=self.photos(data))
        last = json.loads((data / "scan.json").read_text("utf-8")) if (data / "scan.json").exists() else {}
        if (data / "catalog.json").exists():              # also after a second scan that did not end: the first one still holds
            return dict(state="ready", seconds=last.get("seconds"), error=last.get("error"))
        if last.get("error"):
            return dict(state="failed", error=last["error"], step=last.get("step", 0), photos=self.photos(data))
        return dict(state="stopped" if (data / "steps.log").exists() else "new", step=last.get("step", 0), photos=self.photos(data))
