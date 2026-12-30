"""Counter-Strike 2 maps, one area at a time.

The game itself says where each place of a map is and what it is called (it is the name shown under the radar). An area is the piece of the map
around those places. The whole map is exported once and kept until another map is asked for."""
import array
import concurrent.futures
import json
import os
import re
import shutil
import struct
import tempfile
import urllib.parse

from . import engine
from .engine import PortingError

NAMES = re.compile(r"^(de|cs|ar)_[a-z0-9_]+$")
METRE = .0254
# how far an area goes beyond the place the game marks (metres): the place is where people walk, the walls stand around it
SIDE, UP, DOWN = 1.0, 4.0, .6
SKIP = re.compile(r"(^|/)tools/|skybox|/sky_|_sky\.", re.I)
KEEP = ("POSITION", "NORMAL", "TANGENT", "TEXCOORD_0")
FAR = 1 << 31                  # marks a corner made by the cut, until the others are counted
_SIZE = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
_KIND = {5121: "B", 5123: "H", 5125: "I", 5126: "f"}


def packages(package):
    """{name of the map: its .vpk}, beside the main package of the game."""
    folder = os.path.join(os.path.dirname(package), "maps")
    try:
        files = os.listdir(folder)
    except OSError:
        return {}
    return {f[:-4]: os.path.join(folder, f) for f in sorted(files) if f.endswith(".vpk") and NAMES.match(f[:-4]) and not f.endswith("_vanity.vpk")}


def stamp(package):
    out = []
    for name, p in packages(package).items():
        st = os.stat(p)
        out.append([name, st.st_size, st.st_mtime_ns])
    return out


def read_places(text):
    """[(place, origin, model)] of a decompiled entity list."""
    found = []
    for block in re.split(r"^====\d+====$", text, flags=re.M):
        if not re.search(r'^classname\s+"env_cs_place"', block, re.M):
            continue
        name = re.search(r'^place_name\s+"([^"]+)"', block, re.M)
        model = re.search(r'^model\s+(?:resource_name:)?"([^"]+\.vmdl)"', block, re.M)
        origin = re.search(r"^origin\s+\[([^\]]+)\]", block, re.M)
        if name and model:
            found.append((name[1], [float(x) for x in origin[1].split(",")] if origin else [0.0, 0.0, 0.0], model[1]))
    return found


def _glb(path):
    with open(path, "rb") as f:
        magic, _version, _size, length, _kind = struct.unpack("<4sIII4s", f.read(20))
        if magic != b"glTF":
            raise PortingError("export", "The exported file is not a valid .glb.")
        return json.loads(f.read(length)), 20 + length + 8


def _bounds(path):
    """The box of a physics .glb, in the game's own units."""
    data, _start = _glb(path)
    boxes = [(a["min"], a["max"]) for m in data.get("meshes", ()) for p in m["primitives"]
             for a in (data["accessors"][p["attributes"]["POSITION"]],) if "min" in a]
    if not boxes:
        return None
    return [min(b[0][i] for b in boxes) for i in range(3)], [max(b[1][i] for b in boxes) for i in range(3)]


def places(name, vpk):
    """{place: [box]} of one map; a box is (min, max) in the metres of the exported file."""
    work = tempfile.mkdtemp(prefix="map_", dir=engine.home("temp"))
    try:
        inside = "maps/%s/entities/default_ents.vents_c" % name
        code, _out, err = engine.run(["-i", vpk, "-f", inside, "-d", "-o", work + os.sep])
        try:
            with open(os.path.join(work, *inside[:-2].split("/")), encoding="utf-8", errors="replace") as f:
                found = read_places(f.read())
        except OSError:
            raise PortingError("list", "Could not read the areas of %s. %s" % (name, err[-200:]))
        models = sorted({m for _n, _o, m in found})
        for n in range(0, len(models), 40):                 # a command line has a limit of size
            engine.run(["-i", vpk, "-f", ",".join(m + "_c" for m in models[n:n + 40]), "-o", work + os.sep, "-d", "--gltf_export_format", "glb"])
        out = {}
        for place, origin, model in found:
            p = os.path.join(work, *model[:-len(".vmdl")].split("/")) + "_physics.glb"
            box = _bounds(p) if os.path.isfile(p) else None
            if box:
                lo, hi = ([(v[i] + origin[i]) * METRE for i in (1, 2, 0)] for v in box)      # the file has y, z, x of the game
                out.setdefault(place, []).append((lo, hi))
        return out
    finally:
        shutil.rmtree(work, ignore_errors=True)


