"""Counter-Strike 2: the names and the pictures the game itself uses for its agents, weapons, knives, gloves, charms and maps.

They come out of the installed game (the item list, the Portuguese texts and the inventory pictures) and are kept in this program's folder."""
import json
import os
import re
import shutil
import tempfile

from . import engine, maps
from .engine import PortingError

PAINTED = "panorama/images/econ/default_generated/"
VMATS = "materials/models/weapons/customization/paints/vmats/%s.vmat"
PICTURES = ("panorama/images/econ/characters/", "panorama/images/econ/weapons/base_weapons/", "panorama/images/econ/keychains/", "panorama/images/econ/weapon_cases/", "panorama/images/map_icons/screenshots/360p/")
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
    """({file name of the model: (name on the screen, picture inside the game, English name)}, the painted weapons, the maps with their areas)"""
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
    return found, _paints(package, game, value, say), maps.rows(package, say)


def _paints(package, game, value, say):
    """Every painted weapon and knife the game has a picture of: [{of, kit, name, english, icon, recipe, old}]."""
    code, out, _err = engine.run(["-i", package, "--vpk_list", "-e", "vtex_c,vmat_c,vcompmat_c"])
    files = {line.split(" CRC:")[0].strip().replace("\\", "/") for line in out.splitlines()} if not code else set()
    recipes = {_stem(f): f[:-2] for f in files if f.endswith(".vcompmat_c") and f.startswith("weapons/")}
    kits = {k["name"]: k for k in game.get("paint_kits", {}).values() if isinstance(k, dict) and k.get("name")}
    guns = {d["name"]: d for d in game.get("items", {}).values() if isinstance(d, dict) and str(d.get("name", "")).startswith("weapon_")}
    order, rows = sorted(guns, key=len, reverse=True), []
    for f in sorted(files):
        if not f.startswith(PAINTED) or not f.endswith("_light_png.vtex_c"):
            continue
        both = f[len(PAINTED):-len("_light_png.vtex_c")]
        gun = next((g for g in order if both.startswith(g + "_")), None)
        kit = both[len(gun) + 1:] if gun else ""
        k = kits.get(kit)
        recipe = VMATS % kit if VMATS % kit + "_c" in files else recipes.get(kit)
        if not k or not recipe:
            continue
        model, tag = value(guns[gun], "model_player") or value(guns[gun], "model_world"), k.get("description_tag", "")
        if not model or not say(tag):
            continue
        rows.append({"of": _stem(model), "kit": kit, "name": say(tag), "english": say(tag, 1), "icon": "econ/default_generated/%s_light" % both, "recipe": recipe, "old": k.get("use_legacy_model") == "1", "style": int(k.get("style") or 1) - 1})
    return rows


_PAIR = re.compile(r'^\s*"([^"]+)"\s+"([^"]*)"', re.M)


def _values(text):
    return dict(_PAIR.findall(text))


def _loose(text):
    """The choices of a newer recipe, under the names the older ones use."""
    v = {}
    for part in re.split(r'm_strName = "', text)[1:]:
        name, body = part.split('"', 1)
        m = re.search(r"m_cValueColor4 = \[([^\]]+)\]", body)
        if name.startswith("g_vColor") and m:
            v[name] = "[%s 1.0]" % " ".join("%.6f" % (float(x) / 255) for x in m[1].split(",")[:3])
        elif name.startswith("g_t"):
            m = re.search(r'm_strTextureRuntimeResourcePath = resource_name:"([^"]+)"', body)
            if m:
                v[name] = m[1]
        elif "TYPE_BOOLEAN" in body:
            v[name] = "1" if re.search(r"m_bValueBoolean = true", body) else "0"
        else:
            x, y = (re.search(r"m_flValueFloat%s = (\S+)" % a, body) for a in "XY")
            if x:
                v[name] = "[%s %s 0.0 0.0]" % (x[1], y[1] if y else "0.0") if "TYPE_FLOAT2" in body else x[1]
    if v.get("g_tPattern"):
        v["TexturePattern"] = v["g_tPattern"]
    if v.get("g_bOverrideDefaultMasks") == "1" and v.get("g_tPaintByNumberMasks"):
        v["TextureMasks1"] = v["g_tPaintByNumberMasks"]
    return v


