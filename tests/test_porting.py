"""python -m unittest discover tests

No game and no extractor are needed: a fake Steam folder and a fake extractor stand in for them.
"""
import array
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from hasse_porting import cs2, engine, library, maps, server, steam, unreal  # noqa: E402

AK, SAS = "weapons/models/ak47/weapon_rif_ak47.vmdl_c", "agents/models/ctm_sas/ctm_sas.vmdl_c"
LISTING = "\r\n".join("%s CRC:00d9a1dcca size:%d" % x for x in (
    (AK, 900), (SAS, 800), ("weapons/models/knife/knife_karambit/weapon_knife_karambit.vmdl_c", 700),
    ("agents/models/shared/arms/glove_hardknuckle/glove_hardknuckle.vmdl_c", 600), ("models/chicken/chicken.vmdl_c", 500),
    ("models/crates/csgo_drop_crate_armsdeal1.vmdl_c", 400), ("models/props/wooden_crate_01.vmdl_c", 300),
    ("models/dev/error.vmdl_c", 1), ("models/props/crate_gib01.vmdl_c", 1))) + "\r\n"


def glb(images=(), meshes=1):
    data = json.dumps({"asset": {"version": "2.0"}, "images": [{"uri": i} for i in images], "meshes": [{}] * meshes}).encode()
    data += b" " * (-len(data) % 4)
    return struct.pack("<4sIII4s", b"glTF", 2, 20 + len(data), len(data), b"JSON") + data


def floor(path, half=10.0):
    """A square floor of 2 triangles, `half` metres to each side of the middle, with one picture on it."""
    pos = array.array("f", [-half, 0, -half, half, 0, -half, half, 0, half, -half, 0, half])
    uv, index = array.array("f", [0, 0, 1, 0, 1, 1, 0, 1]), array.array("H", [0, 1, 2, 0, 2, 3])
    body = pos.tobytes() + uv.tobytes() + index.tobytes()
    data = {"asset": {"version": "2.0"}, "buffers": [{"byteLength": len(body)}], "scenes": [{"nodes": [0, 1]}], "nodes": [{"name": "floor", "mesh": 0}, {"name": "tool", "mesh": 1}],
            "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 48}, {"buffer": 0, "byteOffset": 48, "byteLength": 32}, {"buffer": 0, "byteOffset": 80, "byteLength": 12}],
            "accessors": [{"bufferView": 0, "componentType": 5126, "count": 4, "type": "VEC3", "min": [-half, 0, -half], "max": [half, 0, half]},
                          {"bufferView": 1, "componentType": 5126, "count": 4, "type": "VEC2"}, {"bufferView": 2, "componentType": 5123, "count": 6, "type": "SCALAR"}],
            "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "TEXCOORD_0": 1}, "indices": 2, "material": m}]} for m in (1, 0)],
            "materials": [{"name": "clip", "extras": {"vmat": {"Name": "materials/tools/toolsclip.vmat"}}}, {"name": "sand", "pbrMetallicRoughness": {"baseColorTexture": {"index": 1}}}],
            "textures": [{"source": 0}, {"source": 1}], "images": [{"uri": "other.png"}, {"uri": "sand%20a.png"}]}
    head = json.dumps(data).encode()
    head += b" " * (-len(head) % 4)
    with open(path, "wb") as f:
        f.write(struct.pack("<4sIII4s", b"glTF", 2, 28 + len(head) + len(body), len(head), b"JSON") + head + struct.pack("<I4s", len(body), b"BIN\0") + body)