def rows(package, say):
    """The maps and their areas, as rows of the model list. `say(key, language)` gives the words of the game."""
    def look(both):
        try:
            return places(*both)
        except (PortingError, OSError, ValueError):         # one map that changed its format does not take the others away
            return None

    out, titles = [], set()
    every = list(packages(package).items())
    with concurrent.futures.ThreadPoolExecutor(4) as several:
        areas = list(several.map(look, every))
    for (name, _vpk), found in zip(every, areas):
        if not found:
            continue
        of = "map|" + name
        plain = " ".join(w.capitalize() for w in name.split("_")[1:])
        title, english = say("SFUI_Map_" + name) or plain, say("SFUI_Map_" + name, 1) or plain
        if title in titles and name.endswith("_night"):     # the game calls both of them Ancient
            title, english = title + " (Noite)", english + " (Night)"
        titles.add(title)
        out.append({"id": of, "name": title, "english": english, "shelf": "Maps", "size": 0, "areas": len(found), "icon": "map_icons/screenshots/360p/" + name})
        for place, boxes in found.items():
            bare = re.sub(r"(?<=[a-z])(?=[A-Z0-9])", " ", place)
            out.append({"id": of + "|" + place, "name": "%s | %s" % (title, say(place) or bare), "english": "%s | %s" % (english, say(place, 1) or bare),
                        "shelf": of, "size": 0, "of": of, "boxes": boxes})
    return out


def _whole(game_folder, name, vpk):
    """The whole map as .glb with its pictures. Kept while it is the last one asked for."""
    st = os.stat(vpk)
    mark = "%s %d %d %s" % (name, st.st_size, st.st_mtime_ns, engine.VERSION)
    home = engine.home("map")
    glb = os.path.join(home, "maps", name, "worldnodes", "n0.glb")
    try:
        with open(os.path.join(home, "ready.txt"), encoding="utf-8") as f:
            if f.read() == mark and os.path.isfile(glb):
                return glb
    except OSError:
        pass
    shutil.rmtree(home, ignore_errors=True)
    os.makedirs(home, exist_ok=True)
    code, out, err = engine.run(["-i", vpk, "-f", "maps/%s/worldnodes/n0.vwnod_c" % name, "-o", home + os.sep, "-d", "--game", game_folder,
                                 "--gltf_export_format", "glb", "--gltf_export_materials", "--gltf_textures_adapt"], timeout=1800)
    if code or not os.path.isfile(glb):
        raise PortingError("export", "This map could not be exported. %s" % (err or out).strip()[-300:])
    with open(os.path.join(home, "ready.txt"), "w", encoding="utf-8") as f:
        f.write(mark)
    return glb


def _near(lo, hi, boxes):
    return any(all(lo[i] <= b[1][i] and hi[i] >= b[0][i] for i in range(3)) for b in boxes)


