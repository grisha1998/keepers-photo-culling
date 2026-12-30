"""A trial of an installed Keepers from beginning to end, with photos that are free for all (public domain and CC0), the same on every computer.
usage: trial.py photos FOLDER       downloads seven photos and makes scenes of them: sharp, soft and dark versions, an exposure bracket, a panorama; and one raw photo.
                                    When Wikimedia refuses many downloads in a row, keep them as trial-photos.tar in a release named "trial": the workflow takes that one first
       trial.py setup PORT          starts the download of the models, and waits until the program is open
       trial.py scan PORT FOLDER    scans the folder and prints how long each step took and what was decided
       trial.py update PORT         installs the update that is offered (KEEPERS_UPDATES says where), and waits until the program is open again
       trial.py back PORT           goes back to the version before it"""
import datetime
import json
import pathlib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

COMMONS = "https://upload.wikimedia.org/wikipedia/commons/"
SCENES = dict(gull="7/75/Gull_flying_off_a_wall_lantern%2C_Rome.jpg", ibiza="8/85/Yellow-legged_Gull_flying%2C_Ibiza.jpg", flock="f/fe/Herring_Gulls_in_flight%2C_Bexhill.jpg",
              street="7/77/Street_view_in_the_quite_Utrechtsestraat_with_people_walking_%26_talking%3B_free_photo_Amsterdam%2C_Fons_Heijnsbroek_12-10-2021.jpg",
              crowd="6/67/Throngs_of_people_walking_towards_Himeji_Castle%2C_Himeji%2C_2016.jpg", performer="2/21/Street_performer_Old_Town_Market_Square_Krak%C3%B3w_POLAND_October_2012.jpg",
              phone="a/a5/Smiling_woman_with_a_phone_%28Unsplash%29.jpg")
RAW = "https://github.com/letmaik/rawpy/raw/main/test/iss030e122639.NEF"


def load(url):
    for wait in (0, 10, 30, 60):
        time.sleep(wait)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "photo-trial/1.0 (command line)"}), timeout=120) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
    raise SystemExit(f"{url} was refused")


def photos(to):
    import io
    from PIL import Image, ImageEnhance, ImageFilter
    Image.MAX_IMAGE_PIXELS = None
    to.mkdir(parents=True)
    at, n = datetime.datetime(2026, 5, 2, 9, 0), 0

    def save(im, seconds, shutter=1 / 250, bias=0.0, focal=50):
        nonlocal n
        n += 1
        x = Image.Exif()
        x[271], x[272], x[274] = "Trial", "Trial Camera", 1
        e = x.get_ifd(0x8769)
        when = at + datetime.timedelta(seconds=seconds)
        e[36867] = when.strftime("%Y:%m:%d %H:%M:%S")
        e[33434], e[33437], e[34855], e[37386], e[41989], e[37380] = shutter, 5.6, 200, float(focal), focal, bias
        im.save(to / f"T{n:04d}.JPG", quality=93, exif=x)
    for name, path in SCENES.items():
        im = Image.open(io.BytesIO(load(COMMONS + path))).convert("RGB")
        im.thumbnail((6000, 6000), Image.LANCZOS)
        w, h = im.size
        moved = lambda k, dx: im.crop((round(w * dx), 0, round(w * dx) + round(w * k), round(h * k))).resize((w, h), Image.LANCZOS)
        save(moved(0.97, 0.01).filter(ImageFilter.GaussianBlur(3)), 0)
        save(im, 1)
        save(ImageEnhance.Brightness(moved(0.98, 0.02)).enhance(0.55), 2)
        at += datetime.timedelta(minutes=20)
        if name == "street":
            for i, stops in enumerate((0, -2, 2)):
                save(im.point(lambda v, s=stops: min(255, round(255 * ((v / 255) ** 2.2 * 2 ** s) ** (1 / 2.2)))), i / 3, shutter=2.0 ** stops / 100, bias=float(stops))
            at += datetime.timedelta(minutes=20)
        if name == "crowd":
            for i in range(3):
                save(im.crop((round(w * 0.22 * i), 0, round(w * (0.22 * i + 0.56)), h)), 3 * i, focal=35)
            at += datetime.timedelta(minutes=20)
    (to / "T9001.NEF").write_bytes(load(RAW))
    print(n + 1, "photos,", round(sum(f.stat().st_size for f in to.iterdir()) / 1e6), "MB")


def talk(port, route, body=None):
    r = urllib.request.Request(f"http://127.0.0.1:{port}{route}", data=None if body is None else json.dumps(body).encode(), headers={"X-Keepers": "1", "Content-Type": "application/json"}, method="GET" if body is None else "POST")
    with urllib.request.urlopen(r, timeout=60) as a:
        return json.load(a)