class Maps(unittest.TestCase):
    def test_places_of_the_entity_list(self):
        text = '====1====\nplace_name   "Middle"\nclassname   "env_cs_place"\norigin   [ 1.0, 2.0, 3.0 ]\nmodel   resource_name:"maps/a/b.vmdl"\n\n====2====\nclassname   "light"\nplace_name   "No"\n'
        self.assertEqual(maps.read_places(text), [("Middle", [1.0, 2.0, 3.0], "maps/a/b.vmdl")])

    def test_the_cut_is_straight(self):
        with tempfile.TemporaryDirectory() as d:
            whole, piece = os.path.join(d, "whole.glb"), os.path.join(d, "piece.glb")
            floor(whole)
            self.assertEqual(maps.cut(whole, [([-2.0, -1.0, -3.0], [2.0, 1.0, 3.0])], piece), ["sand a.png"])      # only the picture that is seen
            data, start = maps._glb(piece)
            self.assertEqual(len(data["meshes"]), 1)        # the tool surface, which the game never draws, is gone
            p = data["meshes"][0]["primitives"][0]
            a = data["accessors"][p["attributes"]["POSITION"]]
            self.assertEqual((a["min"], a["max"]), ([-3.0, 0.0, -4.0], [3.0, 0.0, 4.0]))      # the area and one more metre to each side
            with open(piece, "rb") as f:
                body = f.read()[start:]
            read = lambda i, kind, n: struct.unpack_from("<%d%s" % (data["accessors"][i]["count"] * n, kind), body, data["bufferViews"][data["accessors"][i]["bufferView"]]["byteOffset"])
            pos, uv, index = read(p["attributes"]["POSITION"], "f", 3), read(p["attributes"]["TEXCOORD_0"], "f", 2), read(p["indices"], "I", 1)
            size = 0
            for k in range(0, len(index), 3):
                (ax, az), (bx, bz), (cx, cz) = ((pos[i * 3], pos[i * 3 + 2]) for i in index[k:k + 3])
                size += abs((bx - ax) * (cz - az) - (cx - ax) * (bz - az)) / 2
            self.assertAlmostEqual(size, 48.0, 3)           # 6 by 8 metres, without holes
            for i in range(len(pos) // 3):                  # and the picture did not slide
                self.assertAlmostEqual(uv[i * 2], (pos[i * 3] + 10) / 20, 5)
                self.assertAlmostEqual(uv[i * 2 + 1], (pos[i * 3 + 2] + 10) / 20, 5)
            with self.assertRaises(engine.PortingError):
                maps.cut(whole, [([50.0, 0.0, 50.0], [60.0, 1.0, 60.0])], piece)


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="hp_test_")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.steam = os.path.join(self.dir, "Steam")
        self.lib = os.path.join(self.dir, "Other disk")
        self.pack = os.path.join(self.lib, "steamapps/common/Counter-Strike Global Offensive/game/csgo/pak01_dir.vpk")
        os.makedirs(os.path.dirname(self.pack))
        os.makedirs(os.path.join(self.steam, "steamapps/common/dota 2 beta"))
        with open(self.pack, "wb") as f:
            f.write(b"x")
        with open(os.path.join(self.steam, "steamapps/libraryfolders.vdf"), "w", encoding="utf-8") as f:
            f.write('"libraryfolders"{"1"{"path"\t\t"%s"}}' % self.lib.replace("\\", "\\\\"))
        env = mock.patch.dict(os.environ, HASSE_PORTING_STEAM=self.steam, HASSE_PORTING_HOME=os.path.join(self.dir, "home"))
        env.start()
        self.addCleanup(env.stop)
        library._memory.clear()
        self.out, self.calls, self.images, self.meshes = os.path.join(self.dir, "Saída"), [], ["ak47_color.png"], 1
        run = mock.patch.object(engine, "run", self.fake)
        run.start()
        self.addCleanup(run.stop)

    def fake(self, args, timeout=0):
        self.calls.append(args)
        if "--vpk_list" in args:
            return 0, LISTING, ""
        folder, model = args[args.index("-o") + 1], args[args.index("-f") + 1]
        base = os.path.join(folder, *model.split("/"))[:-len(".vmdl_c")]
        os.makedirs(os.path.dirname(base))
        for name, data in ((base + ".glb", glb(self.images, self.meshes)), (base + "_physics.glb", glb()),
                           (os.path.join(os.path.dirname(base), "ak47_color.png"), b"png"), (os.path.join(os.path.dirname(base), "physics_metal.png"), b"png")):
            with open(name, "wb") as f:
                f.write(data)
        return 0, "", 'Failed to load "materials/a.vmat_c"\r\nFailed to load "surfaceproperties/surfaceproperties.vsurf_c"\r\n'


