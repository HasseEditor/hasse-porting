"""Find the Source 2 games that are installed through Steam on this computer, or in the folder the person chose."""
import os
import re
import sys

# key: (name, Steam app id, folder inside steamapps/common, package with the models)
GAMES = {
    "cs2": ("Counter-Strike 2", 730, "Counter-Strike Global Offensive", "game/csgo/pak01_dir.vpk"),
    "dota2": ("Dota 2", 570, "dota 2 beta", "game/dota/pak01_dir.vpk"),
    "deadlock": ("Deadlock", 1422450, "Deadlock", "game/citadel/pak01_dir.vpk"),
    "alyx": ("Half-Life: Alyx", 546560, "Half-Life Alyx", "game/hlvr/pak01_dir.vpk"),
}


def _from_registry():
    if sys.platform != "win32":
        return []
    import winreg
    found = []
    for root, key, value in (
        (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
    ):
        try:
            with winreg.OpenKey(root, key) as k:
                found.append(winreg.QueryValueEx(k, value)[0])
        except OSError:
            pass
    return found


def steam_folders():
    """Folders where Steam itself may be installed."""
    forced = os.environ.get("HASSE_PORTING_STEAM")
    if forced:
        return [forced]
    home = os.path.expanduser("~")
    extra = {
        "win32": [r"C:\Program Files (x86)\Steam", r"C:\Program Files\Steam"],
        "darwin": [os.path.join(home, "Library/Application Support/Steam")],
    }.get(sys.platform, [os.path.join(home, ".steam/steam"), os.path.join(home, ".local/share/Steam")])
    return _from_registry() + extra


def read_libraries(text):
    """The "path" values of a libraryfolders.vdf file."""
    return [p.replace("\\\\", "\\") for p in re.findall(r'"path"\s+"((?:[^"\\]|\\.)*)"', text)]


def libraries():
    """Every Steam library folder that exists, without repeats."""
    out, seen = [], set()

    def add(path):
        path = os.path.normpath(path)
        key = os.path.normcase(os.path.realpath(path))
        if key not in seen and os.path.isdir(os.path.join(path, "steamapps")):
            seen.add(key)
            out.append(path)

    for base in steam_folders():
        add(base)
        for sub in ("steamapps", "config"):
            try:
                with open(os.path.join(base, sub, "libraryfolders.vdf"), encoding="utf-8", errors="replace") as f:
                    for path in read_libraries(f.read()):
                        add(path)
            except OSError:
                pass
    return out


def package_in(key, folder):
    """The package with the models, inside (or around) the folder the person chose. None: it is not this game."""
    _name, _app, game, package = GAMES[key]
    tail, up = package.split("/"), os.path.abspath(folder)
    below = [os.path.join(up, *x) for x in ((), (game,), ("common", game), ("steamapps", "common", game))]
    for d in below + [os.path.dirname(up), os.path.dirname(os.path.dirname(up)), os.path.dirname(os.path.dirname(os.path.dirname(up)))]:
        p = os.path.join(d, *tail)
        if os.path.isfile(p):
            return p
    return None


def find_games():
    """[{key, name, status, package}]; status is "ready", "incomplete" (folder without models) or "missing"."""
    from . import unreal
    libs, out, chosen = libraries(), [], unreal.linked()
    for key, (name, _app, folder, package) in GAMES.items():
        status, path = "missing", None
        for lib in libs:
            game = os.path.join(lib, "steamapps", "common", folder)
            candidate = os.path.join(game, *package.split("/"))
            if os.path.isfile(candidate):
                status, path = "ready", candidate
                break
            if os.path.isdir(game):
                status = "incomplete"
        if chosen.get(key) and os.path.isfile(chosen[key]):
            status, path = "ready", chosen[key]
        out.append({"key": key, "name": name, "status": status, "package": path})
    return out