def recipe(package, paint, vmat, folder):
    """What is needed to paint a weapon: paint.json and the pictures it points to, in a folder of its own.

    `vmat` is the material of the bare weapon; it says which file has the masks. The painting itself is left to who asked."""
    work = tempfile.mkdtemp(prefix="paint_", dir=engine.home("temp"))
    try:
        def text(inside):
            _take(package, inside + "_c", work, True)
            with open(os.path.join(work, *inside.split("/")), encoding="utf-8", errors="replace") as f:
                return f.read()
        inputs = _values(text(vmat)).get("composite_inputs")
        if not inputs:
            raise PortingError("export", "This weapon has no place for paint.")
        gun, t = _values(text(inputs)), text(paint["recipe"])
        new = paint["recipe"].endswith(".vcompmat")
        tint = _loose(t) if new else _values(t)
        tint["F_PAINT_STYLE"] = str(paint["style"]) if new else tint.get("F_PAINT_STYLE", "0")
        out = os.path.join(folder, "paint")
        os.makedirs(out, exist_ok=True)
        keep = {"paint": {k: v for k, v in tint.items() if re.match(r"g_(vColor|flPattern|vPattern|flPaint|flColor|bIgnore)|F_PAINT", k)}, "weapon": {k: v for k, v in gun.items() if re.match(r"g_fl(Uv|Weapon)", k)}}
        for group, source, names in (("paint", tint, ("TexturePattern", "TextureMasks1")), ("weapon", gun, ("TextureColor1", "TextureRoughness1", "TextureMetalness1", "TextureMasks1", "TexturePosition1", "TextureSurface1"))):
            for n in names:
                inside = source.get(n) or ""
                if not inside or "/default/" in inside:
                    continue
                if inside.endswith(".vtex"):
                    _take(package, inside + "_c", work, True)
                    inside = inside[:-5] + ".png"
                p = os.path.join(work, *inside.split("/"))
                if os.path.isfile(p):
                    name = "%s_%s%s" % (group, n, os.path.splitext(p)[1])
                    shutil.copyfile(p, os.path.join(out, name))
                    keep[group][n] = name
        with open(os.path.join(out, "paint.json"), "w", encoding="utf-8") as f:
            json.dump(dict(keep, material=vmat), f, indent=1)
        return os.path.join(out, "paint.json")
    finally:
        shutil.rmtree(work, ignore_errors=True)


def painted_picture(package, inside, stamp, all_of_it):
    """The .png of a painted weapon. The first one asked brings the ones of the same weapon: all weapons together take minutes."""
    root = engine.home("pictures", "cs2")
    path = lambda i: os.path.join(root, "panorama", "images", *("%s_png.png" % i).split("/"))
    mark = os.path.join(root, "painted.txt")
    try:
        with open(mark, encoding="utf-8") as f:
            ready = f.read() == stamp
    except OSError:
        ready = False
    if not ready:                                           # the game was updated: the old pictures go away
        shutil.rmtree(os.path.join(root, *PAINTED.strip("/").split("/")), ignore_errors=True)
        with open(mark, "w", encoding="utf-8") as f:
            f.write(stamp)
    if not os.path.isfile(path(inside)):
        want = [i for i in all_of_it if not os.path.isfile(path(i))]
        for n in range(0, len(want), 80):                   # a command line has a limit of size
            _take(package, ",".join("panorama/images/%s_png.vtex_c" % i for i in want[n:n + 80]), root, True)
    return path(inside) if os.path.isfile(path(inside)) else None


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