class Games(Base):
    def test_other_disk_and_leftover_folder(self):
        found = {g["key"]: g["status"] for g in steam.find_games()}
        self.assertEqual(found, {"cs2": "ready", "dota2": "incomplete", "deadlock": "missing", "alyx": "missing"})

    def test_shelves_and_names(self):
        self.assertEqual({m["name"]: m["shelf"] for m in library.models("cs2")},
                         {"Ak47": "Weapons", "Sas": "Agents", "Karambit": "Knives", "Glove Hardknuckle": "Gloves", "Chicken": "Props",
                          "Csgo Drop Crate Armsdeal1": "Cases", "Wooden Crate 01": "Props"})

    def test_list_is_kept_until_the_game_changes(self):
        library.models("cs2")
        library._memory.clear()
        library.models("cs2")
        self.assertEqual(sum("--vpk_list" in c for c in self.calls), 1)
        with open(self.pack, "wb") as f:
            f.write(b"xy")
        library.models("cs2")
        self.assertEqual(sum("--vpk_list" in c for c in self.calls), 2)

    def test_search(self):
        self.assertEqual([m["id"] for m in library.search("cs2", "AK47")[1]], [AK])
        self.assertEqual(library.search("cs2", "", "Agents")[0], 1)
        total, page = library.search("cs2", offset=3, limit=2)
        self.assertEqual((total, len(page)), (7, 2))


class Export(Base):
    def test_only_the_model_and_its_textures(self):
        r = library.export("cs2", AK, self.out)
        self.assertEqual([os.path.basename(f) for f in r["files"]], ["ak47_color.png", "weapon_rif_ak47.glb"])
        self.assertEqual(sorted(os.listdir(os.path.dirname(r["file"]))), ["SOURCE.txt", "ak47_color.png", "weapon_rif_ak47.glb"])
        self.assertEqual(r["missing"], ["materials/a.vmat_c"])
        self.assertEqual(os.listdir(engine.home("temp")), [])
        self.assertEqual(library.export("cs2", AK, self.out)["file"], r["file"])      # again: same place

    def test_refuses(self):
        for args, code in (((AK + ",x", self.out), "model_unknown"), (("*", self.out), "model_unknown"), ((AK, "relative"), "folder")):
            with self.assertRaises(engine.PortingError) as e:
                library.export("cs2", *args)
            self.assertEqual(e.exception.code, code)
        with self.assertRaises(engine.PortingError) as e:
            library.export("dota2", AK, self.out)
        self.assertEqual(e.exception.code, "game_incomplete")

    def test_image_outside_the_folder(self):
        self.images = ["../../../../../../evil.png"]
        with self.assertRaises(engine.PortingError):
            library.export("cs2", AK, self.out)

    def test_model_without_mesh(self):
        self.meshes = 0
        with self.assertRaises(engine.PortingError) as e:
            library.export("cs2", AK, self.out)
        self.assertEqual(e.exception.code, "empty")


class Download(Base):
    def test_wrong_file_is_discarded(self):
        import io
        with mock.patch("urllib.request.urlopen", lambda *a, **k: io.BytesIO(b"not the extractor")):
            with self.assertRaises(engine.PortingError) as e:
                engine.install()
        self.assertEqual(e.exception.code, "checksum")
        self.assertIsNone(engine.path())


class Protocol(Base):
    def ask(self, method, params=None, **extra):
        return server.answer({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}, **extra})

    def test_calls(self):
        r = self.ask("tools/call", {"name": "search_models", "arguments": {"game": "cs2", "query": "karambit"}})["result"]
        self.assertFalse(r["isError"])
        self.assertEqual(json.loads(r["content"][0]["text"]), r["structuredContent"])
        r = self.ask("tools/call", {"name": "list_shelves", "arguments": {"game": "dota2"}})["result"]
        self.assertEqual((r["isError"], r["structuredContent"]["code"]), (True, "game_incomplete"))

    def test_bad_arguments(self):
        for a in ({}, {"game": "other"}, {"game": 3}, {"game": "cs2", "extra": 1}, {"game": "cs2", "limit": True}):
            self.assertEqual(self.ask("tools/call", {"name": "search_models", "arguments": a})["error"]["code"], -32602)
        self.assertEqual(self.ask("nothing")["error"]["code"], -32601)

    def test_real_process(self):
        lines = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
                 {"jsonrpc": "2.0", "method": "notifications/initialized"}, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                 {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "status", "arguments": {}}}]
        text = "\n".join(map(json.dumps, lines)) + "\nnot json\n"
        p = subprocess.run([sys.executable, "-m", "hasse_porting", "--mcp"], input=text.encode(), capture_output=True, cwd=ROOT, timeout=60)
        replies = [json.loads(x) for x in p.stdout.splitlines()]
        self.assertEqual([r["id"] for r in replies], [1, 2, 3, None])
        self.assertEqual(replies[0]["result"]["protocolVersion"], "2025-03-26")
        self.assertEqual(replies[2]["result"]["structuredContent"]["games"][0]["status"], "ready")
        self.assertEqual(p.stderr, b"")


