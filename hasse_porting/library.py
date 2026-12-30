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

from . import cs2, engine, maps, steam, unreal
from .engine import PortingError

# game: ((shelf, pattern), ...). The first match wins; everything else goes to "Props".
SHELVES = {
    "cs2": (
        ("Charms", r"^weapons/keychains/"),
        ("Gloves", r"^agents/.*/glove_"),
        ("Knives", r"^weapons/models/knife/"),
        ("Cases", r"^models/props/crates/(csgo_drop_crate|cs2_drop_crate|crate_)(?!.*_(anims|lock)\.)|^models/crates/|weapon_?case|capsule"),
        ("Agents", r"^agents/models/(ctm|tm)_"),
        ("Weapons", r"^weapons/models/"),
    ),
    "dota2": (("Heroes", r"^models/heroes/"), ("Items", r"^models/items/"), ("Creeps", r"^models/creeps/")),
    "deadlock": (("Heroes", r"^models/heroes"), ("Weapons", r"weapon")),
    "alyx": (("Characters", r"^models/characters/"), ("Weapons", r"weapon")),
}
OTHER = "Props"
# shelves that come first, in this order; the other ones (one per weapon, in Valorant) follow by name
FIRST = {"cs2": ("Agents", "Weapons", "Knives", "Gloves", "Charms", "Cases", "Maps"), "valorant": ("Agents", "Knives", "Charms", "Totems", "Maps"), "fortnite": ("Characters", "Backpacks", "Pickaxes", "Gliders", "Weapons")}
HIDDEN = re.compile(r"(^|/)(editor|dev|tools|error)/|/error\.vmdl_c$|_(gib|physics|collision)\w*\.vmdl_c$", re.I)
NOTICE = (
    "Exported by Hasse Porting from a game installed on this computer.\n"
    "Game: %s\nFile: %s\nDate: %s\n\n"
    "The model belongs to the game's owner. Use it only in fan work, without commercial purpose, and do not share the file.\n"
)
_memory = {}


def games():
    return steam.find_games() + unreal.find_games()


def link(key, folder):
    """Use the folder the person chose for a game; empty goes back to searching for it. Returns the game."""
    if folder:
        if not os.path.isdir(folder):
            raise PortingError("folder", "This folder does not exist.")
        place = unreal.packages_in(key, folder) if key in unreal.GAMES else steam.package_in(key, folder)
        if place is None:
            raise PortingError("not_this_game", "This game is not in that folder.")
        folder = place
    unreal.link(key, folder)
    _memory.pop(key, None)
    return next(g for g in games() if g["key"] == key)


def _game(key):
    for g in games():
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
    if key in unreal.GAMES:
        return _unreal_models(key, game)
    st = os.stat(game["package"])
    stamp = [os.path.normcase(game["package"]), st.st_size, st.st_mtime_ns, engine.VERSION, 5] + ([maps.stamp(game["package"])] if key == "cs2" else [])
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
        known, paints, places = {}, [], []
        if key == "cs2":
            try:
                known, paints, places = cs2.items(game["package"])
            except (PortingError, OSError, ValueError):     # the item list changed its format: the models still come, with plain names
                pass
        with open(cache + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"stamp": stamp, "models": rows, "known": known, "paints": paints, "maps": places}, f, ensure_ascii=False)
        os.replace(cache + ".tmp", cache)
        saved = {"known": known, "paints": paints, "maps": places}
    known, out = saved.get("known") or {}, []
    for p, s in rows:
        if HIDDEN.search(p) or key == "cs2" and p.startswith("characters/"):      # small files that only point to the agents
            continue
        m = {"id": p, "name": nice_name(p), "shelf": shelf_of(key, p), "size": s}
        k = known.get(p.rsplit("/", 1)[-1].split(".")[0].lower())
        if k:
            m.update(name=k[0], icon=k[1], english=k[2])
        elif known and m["shelf"] in ("Agents", "Weapons", "Knives", "Gloves", "Charms", "Cases"):      # magazines, bullets and other loose pieces
            m["shelf"] = OTHER
        out.append(m)
    seen = {}
    for m in out:                                           # agents without a name of their own are told apart by a number
        if m.get("icon") or m.get("english"):
            n = seen[m["shelf"], m["name"]] = seen.get((m["shelf"], m["name"]), 0) + 1
            if n > 1:
                m["name"] += " %d" % n
    bare = {}
    for m in out:
        if m["shelf"] in ("Weapons", "Knives"):
            bare.setdefault(m["id"].rsplit("/", 1)[-1].split(".")[0].lower(), m)
    for p in saved.get("paints") or ():                     # each weapon opens a list of its own, with everything it can wear
        m = bare.get(p["of"])
        if m:
            m["skins"] = m.get("skins", 0) + 1
            out.append({"id": "paint|%s|%s" % (m["id"], p["kit"]), "name": "%s | %s" % (m["name"], p["name"]), "english": "%s | %s" % (m.get("english", ""), p["english"]), "shelf": m["id"], "size": 0, "icon": p["icon"], "of": m["id"], "paint": p})
    out += saved.get("maps") or []                         # each map opens a list of its areas
    _memory[key] = (stamp, out, [plain(" ".join((m["name"], m.get("english", ""), m["id"]))) for m in out])      # ready to search, once
    return out


