"""Counter-Strike 2: the names and the pictures the game itself uses for its agents, weapons, knives, gloves and charms.

They come out of the installed game (the item list, the Portuguese texts and the inventory pictures) and are kept in this program's folder."""
import os
import re
import shutil
import tempfile

from . import engine
from .engine import PortingError

PICTURES = ("panorama/images/econ/characters/", "panorama/images/econ/weapons/base_weapons/", "panorama/images/econ/keychains/")
_TOKEN = re.compile(r'//[^\n]*|"((?:[^"\\]|\\.)*)"|([{}])', re.S)


def read_kv(text):
    """Valve's nested key-value text as dictionaries. A repeated group (the item list has some) is merged."""
    root = {}
    stack, key = [root], None
    for m in _TOKEN.finditer(text):                         # a text may go over more than one line
        if m[2] == "{":
            inner = stack[-1].get(key)
            if not isinstance(inner, dict):
                inner = stack[-1][key] = {}
            stack.append(inner)
            key = None
        elif m[2] == "}":
            if len(stack) > 1:
                stack.pop()
            key = None
        elif m[1] is None:                                  # a comment
            continue
        elif key is None:
            key = m[1]
        else:
            stack[-1][key], key = m[1], None
    return root


def _stem(path):
    return path.replace("\\", "/").rsplit("/", 1)[-1].split(".")[0].lower()


def _take(package, inside, folder, decompile=False):
    code, _out, err = engine.run(["-i", package, "-o", folder, "-f", inside] + (["-d"] if decompile else []))
    if code:
        raise PortingError("list", "Could not read %s of the game. %s" % (inside, err[-200:]))
    return os.path.join(folder, *inside.split("/"))


def items(package):
    """{file name of the model: (name on the screen, picture inside the game, English name)}"""
    work = tempfile.mkdtemp(prefix="cs2_", dir=engine.home("temp"))
    try:
        def text(inside):
            with open(_take(package, inside, work), encoding="utf-8", errors="replace") as f:
                return f.read()
        game = read_kv(text("scripts/items/items_game.txt")).get("items_game", {})
        words = [{k.lower(): v for k, v in (read_kv(text("resource/csgo_%s.txt" % lang)).get("lang", {}).get("Tokens") or {}).items() if isinstance(v, str)} for lang in ("brazilian", "english")]
    finally:
        shutil.rmtree(work, ignore_errors=True)
    def say(key, n=0):
        key = key.lstrip("#").lower()
        return " ".join((words[n].get(key) or words[1].get(key) or "").replace('\\"', '"').split())

    prefabs, found = game.get("prefabs", {}), {}

    def value(d, name, deep=0):
        if d.get(name) or deep > 6:
            return d.get(name) or ""
        for p in (d.get("prefab") or "").split():
            v = value(prefabs.get(p, {}), name, deep + 1)
            if v:
                return v
        return ""

    for d in list(game.get("items", {}).values()) + list(prefabs.values()):
        if not isinstance(d, dict):
            continue
        model, name = value(d, "model_player") or value(d, "model_world"), value(d, "item_name")
        picture = value(d, "image_inventory")
        if model and say(name) and picture:
            found.setdefault(_stem(model), (say(name), picture, say(name, 1)))
        if (d.get("name") or "").endswith(("_gloves", "_handwraps", "glove")) or "/glove_" in model:
            found.setdefault(_stem(model), (say(name), picture, say(name, 1)))
    for d in game.get("keychain_definitions", {}).values():
        if isinstance(d, dict) and say(d.get("loc_name", "")):
            found.setdefault(_stem(d.get("pedestal_display_model") or d.get("name", "")), (say(d["loc_name"]), d.get("image_inventory", ""), say(d["loc_name"], 1)))
    return found


def picture(package, inside, stamp):
    """The .png of an inventory picture. The first one asked brings all of its kind: it takes about as long as a single one."""
    kind = next((k for k in PICTURES if ("panorama/images/" + inside).startswith(k)), None)
    if kind is None:
        return None
    root = engine.home("pictures", "cs2")
    mark = os.path.join(root, kind.strip("/").replace("/", "_") + ".txt")
    try:
        with open(mark, encoding="utf-8") as f:
            ready = f.read() == stamp
    except OSError:
        ready = False
    if not ready:
        shutil.rmtree(os.path.join(root, *kind.strip("/").split("/")), ignore_errors=True)
        _take(package, kind, root, True)
        with open(mark, "w", encoding="utf-8") as f:
            f.write(stamp)
    p = os.path.join(root, "panorama", "images", *("%s_png.png" % inside).split("/"))
    return p if os.path.isfile(p) else None
