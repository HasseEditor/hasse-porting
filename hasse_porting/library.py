"""List, search and export the models of an installed game."""
import hashlib
import json
import os
import re
import shutil
import struct
import tempfile
import time
import unicodedata
import urllib.parse

from . import engine, steam
from .engine import PortingError

# game: ((shelf, pattern), ...). The first match wins; everything else goes to "Props".
SHELVES = {
    "cs2": (
        ("Gloves", r"glove|/arms/"),
        ("Knives", r"^weapons/.*(knife|bayonet|karambit)"),
        ("Charms", r"keychain|charm"),
        ("Cases", r"^models/crates/|weapon_?case|capsule"),
        ("Agents", r"^(agents|characters)/"),
        ("Weapons", r"^weapons/"),
    ),
    "dota2": (("Heroes", r"^models/heroes/"), ("Items", r"^models/items/"), ("Creeps", r"^models/creeps/")),
    "deadlock": (("Heroes", r"^models/heroes"), ("Weapons", r"weapon")),
    "alyx": (("Characters", r"^models/characters/"), ("Weapons", r"weapon")),
}
OTHER = "Props"
HIDDEN = re.compile(r"(^|/)(editor|dev|tools|error)/|/error\.vmdl_c$|_(gib|physics|collision)\w*\.vmdl_c$", re.I)
NOTICE = (
    "Exported by Hasse Porting from a game installed on this computer.\n"
    "Game: %s\nFile: %s\nDate: %s\n\n"
    "The model belongs to the game's owner. Use it only in fan work, without commercial purpose, and do not share the file.\n"
)
_memory = {}


def _game(key):
    for g in steam.find_games():
        if g["key"] == key:
            if g["status"] != "ready":
                raise PortingError("game_" + g["status"], "%s is not completely installed on this computer." % g["name"])
            return g
    raise PortingError("game_unknown", "Unknown game: %s" % key)


def plain(text):
    text = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def nice_name(path):
    """weapons/models/ak47/weapon_rif_ak47.vmdl_c -> Ak47"""
    name = path.rsplit("/", 1)[-1].split(".")[0]
    name = re.sub(r"^(weapon_(rif|pist|smg|snip|mach|shot|knife)_|weapon_|ctm_|tm_)", "", name) or name
    return " ".join(w.capitalize() for w in re.split(r"[_\-]+", name) if w) or path


def shelf_of(game, path):
    return next((name for name, pattern in SHELVES[game] if re.search(pattern, path, re.I)), OTHER)


def read_listing(text):
    """The model paths in the output of `--vpk_list`."""
    found = (re.match(r"(\S.*?\.vmdl_c)(\s+CRC:\S+)?(\s+size:(\d+))?\s*$", line) for line in text.splitlines())
    return [(m[1].replace("\\", "/"), int(m[4] or 0)) for m in found if m]


def models(key):
    """Every model of the game: [{id, name, shelf, size}]. Kept on disk until the game is updated."""
    game = _game(key)
    st = os.stat(game["package"])
    stamp = [os.path.normcase(game["package"]), st.st_size, st.st_mtime_ns, engine.VERSION, 1]
    if _memory.get(key, (None,))[0] == stamp:
        return _memory[key][1]
    cache = os.path.join(engine.home("lists"), key + ".json")
    try:
        with open(cache, encoding="utf-8") as f:
            saved = json.load(f)
        rows = saved["models"] if saved["stamp"] == stamp else None
    except (OSError, ValueError, KeyError, TypeError):
        rows = None
    if rows is None:
        code, out, err = engine.run(["-i", game["package"], "--vpk_list", "-e", "vmdl_c"])
        rows = read_listing(out)
        if code or not rows:
            raise PortingError("list", "Could not read the models of %s. %s" % (game["name"], err.strip()[-300:]))
        with open(cache + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"stamp": stamp, "models": rows}, f)
        os.replace(cache + ".tmp", cache)
    out = [{"id": p, "name": nice_name(p), "shelf": shelf_of(key, p), "size": s} for p, s in rows if not HIDDEN.search(p)]
    _memory[key] = (stamp, out, [plain(m["name"] + " " + m["id"]) for m in out])      # ready to search, once
    return out