def setup(port):
    begun, said, asked = time.time(), "", False
    while time.time() - begun < 3000:
        time.sleep(2)
        try:
            s = talk(port, "/api/ping")
        except (OSError, ValueError):
            continue
        if not s.get("setup"):
            return print(f"open after {time.time() - begun:.0f} s: {s}")
        if not asked:
            print(json.dumps({k: s[k] for k in ("computer", "kind", "home", "size", "room", "free")}))
            talk(port, "/api/setup", dict(go=True))
            asked = True
        if s["error"]:
            raise SystemExit(s["error"])
        line = f"{s['steps'][s['step']]} {100 * s['share']:.0f}%"
        if line[:-3] != said:
            said = line[:-3]
            print(f"{time.time() - begun:5.0f} s  {line}  {s['speed'] / 1e6:.0f} MB/s", flush=True)
    raise SystemExit("the setup did not end")


def update(port):
    """Versions before 1.3 open the new one right after the code is there, and it gets the rest on its own page. Later ones get all of it first, while they stay open."""
    talk(port, "/api/update", dict(look=True))
    s, scans = talk(port, "/api/update"), len(talk(port, "/api/home")["projects"])
    print(s)
    talk(port, "/api/update", dict(go=True))
    begun, said = time.time(), None
    while time.time() - begun < 1500:
        time.sleep(0.5)
        try:
            now, u = talk(port, "/api/ping"), {}
            if now["build"] != s["new"]["version"]:
                u = talk(port, "/api/update")
        except (OSError, ValueError):
            continue
        doing = u.get("doing") or {}
        line = (now["build"], now.get("setup"), doing.get("step") or (now["steps"][now["step"]] if now.get("setup") else None), u.get("ready"))
        if line != said:
            said = line
            print(f"{time.time() - begun:5.0f} s  {line}", flush=True)
        if u.get("error") or now.get("error"):
            raise SystemExit(u.get("error") or now["error"])
        if u.get("ready") and "doing" in u:
            talk(port, "/api/update", dict(open=True))
        if now["build"] == s["new"]["version"] and not now.get("setup"):
            print(f"{s['build']} became {now['build']} after {time.time() - begun:.0f} s")
            assert len(talk(port, "/api/home")["projects"]) == scans
            return
    raise SystemExit(f"it is still {talk(port, '/api/ping')}")


def back(port):
    s = talk(port, "/api/update")
    talk(port, "/api/update", dict(back=True))
    begun = time.time()
    while time.time() - begun < 120:
        time.sleep(0.5)
        try:
            now = talk(port, "/api/ping")
        except (OSError, ValueError):
            continue
        if now["build"] == s["before"]:
            assert not now.get("setup"), now
            return print(f"{s['build']} went back to {now['build']} after {time.time() - begun:.0f} s")
    raise SystemExit(f"it is still {talk(port, '/api/ping')}")


def scan(port, folder):
    n = talk(port, "/api/open", dict(path=str(folder)))["id"]
    talk(port, f"/api/scan/{n}", dict(go=True))
    begun, step = time.time(), None
    while (s := talk(port, f"/api/scan/{n}"))["state"] in ("scanning", "waiting") and time.time() - begun < 3600:
        if s["step"] != step:
            step = s["step"]
            print(f"{time.time() - begun:5.0f} s  step {step}: {s['steps'][step]}", flush=True)
        time.sleep(2)
    print(s["state"], s.get("seconds"), "s", s.get("error"))
    if s["state"] != "ready" or s.get("error"):
        raise SystemExit(1)
    c = talk(port, f"/api/catalog/{n}")
    print(n, len(c["photos"]), "photos,", len(c["scenes"]), "scenes")
    of = {p["name"]: p for p in c["photos"]}
    for x in c["scenes"]:
        print(f"scene {x['number']}:", ", ".join(f"{p} {'keep' if of[p]['keep'] else 'reject'} {of[p]['ours'][1]}" for p in x["photos"]))
    kept = []
    for at in (0, 25, 50, 75, 100, 50):
        talk(port, f"/api/decide/{n}", dict(id=f"trial-{time.time_ns()}", kind="amount", amount=at))
        kept.append(sum(p["keep"] for p in talk(port, f"/api/catalog/{n}")["photos"]))
    print("the slider keeps", kept)
    assert kept[:5] == sorted(kept[:5]) and kept[0] < kept[2] == kept[5]


if __name__ == "__main__":
    what, *rest = sys.argv[1:]
    {"photos": lambda to: photos(pathlib.Path(to)), "setup": lambda port: setup(int(port)), "update": lambda port: update(int(port)), "back": lambda port: back(int(port)), "scan": lambda port, folder: scan(int(port), pathlib.Path(folder).resolve())}[what](*rest)
