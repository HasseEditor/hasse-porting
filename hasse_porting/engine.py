"""The extractor: Source2Viewer-CLI (MIT), downloaded from its official release page and checked before use.

It is never bundled here. https://github.com/ValveResourceFormat/ValveResourceFormat
"""
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request
import zipfile

VERSION = "21.2"
URL = "https://github.com/ValveResourceFormat/ValveResourceFormat/releases/download/%s/%s"
FILES = {
    ("win32", "x64"): ("cli-windows-x64.zip", 67735296, "baf2c34a5d6a7b8424a9f67444823871bdf585f3a3be8d1bd1c2e92974da41ba"),
    ("win32", "arm64"): ("cli-windows-arm64.zip", 64361330, "488b5e9e66728de4481df84523b2d7c971b22fbbbbf516cb0f445a6da73735fd"),
    ("linux", "x64"): ("cli-linux-x64.zip", 68005167, "e097d2d69854fa28d2ae7bd3698de23fc922f64a89037abedb3ed8b34527f8ba"),
    ("linux", "arm64"): ("cli-linux-arm64.zip", 63547097, "d87e721c74e72f8f16bd0fa43e8020412602f24ff063ea5cadcc5f8f66af0df7"),
    ("darwin", "arm64"): ("cli-macos-arm64.zip", 67159045, "8051b5100f2e2e9463c5c8b8ce420461d0b5a5977aa5a4d09dc185d810017470"),
}
# hp-unreal: address, size and sha256 of the package. Filled by build.py.
UNREAL = ("https://github.com/HasseEditor/hasse-porting/releases/download/v0.2.2/hp-unreal-windows-x64.zip", 45587349, "538fbfd1cce97e834a6b3227a1132804591dedde8f16dd1d87bd2c86cce277ee")
_lock = threading.Lock()


class PortingError(Exception):
    """An error that can be shown to the user. `code` is stable, so other programs can translate it."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def home(*sub):
    """Where this program keeps its own files."""
    base = os.environ.get("HASSE_PORTING_HOME")
    if not base:
        base = {
            "win32": os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Hasse Porting"),
            "darwin": os.path.expanduser("~/Library/Application Support/Hasse Porting"),
        }.get(sys.platform, os.path.expanduser("~/.local/share/hasse-porting"))
    path = os.path.join(base, *sub)
    os.makedirs(path, exist_ok=True)
    return path


def _this_computer():
    arch = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"
    return FILES.get((sys.platform, arch))


def path():
    """The extractor's executable, or None when it is not installed yet."""
    name = "Source2Viewer-CLI" + (".exe" if sys.platform == "win32" else "")
    exe = os.path.join(home("engine"), VERSION, name)
    return exe if os.path.isfile(exe) else None


def fetch(url, size, digest, target, progress=None):
    """Download one file and keep it only if it is exactly the expected one."""
    check, done = hashlib.sha256(), 0
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "hasse-porting"})
        with urllib.request.urlopen(request, timeout=60) as source, open(target, "wb") as f:
            while True:
                block = source.read(1 << 18)
                if not block:
                    break
                f.write(block)
                check.update(block)
                done += len(block)
                if done > size:
                    break
                if progress:
                    progress(done, size)
    except OSError as ex:
        raise PortingError("download", "Could not download the extractor: %s" % ex) from ex
    if done != size or check.hexdigest() != digest:
        raise PortingError("checksum", "The downloaded extractor is not the expected file, so it was discarded.")


def _place(url, size, digest, final, progress=None):
    """Download a .zip, check it and unpack it as the folder `final`."""
    work = tempfile.mkdtemp(prefix="engine_", dir=home("temp"))
    try:
        package = os.path.join(work, "package.zip")
        fetch(url, size, digest, package, progress)
        unpacked = os.path.join(work, "files")
        with zipfile.ZipFile(package) as z:
            z.extractall(unpacked)
        shutil.rmtree(final, ignore_errors=True)
        os.replace(unpacked, final)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def install(progress=None):
    """Download, check and unpack the extractor. Does nothing if it is already there."""
    with _lock:
        if path():
            return path()
        item = _this_computer()
        if item is None:
            raise PortingError("unsupported", "There is no extractor for this system yet.")
        name, size, digest = item
        final = os.path.join(home("engine"), VERSION)
        _place(URL % (VERSION, name), size, digest, final, progress)
        if sys.platform != "win32" and os.path.isfile(os.path.join(final, "Source2Viewer-CLI")):
            os.chmod(os.path.join(final, "Source2Viewer-CLI"), 0o755)
        if not path():
            raise PortingError("unpack", "The extractor was downloaded but could not be unpacked.")
        return path()


def install_unreal(progress=None):
    """The same for hp-unreal, which this project publishes beside its own releases (Windows only)."""
    from . import unreal
    with _lock:
        if unreal.program():
            return unreal.program()
        if sys.platform != "win32":
            raise PortingError("unsupported", "There is no reader of these games for this system yet.")
        _place(*UNREAL, os.path.join(home("engine"), "unreal-" + unreal.VERSION), progress)
        if not unreal.program():
            raise PortingError("unpack", "The reader was downloaded but could not be unpacked.")
        return unreal.program()


def run(args, timeout=600):
    """Run the extractor. Returns (exit code, standard output, error output)."""
    exe = path()
    if exe is None:
        raise PortingError("no_engine", "The extractor is not installed yet.")
    flags = {"creationflags": 0x08000000} if sys.platform == "win32" else {}      # no console window
    try:
        p = subprocess.run([exe, *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           cwd=home("temp"), timeout=timeout, **flags)
    except subprocess.TimeoutExpired as ex:
        raise PortingError("timeout", "The extractor took too long and was stopped.") from ex
    except OSError as ex:
        raise PortingError("engine", "The extractor did not start: %s" % ex) from ex
    return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")