def _unreal_models(key, game):
    """The items of an Unreal game, with the name and the picture the game itself uses."""
    stamp = unreal.stamp(game["package"])
    if _memory.get(key, (None,))[0] == stamp:
        return _memory[key][1]
    cache = os.path.join(engine.home("lists"), key + ".json")
    try:
        with open(cache, encoding="utf-8") as f:
            saved = json.load(f)
        saved = saved if saved["stamp"] == stamp else None
    except (OSError, ValueError, KeyError, TypeError):
        saved = None
    if saved is None:
        r = unreal.reader(key, game["package"]).ask(cmd="catalog")
        saved = {"stamp": stamp, "models": r["items"], "away": r.get("away", 0)}
        if not r["items"]:
            raise PortingError("list", "Could not read the models of %s." % game["name"])
        if key == "fortnite" and unreal.online() and not r.get("online"):      # without internet the list is short: it is not kept, so it can grow later
            stamp = None
        else:
            with open(cache + ".tmp", "w", encoding="utf-8") as f:
                json.dump(saved, f, ensure_ascii=False)
            os.replace(cache + ".tmp", cache)
    out = [dict(m, size=0) for m in saved["models"]]
    areas = {}
    for m in out:                                           # each map opens a list of its areas
        if m.get("of"):
            areas[m["of"]] = areas.get(m["of"], 0) + 1
    for m in out:
        if m["id"] in areas:
            m["areas"] = areas[m["id"]]
    _memory[key] = (stamp, out, [plain(" ".join((m["name"], m.get("english", ""), m["id"].rsplit("/", 1)[-1]))) for m in out], saved["away"])
    return out


def away(key):
    """How many items the game knows about but keeps on its servers until they are used."""
    return _memory[key][3] if key in unreal.GAMES and len(_memory.get(key, ())) > 3 else 0


def icon(key, model_id, file):
    """The picture the game shows for an item, as .webp (.png in Counter-Strike 2). False: it has none."""
    model = next((m for m in models(key) if m["id"] == model_id), None)
    if model is None or key not in unreal.GAMES and key != "cs2" or not model.get("icon"):
        return False
    end = ".png" if key == "cs2" else ".webp"
    if not os.path.isabs(file) or not file.lower().endswith(end):
        raise PortingError("folder", "Choose a full path ending in %s." % end)
    os.makedirs(os.path.dirname(file), exist_ok=True)
    if key == "cs2":
        package, stamp = _game(key)["package"], json.dumps(_memory[key][0])
        if model.get("paint"):
            source = cs2.painted_picture(package, model["icon"], stamp, [m["icon"] for m in models(key) if m.get("of") == model["of"]])
        else:
            source = cs2.picture(package, model["icon"], stamp)
        if source:
            shutil.copyfile(source, file)
        return bool(source)
    return bool(unreal.reader(key, _game(key)["package"]).ask(cmd="icon", icon=model["icon"], file=file)["done"])


def motions(key, model_id, folder):
    """The movements of a character, as .psa files in the folders the game keeps them (.glb for Counter-Strike 2). Returns {motions, code}."""
    if key not in unreal.GAMES and key != "cs2":
        return {"motions": 0}
    if not folder or not os.path.isabs(folder):
        raise PortingError("folder", "Choose a full folder path.")
    os.makedirs(folder, exist_ok=True)
    if key == "cs2":
        return cs2.motions(_game(key)["package"], model_id, folder)
    return unreal.reader(key, _game(key)["package"]).ask(cmd="motions", id=model_id, folder=folder)


def _first(model_id):
    """The colors of one skin share its address and end in a number: "skin|...|2" -> "skin|...|0"."""
    head, sep, n = model_id.rpartition("|")
    return head + "|0" if sep and head.startswith("skin|") and n.isdigit() else model_id


def shelves(key):
    count, cover = {}, {}
    rows = models(key)
    ids = {m["id"] for m in rows}
    for m in rows:
        if m.get("of"):                                     # it is inside its weapon
            continue
        if _first(m["id"]) != m["id"] and _first(m["id"]) in ids:      # another color of a skin already counted
            continue
        count[m["shelf"]] = count.get(m["shelf"], 0) + 1
        plain_one = "/Standard/" in m["id"]                 # a weapon is shown as it comes from the factory
        if m.get("icon") and (m["shelf"] not in cover or plain_one):       # the game's own picture of one of its items stands for the shelf
            cover[m["shelf"]] = {"id": m["id"], "name": m["name"]}
    order = list(FIRST[key]) + sorted(set(count) - set(FIRST[key])) if key in FIRST else [n for n, _p in SHELVES[key]] + [OTHER]
    return [dict({"name": n, "models": count[n]}, **({"cover": cover[n]} if n in cover else {})) for n in order if n in count]