class Unreal(Base):
    def setUp(self):
        super().setUp()
        self.paks = os.path.join(self.dir, "Riot Games/VALORANT/live/ShooterGame/Content/Paks")
        os.makedirs(self.paks)
        with open(os.path.join(self.paks, "global.utoc"), "wb") as f:
            f.write(b"x")
        with open(os.path.join(self.paks, "a.ucas"), "wb") as f:
            f.write(bytes((1 << 20) + 1))
        self.asked = []

        def ask(reader, **q):
            self.asked.append(q["cmd"])
            if q["cmd"] == "catalog":
                return {"items": [{"id": "agent|a/Wushu_PrimaryAsset.uasset", "name": "Jett", "shelf": "Agents", "icon": "/x"},
                                  {"id": "skin|a/AK_PrimaryAsset.uasset|0", "name": "Vandal Saqueador", "shelf": "Vandal", "icon": "", "english": "Reaver Vandal"}], "away": 3}
            if q["cmd"] == "export":
                with open(os.path.join(q["folder"], "model.glb"), "wb") as f:
                    f.write(glb())
                return {"file": os.path.join(q["folder"], "model.glb"), "parts": [], "missing": []}
            return {"done": True}
        p = mock.patch.object(unreal.Reader, "ask", ask)
        p.start()
        self.addCleanup(p.stop)
        unreal._found.clear()

    def test_folder_the_person_chose(self):
        for folder in (self.dir, os.path.join(self.dir, "Riot Games"), os.path.join(self.paks, "..")):      # around the game, the game and inside it
            self.assertEqual(library.link("valorant", folder)["status"], "ready", folder)
            library.link("valorant", "")
        with self.assertRaises(engine.PortingError) as e:
            library.link("fortnite", self.dir)
        self.assertEqual(e.exception.code, "not_this_game")
        self.assertEqual(library.link("cs2", self.lib)["status"], "ready")

    def test_items_search_and_export(self):
        library.link("valorant", self.dir)
        self.assertEqual([(s["name"], s.get("cover", {}).get("name")) for s in library.shelves("valorant")], [("Agents", "Jett"), ("Vandal", None)])
        self.assertEqual((library.away("valorant"), library.search("valorant", "reaver")[0], library.search("valorant", "saqueador")[0]), (3, 1, 1))
        r = library.export("valorant", "skin|a/AK_PrimaryAsset.uasset|0", self.out)
        self.assertTrue(os.path.isfile(r["file"]) and r["file"].startswith(self.out))
        self.assertTrue(library.icon("valorant", "agent|a/Wushu_PrimaryAsset.uasset", os.path.join(self.out, "a.webp")))
        self.assertFalse(library.icon("valorant", "skin|a/AK_PrimaryAsset.uasset|0", os.path.join(self.out, "b.webp")))
        library._memory.clear()
        library.models("valorant")
        self.assertEqual(self.asked.count("catalog"), 1)      # the list stays on disk until the game changes


class ItemList(unittest.TestCase):
    def test_nested_text(self):
        d = cs2.read_kv('"a" { // note "x"\n "b" "one\ntwo" "c" { "d" "1" } "c" { "e" "2" } }')
        self.assertEqual(d, {"a": {"b": "one\ntwo", "c": {"d": "1", "e": "2"}}})

if __name__ == "__main__":
    unittest.main()
