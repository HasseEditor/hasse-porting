"""Uses the real extractor and a real package, through the MCP protocol.

    python tests/real_run.py COMMAND... -- STEAM_FOLDER HOME_FOLDER OUTPUT_FOLDER

COMMAND is how to start the program, for example `python -m hasse_porting` or `dist/hasse-porting.exe`.
"""
import json
import os
import subprocess
import sys
import time

cut = sys.argv.index("--")
command, (steam, home, out) = sys.argv[1:cut], sys.argv[cut + 1:]
p = subprocess.Popen([*command, "--mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                     env=dict(os.environ, HASSE_PORTING_STEAM=steam, HASSE_PORTING_HOME=home))
count = 0


def ask(method, **params):
    global count
    count += 1
    p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": count, "method": method, "params": params}).encode() + b"\n")
    p.stdin.flush()
    reply = json.loads(p.stdout.readline())
    assert reply["id"] == count and "error" not in reply, reply
    return reply["result"]


def tool(tool_name, **arguments):
    start = time.time()
    r = ask("tools/call", name=tool_name, arguments=arguments)
    print("%-15s %5.1f s %s %s" % (tool_name, time.time() - start, "ERROR" if r["isError"] else "ok", json.dumps(r["structuredContent"])[:300]))
    return r["structuredContent"]


ask("initialize", protocolVersion="2025-06-18")
tool("status")
tool("install_engine")
for game in [g["key"] for g in tool("status")["games"] if g["status"] == "ready"]:
    tool("list_shelves", game=game)
    page = tool("search_models", game=game, limit=3)
    for model in page["models"]:
        tool("export_model", game=game, id=model["id"], folder=os.path.abspath(out))
p.stdin.close()
print("closed with", p.wait(20))