def search(key, query="", shelf="", offset=0, limit=60):
    """(how many match, one page of them)"""
    words = plain(query).split()
    rows = models(key)
    hits = [m for m, text in zip(rows, _memory[key][2]) if (not shelf or m["shelf"].lower() == shelf.lower()) and all(w in text for w in words)]
    first, colors = {m["id"]: m for m in rows}, {}
    for m in rows:
        if m["id"].startswith("skin|") and _first(m["id"]) in first:
            colors.setdefault(_first(m["id"]), []).append(m)
    out = {}
    for m in hits:                                          # one row for each skin, with its colors inside
        m = first.get(_first(m["id"]), m)
        c = colors.get(m["id"], ())
        out[m["id"]] = dict(m, variants=[{"id": x["id"], "name": x["name"]} for x in c]) if len(c) > 1 else m
    hits = list(out.values())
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


def materials_of(glb):
    """The game files of the materials of a .glb."""
    with open(glb, "rb") as f:
        length = struct.unpack("<4sIII4s", f.read(20))[3]
        data = json.loads(f.read(length))
    return [n for n in (m.get("extras", {}).get("vmat", {}).get("Name", "") for m in data.get("materials", [])) if n.endswith(".vmat")]


def body_material(glb, old):
    """The game file of the material a paint goes on: the weapon has one body for the older paints and another for the new ones."""
    with open(glb, "rb") as f:
        length = struct.unpack("<4sIII4s", f.read(20))[3]
        data = json.loads(f.read(length))
    meshes = data["meshes"]
    mesh = next((m for m in meshes if ("legacy" in m.get("name", "")) == old), meshes[0])
    names = [data["materials"][p["material"]].get("extras", {}).get("vmat", {}).get("Name", "") for p in mesh["primitives"] if "material" in p]
    found = next((n for n in names if n and "sticker" not in n), None)
    if not found:
        raise PortingError("export", "This weapon has no place for paint.")
    return found


def _safe(text):
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", text).strip(" .")
    return re.sub(r"\s+", " ", text)[:80] or "Model"


def export(key, model_id, folder, animations=False):
    """Export one model as .glb. Returns {file, files, missing}; `missing` are textures the game did not have."""
    game = _game(key)
    model = next((m for m in models(key) if m["id"] == model_id), None)
    if model is None or key not in unreal.GAMES and re.search(r"[,*?]", model_id):
        raise PortingError("model_unknown", "This model is not in the game.")
    if not folder or not os.path.isabs(folder):
        raise PortingError("folder", "Choose a full folder path to save the model.")
    if model.get("areas"):
        raise PortingError("model_unknown", "A whole map does not fit in a scene. Choose one of its areas.")
    if model.get("boxes"):
        tag = hashlib.sha256(model_id.encode("utf-8")).hexdigest()[:6]
        final = os.path.join(folder, _safe(game["name"]), "Maps", "%s %s" % (_safe(model["name"]), tag))
        os.makedirs(final, exist_ok=True)
        files = maps.export(game["package"], model, final)
        with open(os.path.join(final, "SOURCE.txt"), "w", encoding="utf-8") as f:
            f.write(NOTICE % (game["name"], model_id, time.strftime("%Y-%m-%d")))
        return {"file": files[-1], "files": files, "missing": [], "boxes": model["boxes"]}
    paint = model.get("paint")
    if paint:
        model_id = model["of"]
    if key in unreal.GAMES:
        tag = hashlib.sha256(model_id.encode("utf-8")).hexdigest()[:6]
        final = os.path.join(folder, _safe(game["name"]), "Maps" if model.get("of") else _safe(model["shelf"]), "%s %s" % (_safe(model["name"]), tag))
        os.makedirs(final, exist_ok=True)
        r = unreal.reader(key, game["package"]).ask(cmd="export", id=model_id, folder=final)
        with open(os.path.join(final, "SOURCE.txt"), "w", encoding="utf-8") as f:
            f.write(NOTICE % (game["name"], model_id, time.strftime("%Y-%m-%d")))
        return {"file": r["file"], "files": [os.path.join(final, n) for n in sorted(os.listdir(final))], "parts": r["parts"], "missing": r["missing"], **({"boxes": r["boxes"]} if r.get("boxes") else {})}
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
        tag = hashlib.sha256(model["id"].encode("utf-8")).hexdigest()[:6]
        final = os.path.join(folder, _safe(game["name"]), "Skins" if paint else _safe(model["shelf"]), "%s %s" % (_safe(model["name"]), tag))
        os.makedirs(final, exist_ok=True)
        extra = {"paint": cs2.recipe(game["package"], paint, body_material(glb, paint["old"]), final)} if paint else {}
        if model["shelf"] == "Cases" and key == "cs2":
            extra["decals"] = cs2.decals(game["package"], materials_of(glb), final)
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
        return {"file": files[-1], "files": files, "missing": missing, **extra}
    finally:
        shutil.rmtree(work, ignore_errors=True)
