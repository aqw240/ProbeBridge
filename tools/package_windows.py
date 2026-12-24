"""Build the optional Windows GUI from the checkout with PyInstaller."""
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    if sys.platform != "win32":
        raise SystemExit("Build this target on Windows.")
    build = BASE / "build" / "windows"
    build.mkdir(exist_ok=True, parents=True)
    args = [sys.executable, "-m", "PyInstaller", "--onefile", "--windowed",
            "--noupx", "--name", "ProbeBridge", "--noconfirm",
            "--specpath", str(build), "--workpath", str(build / "work"),
            "--distpath", str(BASE / "dist"), "--collect-all", "webview",
            "--collect-all", "clr_loader", "--collect-all", "pythonnet"]
    for name, dst in [("desktop.html", "."), ("probebridge/report.js", "probebridge"),
                      ("probebridge/report.html", "probebridge"), ("examples", "examples"),
                      ("LICENSE", ".")]:
        args += ["--add-data", f"{BASE / name};{dst}"]
    subprocess.run([*args, "desktop.py"], cwd=BASE, check=True)
