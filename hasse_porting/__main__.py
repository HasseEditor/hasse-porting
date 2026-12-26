"""hasse-porting            opens the window
hasse-porting --mcp      runs as an MCP server over stdio
hasse-porting status | install | search GAME [WORDS] | export GAME MODEL_ID FOLDER
"""
import argparse
import json
import sys


def main(argv=None):
    from hasse_porting import __version__, server
    from hasse_porting.engine import PortingError
    p = argparse.ArgumentParser(prog="hasse-porting", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--mcp", action="store_true", help="run as an MCP server over stdio")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command")
    sub.add_parser("status")
    sub.add_parser("install")
    s = sub.add_parser("search")
    s.add_argument("game")
    s.add_argument("query", nargs="*")
    s.add_argument("--shelf", default="")
    e = sub.add_parser("export")
    e.add_argument("game")
    e.add_argument("id")
    e.add_argument("folder")
    e.add_argument("--animations", action="store_true")
    a = p.parse_args(argv)
    if a.mcp:
        server.serve()
        return 0
    if not a.command:
        from hasse_porting import window
        return window.main()
    calls = {
        "status": lambda: ("status", {}),
        "install": lambda: ("install_engine", {}),
        "search": lambda: ("search_models", {"game": a.game, "query": " ".join(a.query), "shelf": a.shelf}),
        "export": lambda: ("export_model", {"game": a.game, "id": a.id, "folder": a.folder, "animations": a.animations}),
    }
    try:
        print(json.dumps(server.call(*calls[a.command]()), ensure_ascii=False, indent=2))
        return 0
    except PortingError as ex:
        print("%s (%s)" % (ex, ex.code), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