def cut(glb, boxes, target):
    """Write `target` with only what stands in the area. Returns the pictures it needs (relative paths)."""
    data, start = _glb(glb)
    wide = [([b[0][0] - SIDE, b[0][1] - DOWN, b[0][2] - SIDE], [b[1][0] + SIDE, b[1][1] + UP, b[1][2] + SIDE]) for b in boxes]
    views, accessors = data["bufferViews"], data["accessors"]
    body = bytearray()
    new = {"asset": {"version": "2.0", "generator": "hasse-porting"}, "scene": 0, "scenes": [{"nodes": []}], "nodes": [], "meshes": [], "accessors": [],
           "bufferViews": [], "materials": [], "textures": [], "images": [], "samplers": data.get("samplers", [])}
    used = {}

    def put(values, kind, shape, count, bounds=None, index=False):
        while len(body) % 4:
            body.append(0)
        raw = values.tobytes()
        new["bufferViews"].append({"buffer": 0, "byteOffset": len(body), "byteLength": len(raw), "target": 34963 if index else 34962})
        body.extend(raw)
        a = {"bufferView": len(new["bufferViews"]) - 1, "componentType": kind, "count": count, "type": shape}
        if bounds:
            a["min"], a["max"] = bounds
        new["accessors"].append(a)
        return len(new["accessors"]) - 1

    with open(glb, "rb") as f:
        def read(i):
            a = accessors[i]
            v, n = views[a["bufferView"]], _SIZE[a["type"]]
            item = struct.calcsize(_KIND[a["componentType"]]) * n
            step = v.get("byteStride") or item
            f.seek(start + v.get("byteOffset", 0) + a.get("byteOffset", 0))
            raw = f.read(step * a["count"])
            if step != item:
                raw = b"".join(raw[k * step:k * step + item] for k in range(a["count"]))
            out = array.array(_KIND[a["componentType"]])
            out.frombytes(raw)
            return out, n

        for node in data["nodes"]:
            if "mesh" not in node or "skin" in node:
                continue
            m = node.get("matrix")
            parts = []
            for p in data["meshes"][node["mesh"]]["primitives"]:
                material = data["materials"][p["material"]] if "material" in p else {}
                vmat = material.get("extras", {}).get("vmat", {}).get("Name", "") or material.get("name", "")
                if "indices" not in p or p.get("mode", 4) != 4 or SKIP.search(vmat):
                    continue
                a = accessors[p["attributes"]["POSITION"]]
                if m is None and "min" in a and not _near(a["min"], a["max"], wide):
                    continue
                pos, _n = read(p["attributes"]["POSITION"])
                if m is None:
                    x, y, z = pos[0::3], pos[1::3], pos[2::3]
                else:
                    x, y, z = (array.array("f", (m[r] * pos[k] + m[4 + r] * pos[k + 1] + m[8 + r] * pos[k + 2] + m[12 + r] for k in range(0, len(pos), 3))) for r in range(3))
                index, _n = read(p["indices"])
                names = [n for n in KEEP if n in p["attributes"]]
                source = [read(p["attributes"][n]) if n != "POSITION" else (pos, 3) for n in names]
                order, faces, extra = {}, array.array("I"), []

                def corner(i):
                    return order.setdefault(i, len(order))

                pending = []                                # what crosses the edge of the area is cut there, after the whole pieces are counted
                for k in range(0, len(index) - 2, 3):
                    t = index[k], index[k + 1], index[k + 2]
                    tx, ty, tz = [x[i] for i in t], [y[i] for i in t], [z[i] for i in t]
                    lo, hi = (min(tx), min(ty), min(tz)), (max(tx), max(ty), max(tz))
                    touched = [b for b in wide if lo[0] <= b[1][0] and hi[0] >= b[0][0] and lo[1] <= b[1][1] and hi[1] >= b[0][1] and lo[2] <= b[1][2] and hi[2] >= b[0][2]]
                    if any(all(lo[a] >= b[0][a] and hi[a] <= b[1][a] for a in range(3)) for b in touched):
                        faces.extend(corner(i) for i in t)
                    elif touched:
                        pending.append((t, touched))
                for t, touched in pending:
                    whole = [((x[i], y[i], z[i]), w) for i, w in zip(t, ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)))]
                    for b in touched:
                        piece = _clip(whole, *b)
                        if len(piece) < 3:
                            continue
                        first = len(extra)
                        extra.extend((t, w) for _p, w in piece)
                        for n in range(1, len(piece) - 1):
                            faces.extend((FAR + first, FAR + first + n, FAR + first + n + 1))
                if not faces:
                    continue
                for k, v in enumerate(faces):               # the new corners come after the ones that already existed
                    if v >= FAR:
                        faces[k] = v - FAR + len(order)
                attributes = {}
                for name, (values, n) in zip(names, source):
                    part, whole_numbers = array.array(values.typecode), values.typecode != "f"
                    for i in order:
                        part.extend(values[i * n:i * n + n])
                    for (a, b, c), (u, v, w) in extra:
                        mix = [values[a * n + e] * u + values[b * n + e] * v + values[c * n + e] * w for e in range(n)]
                        part.extend([int(e + .5) for e in mix] if whole_numbers else mix)
                    limits = ([min(part[c::3]) for c in range(3)], [max(part[c::3]) for c in range(3)]) if name == "POSITION" else None
                    a = accessors[p["attributes"][name]]
                    attributes[name] = put(part, a["componentType"], a["type"], len(order) + len(extra), limits)
                q = {"attributes": attributes, "indices": put(faces, 5125, "SCALAR", len(faces), index=True)}
                if "material" in p:
                    q["material"] = used.setdefault(p["material"], len(used))
                parts.append(q)
            if parts:
                new["meshes"].append({"name": node.get("name", ""), "primitives": parts})
                new["scenes"][0]["nodes"].append(len(new["nodes"]))
                new["nodes"].append(dict({"name": node.get("name", ""), "mesh": len(new["meshes"]) - 1}, **({"matrix": m} if m else {})))
    if not new["meshes"]:
        raise PortingError("empty", "There is nothing visible in this area.")
    textures, images, files = {}, {}, []

    def follow(o):                                          # every {"index": n} inside a material points to a picture
        if isinstance(o, list):
            return [follow(v) for v in o]
        if not isinstance(o, dict):
            return o
        o = {k: follow(v) for k, v in o.items() if k != "extras"}
        if isinstance(o.get("index"), int):
            t = o["index"]
            if t not in textures:
                source = dict(data["textures"][t])
                i = source.get("source")
                if i is not None:
                    if i not in images:
                        images[i] = len(new["images"])
                        new["images"].append(data["images"][i])
                        if data["images"][i].get("uri"):
                            files.append(urllib.parse.unquote(data["images"][i]["uri"]))
                    source["source"] = images[i]
                textures[t] = len(new["textures"])
                new["textures"].append(source)
            o["index"] = textures[t]
        return o
    new["materials"] = [follow(data["materials"][i]) for i in used]
    new["buffers"] = [{"byteLength": len(body)}]
    for k in ("materials", "textures", "images", "samplers"):
        if not new[k]:
            del new[k]
    head = json.dumps(new, separators=(",", ":")).encode("utf-8")
    head += b" " * (-len(head) % 4)
    body.extend(b"\0" * (-len(body) % 4))
    with open(target, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, 28 + len(head) + len(body)) + struct.pack("<I4s", len(head), b"JSON") + head + struct.pack("<I4s", len(body), b"BIN\0"))
        f.write(body)
    return files


