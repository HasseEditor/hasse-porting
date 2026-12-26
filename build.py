"""Build the Windows program: python build.py  ->  dist/hasse-porting.exe (needs PyInstaller)."""
import hashlib
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
exe = os.path.join(ROOT, "dist", "hasse-porting.exe")
# console program, because MCP talks through standard input and output; a double click hides the console and opens the window
subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--console", "--hide-console", "hide-early",
                "--name", "hasse-porting", "--add-data", os.path.join(ROOT, "LICENSE") + os.pathsep + ".",
                "--exclude-module", "numpy", "--exclude-module", "PIL", "--exclude-module", "PySide6",
                "--distpath", os.path.join(ROOT, "dist"), "--workpath", os.path.join(ROOT, "build"), "--specpath", os.path.join(ROOT, "build"),
                "--paths", ROOT, os.path.join(ROOT, "hasse_porting", "__main__.py")], check=True, cwd=ROOT)
with open(exe, "rb") as f:
    digest = hashlib.sha256(f.read()).hexdigest()
with open(exe + ".sha256", "w", encoding="ascii", newline="\n") as f:
    f.write("%s  hasse-porting.exe\n" % digest)
print(os.path.getsize(exe), digest)
