"""Build the optional Windows GUI from the checkout with PyInstaller."""

import importlib.metadata
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]


def notices():
    texts = [(BASE / "LICENSE").read_text(encoding="utf-8")]
    python_license = Path(sys.base_prefix) / "LICENSE.txt"
    if python_license.exists():
        texts.append(python_license.read_text(encoding="utf-8", errors="replace"))
    for name in (
        "pywebview",
        "pythonnet",
        "bottle",
        "cffi",
        "clr-loader",
        "pycparser",
        "proxy-tools",
        "typing_extensions",
        "packaging",
        "pyinstaller",
    ):
        package = importlib.metadata.distribution(name)
        texts.append(
            f"{name} {package.version} · {package.metadata.get('Author', '')}\n"
            f"{package.metadata.get('License', '')}"
        )
        for asset in package.files or ():
            if asset.name.upper().startswith("LICENSE"):
                texts.append(
                    package.locate_file(asset).read_text(encoding="utf-8", errors="replace")
                )
    texts.append(
        "Microsoft Edge WebView2 · https://aka.ms/webview2license\n"
        "PyInstaller · https://pyinstaller.org/en/stable/license.html"
    )
    return "\n\n".join(texts)


if __name__ == "__main__":
    if sys.platform != "win32":
        raise SystemExit("Build this target on Windows.")
    build = BASE / "build" / "windows"
    build.mkdir(exist_ok=True, parents=True)
    notice = build / "THIRD-PARTY.txt"
    notice.write_text(notices(), encoding="utf-8")
    args = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onefile",
        "--windowed",
        "--icon",
        str(BASE / "tools/bridge.ico"),
        "--add-data",
        f"{notice};.",
        "--add-data",
        f"{BASE / 'tools/bridge.ico'};tools",
        "--noupx",
        "--name",
        "ProbeBridge",
        "--noconfirm",
        "--specpath",
        str(build),
        "--workpath",
        str(build / "work"),
        "--distpath",
        str(BASE / "dist"),
        "--collect-all",
        "webview",
        "--collect-all",
        "clr_loader",
        "--collect-all",
        "pythonnet",
    ]
    for name, dst in [
        ("desktop.html", "."),
        ("probebridge/report.js", "probebridge"),
        ("probebridge/report.html", "probebridge"),
        ("examples", "examples"),
        ("LICENSE", "."),
    ]:
        args += ["--add-data", f"{BASE / name};{dst}"]
    subprocess.run([*args, "desktop.py"], cwd=BASE, check=True)