def shelves(key):
    count = {}
    for m in models(key):
        count[m["shelf"]] = count.get(m["shelf"], 0) + 1
    order = [n for n, _p in SHELVES[key]] + [OTHER]
    return [{"name": n, "models": count[n]} for n in order if n in count]


def search(key, query="", shelf="", offset=0, limit=60):
    """(how many match, one page of them)"""
    words = plain(query).split()
    rows = models(key)
    hits = [m for m, text in zip(rows, _memory[key][2]) if (not shelf or m["shelf"].lower() == shelf.lower()) and all(w in text for w in words)]
    hits.sort(key=lambda m: (m["name"].lower(), m["id"]))
    offset, limit = max(0, int(offset)), min(200, max(1, int(limit)))
    return len(hits), hits[offset:offset + limit]


def images_of(glb):
    """The image files a .glb points to, and whether it has any mesh."""
    with open(glb, "rb") as f:
        magic, _version, _size, length, kind = struct.unpack("<4sIII4s", f.read(20))
        if magic != b"glTF" or kind != b"JSON":
            raise PortingError("export", "The exported file is not a valid .glb.")
        data = json.loads(f.read(length))
    return [urllib.parse.unquote(i["uri"]) for i in data.get("images", []) if i.get("uri") and not i["uri"].startswith("data:")], bool(data.get("meshes"))


def _safe(text):
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", text).strip(" .")
    return re.sub(r"\s+", " ", text)[:80] or "Model"


def export(key, model_id, folder, animations=False):
    """Export one model as .glb. Returns {file, files, missing}; `missing` are textures the game did not have."""
    game = _game(key)
    model = next((m for m in models(key) if m["id"] == model_id), None)
    if model is None or re.search(r"[,*?]", model_id):
        raise PortingError("model_unknown", "This model is not in the game.")
    if not folder or not os.path.isabs(folder):
        raise PortingError("folder", "Choose a full folder path to save the model.")
    work = tempfile.mkdtemp(prefix="export_", dir=engine.home("temp"))
    try:
        args = ["-i", game["package"], "-o", work + os.sep, "-f", model_id, "-d", "--gltf_export_format", "glb",
                "--gltf_export_materials", "--gltf_textures_adapt"] + (["--gltf_export_animations"] if animations else [])
        code, out, err = engine.run(args, timeout=1800)
        base = model_id.rsplit("/", 1)[-1][:-len(".vmdl_c")]
        glb = os.path.join(work, *model_id.split("/")[:-1], base + ".glb")
        if code or not os.path.isfile(glb):
            raise PortingError("export", "This model could not be exported. %s" % (err or out).strip()[-300:])
        images, mesh = images_of(glb)
        if not mesh:
            raise PortingError("empty", "This file has no visible model, only movement or physics.")
        # the same name may exist in two folders of the game, so the id is part of the folder name
        tag = hashlib.sha256(model_id.encode("utf-8")).hexdigest()[:6]
        final = os.path.join(folder, _safe(game["name"]), _safe(model["shelf"]), "%s %s" % (_safe(model["name"]), tag))
        os.makedirs(final, exist_ok=True)
        files = []
        for name in dict.fromkeys(images + [base + ".glb"]):      # the model goes last: whoever sees it finds the textures ready
            source = os.path.normpath(os.path.join(os.path.dirname(glb), name))
            target = os.path.normpath(os.path.join(final, name))
            if os.path.commonpath([source, work]) != os.path.normpath(work) or os.path.commonpath([target, final]) != os.path.normpath(final):
                raise PortingError("export", "The exported model points to a file outside its folder.")
            if os.path.isfile(source):
                os.makedirs(os.path.dirname(target), exist_ok=True)
                shutil.move(source, target)
                files.append(target)
        with open(os.path.join(final, "SOURCE.txt"), "w", encoding="utf-8") as f:
            f.write(NOTICE % (game["name"], model_id, time.strftime("%Y-%m-%d")))
        missing = sorted(set(re.findall(r'Failed to load "([^"]+\.(?:vmat|vtex)_c)"', out + err)))
        return {"file": files[-1], "files": files, "missing": missing}
    finally:
        shutil.rmtree(work, ignore_errors=True)