def _clip(polygon, lo, hi):
    """The part of a polygon inside a box. Each corner is (place, how much it takes of each corner of the triangle)."""
    for axis in range(3):
        for limit, side in ((lo[axis], 1), (hi[axis], -1)):
            out = []
            for n, (p, w) in enumerate(polygon):
                q, v = polygon[n - 1]
                dp, dq = (p[axis] - limit) * side, (q[axis] - limit) * side
                if (dp >= 0) != (dq >= 0):
                    t = dq / (dq - dp)
                    out.append((tuple(q[i] + (p[i] - q[i]) * t for i in range(3)), tuple(v[i] + (w[i] - v[i]) * t for i in range(3))))
                if dp >= 0:
                    out.append((p, w))
            polygon = out
            if len(polygon) < 3:
                return []
    return polygon


def export(package, model, folder):
    """One area of a map, with its pictures, in `folder`. Returns the files, the model last."""
    _map, name, place = model["id"].split("|")
    vpk = packages(package).get(name)
    if not vpk:
        raise PortingError("model_unknown", "This map is not in the game.")
    whole = _whole(os.path.dirname(package), name, vpk)
    base, final = os.path.dirname(whole), os.path.join(folder, "%s_%s.glb" % (name, re.sub(r"\W", "", place)))
    out = []
    for image in dict.fromkeys(cut(whole, model["boxes"], final)):
        source, target = os.path.normpath(os.path.join(base, image)), os.path.normpath(os.path.join(folder, image))
        if os.path.commonpath([target, folder]) != os.path.normpath(folder) or os.path.commonpath([source, engine.home("map")]) != os.path.normpath(engine.home("map")):
            raise PortingError("export", "The exported map points to a file outside its folder.")
        if os.path.isfile(source):
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copyfile(source, target)
            out.append(target)
    return out + [final]
