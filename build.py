"""Build the Windows programs: python build.py  ->  dist/hasse-porting.exe (needs PyInstaller).

python build.py unreal  ->  dist/hp-unreal-windows-x64.zip, and writes its size and sha256 in hasse_porting/engine.py. Do it first. It needs the .NET 10
SDK (in .dotnet, or `dotnet` on the PATH) and the source of CUE4Parse in .dotnet/src, at the commit written in unreal/CUE4PARSE."""
import hashlib
import os
import re
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))


def unreal():
    sdk, out = os.path.join(ROOT, ".dotnet", "dotnet.exe"), os.path.join(ROOT, "build", "unreal")
    env = dict(os.environ, CUE4PARSE_SKIP_NATIVE="1", DOTNET_CLI_TELEMETRY_OPTOUT="1", NUGET_PACKAGES=os.path.join(ROOT, ".dotnet", "nuget"))
    subprocess.run([sdk if os.path.isfile(sdk) else "dotnet", "publish", os.path.join(ROOT, "unreal", "hp-unreal.csproj"), "-c", "Release", "-r", "win-x64", "--self-contained", "true",
                    "-p:PublishSingleFile=true", "-p:IncludeNativeLibrariesForSelfExtract=true", "-p:EnableCompressionInSingleFile=true", "-o", out, "-v", "q", "-clp:ErrorsOnly"], check=True, env=env)
    target = os.path.join(ROOT, "dist", "hp-unreal-windows-x64.zip")
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for name, path in (("hp-unreal.exe", os.path.join(out, "hp-unreal.exe")), ("CUE4Parse-Natives.dll", os.path.join(out, "CUE4Parse-Natives.dll")),
                           ("LICENSE", os.path.join(ROOT, "LICENSE")), ("LICENSE-CUE4Parse.txt", os.path.join(ROOT, ".dotnet", "src", "LICENSE")),
                           ("NOTICE-CUE4Parse.txt", os.path.join(ROOT, ".dotnet", "src", "NOTICE"))):
            z.write(path, name)
    with open(target, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    engine = os.path.join(ROOT, "hasse_porting", "engine.py")
    with open(engine, encoding="utf-8") as f:
        text = f.read()
    text, n = re.subn(r'(hp-unreal-windows-x64\.zip", )\d+, "[0-9a-f]*"', lambda m: '%s%d, "%s"' % (m[1], os.path.getsize(target), digest), text)
    assert n == 1
    with open(engine, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(os.path.getsize(target), digest)


if "unreal" in sys.argv:
    unreal()
    sys.exit()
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
