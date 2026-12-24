"""Optional offline desktop interface. No HTTP service, no arbitrary file API."""
from __future__ import annotations

import csv
import json
import os
import sys
import tempfile
from collections import Counter
from datetime import datetime
from functools import wraps
from pathlib import Path
from threading import Lock

from probebridge import __version__
from probebridge.__main__ import CASES, encode, generate
from probebridge.board import load_board
from probebridge.config import COLUMNS, Rules, read_fixture
from probebridge.contact import prepare
from probebridge.records import InputError

HERE = Path(__file__).resolve().parent
SAMPLES = HERE / "examples"
APP_ROOT = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else HERE / "build"


def guarded(fn):
    @wraps(fn)
    def call(self, *args, **kwargs):
        if not self._lock.acquire(blocking=False):
            return {"error": "已有操作正在进行"}
        try:
            return {"value": fn(self, *args, **kwargs)}
        except (ValueError, KeyError, TypeError, OSError, AttributeError, OverflowError) as exc:
            return {"error": str(exc)}
        finally:
            self._lock.release()
    return call


def fixture_rows(path):
    return [[p.channel, p.net, *p.at, p.side, int(p.required), int(p.locked)]
            for p in read_fixture(path)]


def defaults():
    rules = json.loads((SAMPLES / "rules.json").read_text(encoding="utf-8"))
    rules.update(anchors=[], allow_rewire=False)
    return rules


def proposed(old, new):
    """Only propose round datums and pads explicitly marked TEST in the design."""
    index = Counter(p.ref for p in old.pads)
    target = Counter(p.ref for p in new.pads)
    holes = {p.ref for p in new.pads if p.hole_mm > 0}
    anchors = [p.ref for p in old.pads if p.hole_mm > 0 and p.ref in holes
               and p.ref and index[p.ref] == target[p.ref] == 1 and not p.net]
    tests = [p for p in old.pads if p.test and p.net and not p.drilled and p.side != "multi"]
    tests.sort(key=lambda p: (p.side, -p.at[1], p.at[0], p.ref))
    return anchors, [[f"P{i:02}", p.net, round(p.at[0], 6), round(p.at[1], 6),
                      p.side, 1, 0] for i, p in enumerate(tests, 1)]


class Desktop:
    def __init__(self, output=None):
        self._folder = Path(output) if output else APP_ROOT / "针桥结果"
        self._paths = {}
        self._last = None
        self._window = None
        self._lock = Lock()

    def _setup(self):
        state = {"files": {}, "base": str(self._folder), "settings": defaults(), "rows": []}
        boards = {}
        for side, path in self._paths.items():
            b = boards[side] = load_board(path)
            state["files"][side] = dict(file=path.name, count=len(b.pads), pcb=b.file,
                tests=sum(int(p.test) for p in b.pads), actual=str(path))
        if "old" in boards and "new" in boards:
            state["settings"]["anchors"], state["rows"] = proposed(boards["old"], boards["new"])
        return state

    @guarded
    def start(self, case):
        if case not in (*CASES, "manual"):
            raise InputError("未知示例")
        self._paths = {}
        self._last = None
        if case != "manual":
            self._paths = {"old": SAMPLES / "base/base.eprj3", "new": SAMPLES / case / f"{case}.eprj3"}
        state = self._setup()
        if case != "manual":
            state["settings"] = json.loads((SAMPLES / "rules.json").read_text(encoding="utf-8"))
            state["rows"] = fixture_rows(SAMPLES / "fixture.csv")
        return state

    @guarded
    def choose(self, kind):
        import webview
        file_types = {
            "old": "EDA 工程或单板 (*.eprj3;*.epcb2)", "new": "EDA 工程或单板 (*.eprj3;*.epcb2)",
            "fixture": "针表 (*.csv)", "rules": "检查规则 (*.json)"}
        if kind == "folder":
            selected = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        else:
            selected = self._window.create_file_dialog(webview.FileDialog.OPEN, file_types=(file_types[kind],))
        if not selected:
            return None
        path = Path(selected[0] if isinstance(selected, (list, tuple)) else selected)
        if kind == "folder":
            self._folder = path
            return str(path)
        if kind == "fixture":
            return fixture_rows(path)
        if kind == "rules":
            Rules.load(path)
            return json.loads(path.read_text(encoding="utf-8-sig"))
        load_board(path)
        self._paths[kind] = path
        return self._setup()

    @guarded
    def analyze(self, rows, settings):
        if set(self._paths) != {"old", "new"}:
            raise InputError("请先选好旧版和新版工程")
        if not rows:
            raise InputError("请导入实际针表或新增一行通道")
        old = load_board(self._paths["old"])
        new = load_board(self._paths["new"])
        with tempfile.TemporaryDirectory() as temp:
            table = Path(temp) / "fixture.csv"
            config = Path(temp) / "rules.json"
            config.write_text(encode(settings), encoding="utf-8")
            with table.open("w", encoding="utf-8-sig", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(COLUMNS)
                writer.writerows(rows)
            problem = prepare(old, new, read_fixture(table), Rules.load(config))
            self._folder.mkdir(parents=True, exist_ok=True)
            out = self._folder / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            out.mkdir()
            data = generate(problem, out)
            (out / "fixture.csv").write_bytes(table.read_bytes())
            (out / "rules.json").write_bytes(config.read_bytes())
        self._last = out
        return dict(status=data["status"], directory=str(out),
                    html=(out / "report.html").read_text(encoding="utf-8"))

    @guarded
    def reveal(self, target):
        if self._last is None:
            raise InputError("请先运行检查")
        path = {"report": self._last / "report.html", "folder": self._last}[target]
        if not path.exists():
            raise InputError("文件已移动或不存在")
        if sys.platform == "win32":
            os.startfile(str(path))
        else:
            import webbrowser
            webbrowser.open(path.as_uri())
        return True


def launch():
    import webview
    bridge = Desktop()
    html = (HERE / "desktop.html").read_text(encoding="utf-8").replace("@@VERSION@@", __version__)
    bridge._window = webview.create_window(
        "针桥 ProbeBridge · 改版针床复核", html=html, js_api=bridge,
        width=1220, height=850, min_size=(880, 640),
        background_color="#eef3f5", text_select=True)
    webview.start(private_mode=True)


if __name__ == "__main__":
    launch()
