"""MCP server over stdio (JSON-RPC 2.0, one message per line). Nothing but the protocol goes to standard output."""
import json
import sys

from . import __version__, engine, library, steam, unreal
from .engine import PortingError

PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")
RULES = ("Finds the Source 2 and Unreal games installed on this computer and exports their models, locally. Nothing is uploaded. "
         "The models belong to the game's owner: use them only in fan work, without commercial purpose.")
_GAME = {"type": "string", "enum": list(steam.GAMES) + list(unreal.GAMES), "description": "Game key, from the `status` tool."}


def _tool(name, title, text, props=None, required=(), read=True, web=False):
    return {"name": name, "title": title, "description": text,
            "inputSchema": {"type": "object", "properties": props or {}, "required": list(required), "additionalProperties": False},
            "annotations": {"readOnlyHint": read, "destructiveHint": False, "idempotentHint": True, "openWorldHint": web}}


TOOLS = [
    _tool("status", "Games on this computer", "Which supported games are installed, and whether the extractor is ready."),
    _tool("install_engine", "Install the extractor",
          "Downloads and checks the reader of a kind of game. `source2` (the default): Source2Viewer-CLI %s, MIT, about 65 MB, from its official "
          "GitHub release. `unreal`: hp-unreal, of this project. Needed once." % engine.VERSION,
          {"kind": {"type": "string", "enum": ["source2", "unreal"]}}, read=False, web=True),
    _tool("link_folder", "Choose the game's folder", "Uses a game installed in the folder the person chose. An empty folder goes back to searching for it.",
          {"game": _GAME, "folder": {"type": "string", "description": "Full path of the game's folder, or empty."}}, ["game", "folder"], read=False),
    _tool("list_shelves", "Model groups", "The groups of models in a game, with how many each one has.", {"game": _GAME}, ["game"]),
    _tool("search_models", "Search models", "Searches a game's models by name. Returns one page. A skin with more than one color is one row, with all of them in `variants`.",
          {"game": _GAME, "query": {"type": "string"}, "shelf": {"type": "string", "description": "A group from `list_shelves`."},
           "offset": {"type": "integer", "minimum": 0}, "limit": {"type": "integer", "minimum": 1, "maximum": 200}}, ["game"]),
    _tool("save_icon", "Picture of a model", "Saves the picture the game itself shows for an item: .png in Counter-Strike 2, .webp in Valorant and Fortnite. The other games have none.",
          {"game": _GAME, "id": {"type": "string"}, "file": {"type": "string", "description": "Full path ending in .png or .webp."}}, ["game", "id", "file"], read=False),
    _tool("export_motions", "Movements of a character", "Exports the movements of a Valorant agent as .psa files. For a Fortnite character or a Counter-Strike 2 agent it writes list.json, with the id of each movement; call it again with one of those ids to get its .psa (Fortnite) or .glb (Counter-Strike 2).",
          {"game": _GAME, "id": {"type": "string"}, "folder": {"type": "string", "description": "Full path of the destination folder."}}, ["game", "id", "folder"], read=False),
    _tool("export_model", "Export a model", "Exports one model with its textures to a folder on this computer: .glb, or .uemodel for characters with bones. "
          "Of a Counter-Strike 2 map, one area at a time (each map is a shelf with its areas). "
          "Only for fan work, without commercial purpose.",
          {"game": _GAME, "id": {"type": "string", "description": "The model id, from `search_models`."},
           "folder": {"type": "string", "description": "Full path of the destination folder."},
           "animations": {"type": "boolean", "description": "Also export the model's animations (larger file)."}},
          ["game", "id", "folder"], read=False),
]