def decals(package, vmats, folder):
    """The symbols painted over a material (the logo of a case): {material: [picture, transparency]}. The .glb only knows the paint below them."""
    work, found = tempfile.mkdtemp(prefix="decal_", dir=engine.home("temp")), {}
    try:
        for vmat in dict.fromkeys(vmats):
            try:
                with open(_take(package, vmat + "_c", work, True)[:-2], encoding="utf-8", errors="replace") as f:
                    text = f.read()
            except (PortingError, OSError):
                continue
            files = []
            for name in ("TextureDecal", "TextureDecalTranslucency"):
                m = re.search(r'"%s"\s+"([^"\[]+\.png)"' % name, text)
                source = os.path.join(work, *m[1].split("/")) if m else ""
                if os.path.isfile(source):
                    files.append(os.path.join(folder, os.path.basename(source)))
                    shutil.copyfile(source, files[-1])
            if len(files) == 2:
                found[vmat] = files
        return found
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ── the movements of the agents: every one of them shares the same skeleton
ANIMS = "animation/anims/"
KINDS = (("pose", r"ui_anims/inventory_pose/"), ("celebrate", r"ui_anims/end_round/celebrate/"), ("defeat", r"ui_anims/end_round/defeat/"), ("mvp", r"ui_anims/mvp/"),
         ("intro", r"ui_anims/(intro_anims|team_select|wingman|rush)/"), ("menu", r"ui_anims/main_menu/"), ("buy", r"ui_anims/buy_menu/"),
         ("base", r"world/(rifle|pistol|knife)/_default_\w+/(idle(_crouch)?|(run|walk|crouch)_[nsew]|jump_stand|inair_stand)_(rifle|pistol|knife)$"),
         ("weapon", r"world/(rifle|pistol|knife|grenade|equipment)/(?!_default_(rifle|pistol|knife))\w+/(?!turn_)"), ("death", r"world/shared/death_(?!poses)"), ("defuse", r"world/shared/defuse/"))
_CLIPS = {}


def motions(package, model_id, folder):
    """For an agent, writes list.json with every movement it can do ({id, kind, name}). For one of those ids, brings that movement as .glb."""
    if model_id.startswith("clip|"):
        inside = model_id[5:]
        if not re.fullmatch(r"animation/anims/[\w/]+\.vnmclip_c", inside):
            raise PortingError("model_unknown", "This movement is not in the game.")
        work = tempfile.mkdtemp(prefix="clip_", dir=engine.home("temp"))
        try:
            code, out, err = engine.run(["-i", package, "-o", work, "-f", inside, "-d", "--gltf_export_format", "glb", "--gltf_export_animations"])
            made = os.path.join(work, *inside.split("/"))[:-len(".vnmclip_c")] + ".glb"
            if code or not os.path.isfile(made):
                raise PortingError("export", "This movement could not be exported. %s" % (err or out).strip()[-200:])
            final = os.path.join(folder, _stem(inside) + ".glb")
            shutil.move(made, final)
            return {"motions": 1, "file": final}
        finally:
            shutil.rmtree(work, ignore_errors=True)
    side = re.match(r"agents/models/(ctm|tm)_", model_id)
    if not side:
        return {"motions": 0}
    st = os.stat(package)
    if package not in _CLIPS or _CLIPS[package][0] != st.st_mtime_ns:
        _code, out, _err = engine.run(["-i", package, "--vpk_list", "-e", "vnmclip_c"])
        _CLIPS[package] = st.st_mtime_ns, sorted(set(re.findall(r"^(animation/anims/\S+?\.vnmclip(?:\+\w+\.vnmclip)?_c)", out.replace("\\", "/"), re.M)))
    every = _CLIPS[package][1]
    delta = {x.replace(".vnmclip+non_additive", "") for x in every if "+non_additive" in x}      # these only hold the difference to another pose
    mine, rows = "ct" if side[1] == "ctm" else "t", []
    for x in every:
        if "+" in x or x in delta or x.endswith(("_silent.vnmclip_c", "_gun.vnmclip_c")):
            continue
        p = x[len(ANIMS):-len(".vnmclip_c")]
        kind = next((k for k, r in KINDS if re.match(r, p)), None)
        if kind is None or kind in ("menu", "buy") and "/%s/" % mine not in p:
            continue
        rows.append({"id": "clip|" + x, "kind": kind, "name": "", "own": "/%s/" % mine in p})
    order = [k for k, _r in KINDS]
    rows.sort(key=lambda r: (order.index(r["kind"]), not r["own"], r["id"]))
    with open(os.path.join(folder, "list.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f)
    return {"motions": len(rows)}
