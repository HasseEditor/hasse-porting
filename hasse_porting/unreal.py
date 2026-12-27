"""Unreal Engine games (Valorant, Fortnite): found on this computer or in the folder the person chose, and read by hp-unreal.

hp-unreal is a small program of this project (folder `unreal`), built on CUE4Parse (Apache 2.0). It opens the game's packages, lists what is
inside with the names and pictures the game itself uses, and exports one item at a time. It only reads.

The packages are locked, and the data that opens them changes with the game. None of it is stored here: it is asked, when needed, from UEDB
(uedb.dev), the public service of the modding community. HASSE_PORTING_UEDB points to another address with the same answers.
"""
import json
import os
import string
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request

from . import engine
from .engine import PortingError

VERSION = "5"
# key: (name, folder with the packages, folders that usually hold the game)
GAMES = {
    "valorant": ("Valorant", "ShooterGame/Content/Paks", ("Riot Games/VALORANT/live", "VALORANT/live")),
    "fortnite": ("Fortnite", "FortniteGame/Content/Paks", ("Epic Games/Fortnite", "Fortnite", "Fortnite/Fortnite")),
}
IDLE = 240                                                  # seconds without a question before the reader closes and gives the memory back
_readers, _data, _lock = {}, {}, threading.Lock()


# ─────────────────────────────────────────────────────────── where the game is ──
def packages_in(key, folder):
    """The folder with the packages, inside (or around) the folder the person chose. None: it is not this game."""
    tail = GAMES[key][1].split("/")
    folder = os.path.abspath(folder)
    up = folder
    for _ in range(5):                                      # chose a folder that is already inside the game
        p = os.path.join(up, *tail)
        if os.path.isdir(p):
            return p
        up = os.path.dirname(up)
    row = [folder]
    for _ in range(4):                                      # or one that holds the game
        below = []
        for d in row[:400]:
            try:
                below += [e.path for e in os.scandir(d) if e.is_dir(follow_symlinks=False)]
            except OSError:
                pass
        for d in below:
            p = os.path.join(d, *tail)
            if os.path.isdir(p):
                return p
        row = below
    return None


def complete(paks):
    try:
        with os.scandir(paks) as files:
            return any(e.name.endswith(".ucas") and e.stat().st_size > 1 << 20 for e in files) and os.path.isfile(os.path.join(paks, "global.utoc"))
    except OSError:
        return False


def _from_launcher(key):
    root = os.environ.get("ProgramData", r"C:\ProgramData")
    found = []
    try:
        if key == "fortnite":
            with open(os.path.join(root, "Epic", "UnrealEngineLauncher", "LauncherInstalled.dat"), encoding="utf-8") as f:
                found = [x["InstallLocation"] for x in json.load(f)["InstallationList"] if x.get("AppName") == "Fortnite"]
        else:
            with open(os.path.join(root, "Riot Games", "Metadata", "valorant.live", "valorant.live.product_settings.yaml"), encoding="utf-8") as f:
                found = [line.split(":", 1)[1].strip().strip('"') for line in f if line.startswith("product_install_full_path:")]
    except (OSError, ValueError, KeyError):
        pass
    return found


def _on_the_drives(key):
    """The launchers forget a game that was moved: look at the usual places of each drive, two folders deep."""
    if sys.platform != "win32":
        return
    for letter in string.ascii_uppercase:
        drive = letter + ":\\"
        if not os.path.isdir(drive):
            continue
        row = [drive]
        for _ in range(3):
            below = []
            for d in row:
                for usual in GAMES[key][2]:
                    p = os.path.join(d, *usual.split("/"), *GAMES[key][1].split("/"))
                    if os.path.isdir(p):
                        yield p
                try:
                    below += [e.path for e in os.scandir(d) if e.is_dir(follow_symlinks=False) and not e.name.startswith(("$", ".")) and e.name.lower() not in ("windows", "users", "programdata")]
                except OSError:
                    pass
            row = below[:300]


def linked(key=None):
    try:
        with open(os.path.join(engine.home(), "folders.json"), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {}
    return d.get(key) if key else d


def link(key, folder):
    """Remember the folder the person chose. `folder` empty: forget it."""
    d = linked()
    d.pop(key, None)
    if folder:
        d[key] = folder
    target = os.path.join(engine.home(), "folders.json")
    with open(target + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f)
    os.replace(target + ".tmp", target)
    _found.clear()


_found = {}


def find_games():
    """[{key, name, status, package}], like the Steam ones; `package` is the folder with the packages."""
    out = []
    for key, (name, _tail, _usual) in GAMES.items():
        p = _found.get(key)
        if not p or not os.path.isdir(p):
            p = linked(key) if linked(key) and os.path.isdir(linked(key)) else None
            if p is None and not os.environ.get("HASSE_PORTING_STEAM"):      # tests give their own folders
                places = [x for x in (packages_in(key, d) for d in _from_launcher(key) if os.path.isdir(d)) if x]
                p = next((x for x in places if complete(x)), None) or next((x for x in _on_the_drives(key) if complete(x)), None) or (places or [None])[0]
            _found[key] = p
        out.append({"key": key, "name": name, "status": "missing" if not p else "ready" if complete(p) else "incomplete", "package": p})
    return out


# ───────────────────────────────────────────────────────── what opens the files ──
def _ask(url):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "hasse-porting"}), timeout=60) as r:
            return r.read(64 << 20)
    except OSError as ex:
        raise PortingError("data", "Could not reach the service with this game's data: %s" % ex) from ex