def call(name, a):
    if name == "status":
        return {"version": __version__, "engine_ready": bool(engine.path()), "engine_version": engine.VERSION,
                "engines": {"source2": bool(engine.path()), "unreal": bool(unreal.program())},
                "games": [{"key": g["key"], "name": g["name"], "status": g["status"], "kind": "unreal" if g["key"] in unreal.GAMES else "source2", "folder": g["package"] or "",
                           "chosen": bool(unreal.linked(g["key"]))} for g in library.games()]}
    if name == "install_engine":
        (engine.install_unreal if a.get("kind") == "unreal" else engine.install)()
        return {"engine_ready": True}
    if name == "link_folder":
        g = library.link(a["game"], a["folder"])
        return {"status": g["status"], "folder": g["package"] or ""}
    if name == "save_icon":
        return {"done": library.icon(a["game"], a["id"], a["file"])}
    if name == "export_motions":
        return library.motions(a["game"], a["id"], a["folder"])
    if name == "list_shelves":
        return {"shelves": library.shelves(a["game"]), "away": library.away(a["game"])}
    if name == "search_models":
        total, page = library.search(a["game"], a.get("query", ""), a.get("shelf", ""), a.get("offset", 0), a.get("limit", 60))
        return {"total": total, "models": page}
    if name == "export_model":
        return library.export(a["game"], a["id"], a["folder"], bool(a.get("animations")))
    return None


def _check(name, a):
    tool = next((t for t in TOOLS if t["name"] == name), None)
    if tool is None:
        return "Unknown tool: %s" % name
    schema = tool["inputSchema"]
    kinds = {"string": str, "integer": int, "boolean": bool}
    if not isinstance(a, dict):
        return "Arguments must be an object."
    for k in schema["required"]:
        if k not in a:
            return "Missing argument: %s" % k
    for k, v in a.items():
        p = schema["properties"].get(k)
        if p is None:
            return "Unknown argument: %s" % k
        if not isinstance(v, kinds[p["type"]]) or p["type"] == "integer" and isinstance(v, bool):
            return "Argument %s must be of type %s." % (k, p["type"])
        if "enum" in p and v not in p["enum"]:
            return "Argument %s must be one of: %s." % (k, ", ".join(p["enum"]))
    return None


def answer(message):
    """The reply to one message, or None for a notification."""
    if not isinstance(message, dict) or "method" not in message:
        if isinstance(message, dict) and ("result" in message or "error" in message):
            return None
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid request"}}
    if "id" not in message:
        return None
    method, params = message["method"], message.get("params") or {}
    ok = lambda result: {"jsonrpc": "2.0", "id": message["id"], "result": result}
    bad = lambda code, text: {"jsonrpc": "2.0", "id": message["id"], "error": {"code": code, "message": text}}
    if not isinstance(params, dict):
        return bad(-32602, "Parameters must be an object.")
    if method == "initialize":
        asked = params.get("protocolVersion")
        return ok({"protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0], "capabilities": {"tools": {}},
                   "serverInfo": {"name": "hasse-porting", "title": "Hasse Porting", "version": __version__}, "instructions": RULES})
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": TOOLS})
    if method == "tools/call":
        name, args = params.get("name"), params.get("arguments") or {}
        wrong = _check(name, args)
        if wrong:
            return bad(-32602, wrong)
        try:
            data, failed = call(name, args), False
        except PortingError as ex:
            data, failed = {"code": ex.code, "message": str(ex)}, True
        except Exception as ex:                             # one bad model must not take the server down
            print("hasse-porting: %s: %r" % (name, ex), file=sys.stderr)
            data, failed = {"code": "internal", "message": "%s: %s" % (type(ex).__name__, ex)}, True
        return ok({"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}], "structuredContent": data, "isError": failed})
    return bad(-32601, "Unknown method: %s" % method)


def serve(source=None, target=None):
    source, target = source or sys.stdin.buffer, target or sys.stdout.buffer
    for line in iter(source.readline, b""):
        if not line.strip():
            continue
        try:
            reply = answer(json.loads(line.decode("utf-8")))
        except ValueError:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Invalid JSON"}}
        if reply is not None:
            target.write(json.dumps(reply, ensure_ascii=False).encode("utf-8") + b"\n")
            target.flush()