def data_of(key, again=False):
    """(keys, mappings file) for the version of the game that is public today."""
    base = os.environ.get("HASSE_PORTING_UEDB", "https://uedb.dev/svc/api/v1")
    folder = engine.home("data")
    names, saved = os.path.join(folder, key + ".usmap"), os.path.join(folder, key + ".json")
    d = _data.get(key)
    if d is None or again:
        try:
            keys, maps = json.loads(_ask("%s/%s/aes" % (base, key))), json.loads(_ask("%s/%s/mappings" % (base, key)))
            d = {"keys": dict({"": keys["mainKey"]}, **{k["guid"]: k["key"] for k in keys.get("dynamicKeys") or []}), "version": maps["version"], "url": maps["mappings"]["ZStandard"]}
            before = None
            try:
                with open(saved, encoding="utf-8") as f:
                    before = json.load(f).get("url")
            except (OSError, ValueError):
                pass
            if before != d["url"] or not os.path.isfile(names):
                head, _, tail = d["url"].partition("://")
                with open(names + ".tmp", "wb") as f:
                    f.write(_ask(head + "://" + urllib.parse.quote(tail)))
                os.replace(names + ".tmp", names)
            with open(saved, "w", encoding="utf-8") as f:   # the name of the version only: what opens the files stays in memory
                json.dump({"url": d["url"], "version": d["version"]}, f)
        except (ValueError, KeyError, TypeError) as ex:
            raise PortingError("data", "The service answered something unexpected about this game.") from ex
        _data[key] = d
    return d["keys"], names


# ──────────────────────────────────────────────────────────────── the reader ──
def online():
    """Fortnite only installs a small part of its skins; the others come from the public address the game itself uses, one by one, when asked.
    HASSE_PORTING_ONLINE=0 turns it off."""
    return os.environ.get("HASSE_PORTING_ONLINE", "1") != "0"


def program():
    """hp-unreal's executable, or None when it is not installed yet."""
    forced = os.environ.get("HASSE_PORTING_UNREAL")
    p = forced or os.path.join(engine.home("engine"), "unreal-" + VERSION, "hp-unreal.exe")
    return p if os.path.isfile(p) else None


class Reader:
    """One open game. One question at a time."""

    def __init__(self, key, paks):
        self.key, self.paks, self.p, self.turn, self.last = key, paks, None, threading.RLock(), time.time()

    def _send(self, question):
        try:
            self.p.stdin.write(json.dumps(question).encode("utf-8") + b"\n")
            self.p.stdin.flush()
            line = self.p.stdout.readline()
            if not line:
                raise OSError("closed")
            return json.loads(line)
        except (OSError, ValueError) as ex:
            self.close()
            raise PortingError("reader", "The reader of this game stopped. Try again.") from ex

    def _open(self):
        if self.p is not None and self.p.poll() is None:
            return
        exe = program()
        if exe is None:
            raise PortingError("no_engine", "The reader for this game is not installed yet.")
        for again in (False, True):
            keys, names = data_of(self.key, again)
            self.p = subprocess.Popen([exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=engine.home("temp"),
                                      creationflags=0x08004000 if sys.platform == "win32" else 0)      # no window, below normal priority: the editor comes first
            r = self._send({"cmd": "open", "game": self.key, "paks": self.paks, "tools": engine.home("tools"), "keys": keys, "mappings": names, "language": "pt-BR",
                            "online": engine.home("online") if self.key == "fortnite" and online() else None})
            if "error" not in r:
                threading.Thread(target=self._rest, args=(self.p,), daemon=True).start()
                return
            self.close()
            if r["error"] != "locked":
                raise PortingError("open", "This game could not be opened: %s" % r.get("message"))
        raise PortingError("locked", "This version of the game cannot be opened yet. Update the game, or try again in a few days.")

    def _rest(self, p):
        while self.p is p and p.poll() is None:
            time.sleep(15)
            if time.time() - self.last > IDLE and self.turn.acquire(blocking=False):
                try:
                    if self.p is p:
                        self.close()
                finally:
                    self.turn.release()

    def ask(self, **question):
        with self.turn:
            self.last = time.time()
            self._open()
            r = self._send(question)
            self.last = time.time()
        if "error" in r:
            raise PortingError(r["error"] if r["error"] != "internal" else "export", r.get("message") or "This item could not be read.")
        return r

    def close(self):
        p, self.p = self.p, None
        if p is not None:
            try:
                p.stdin.close()
                p.wait(2)
            except (OSError, subprocess.TimeoutExpired):
                p.kill()


def reader(key, paks):
    with _lock:
        r = _readers.get(key)
        if r is None or r.paks != paks:
            if r:
                r.close()
            r = _readers[key] = Reader(key, paks)
        return r


def stamp(paks):
    """Changes when the game is updated."""
    s = [(e.name, e.stat().st_size, e.stat().st_mtime_ns) for e in os.scandir(paks) if e.name.endswith((".utoc", ".pak"))]
    return [os.path.normcase(paks), len(s), sum(x[1] for x in s), max((x[2] for x in s), default=0), VERSION + ("" if online() else " local")]
