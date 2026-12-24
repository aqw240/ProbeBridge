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
from probebridge.config import COLUMNS, Rules, read_fixture, safe_cell
from probebridge.contact import prepare
from probebridge.records import InputError
from probebridge.verify import verify

HERE = Path(__file__).resolve().parent
SAMPLES = HERE / "examples"
APP_ROOT = (
    Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else HERE / "build"
)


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
    return [
        [p.channel, p.net, *p.at, p.side, int(p.required), int(p.locked)]
        for p in read_fixture(path)
    ]


def defaults():
    rules = json.loads((SAMPLES / "rules.json").read_text(encoding="utf-8"))
    rules.update(anchors=[], allow_rewire=False)
    return rules


def proposed(old, new):
    """Only propose round datums and pads explicitly marked TEST in the design."""
    index = Counter(p.ref for p in old.pads)
    target = Counter(p.ref for p in new.pads)
    holes = {p.ref for p in new.pads if p.hole_mm > 0}
    anchors = [
        p.ref
        for p in old.pads
        if p.hole_mm > 0
        and p.ref in holes
        and p.ref
        and index[p.ref] == target[p.ref] == 1
        and not p.net
    ]
    tests = [p for p in old.pads if p.test and p.net and not p.drilled and p.side != "multi"]
    tests.sort(key=lambda p: (p.side, -p.at[1], p.at[0], p.ref))
    return anchors, [
        [f"P{i:02}", p.net, round(p.at[0], 6), round(p.at[1], 6), p.side, 1, 0]
        for i, p in enumerate(tests, 1)
    ]


class Desktop:
    def __init__(self, output=None):
        self._folder = Path(output) if output else APP_ROOT / "针桥结果"
        self._paths = {}
        self._last = None
        self._checked = None
        self._window = None
        self._lock = Lock()

    def _setup(self):
        state = {"files": {}, "base": str(self._folder), "settings": defaults(), "rows": []}
        boards = {}
        for side, path in self._paths.items():
            b = boards[side] = load_board(path)
            state["files"][side] = dict(
                file=path.name,
                count=len(b.pads),
                pcb=b.file,
                tests=sum(int(p.test) for p in b.pads),
                actual=str(path),
            )
        if "old" in boards and "new" in boards:
            state["settings"]["anchors"], state["rows"] = proposed(boards["old"], boards["new"])
        return state

    @guarded
    def start(self, case):
        if case not in (*CASES, "manual"):
            raise InputError("未知示例")
        self._paths = {}
        self._last = None
        self._checked = None
        if case != "manual":
            self._paths = {
                "old": SAMPLES / "base/base.eprj3",
                "new": SAMPLES / case / f"{case}.eprj3",
            }
        state = self._setup()
        if case != "manual":
            state["settings"] = json.loads((SAMPLES / "rules.json").read_text(encoding="utf-8"))
            state["rows"] = fixture_rows(SAMPLES / "fixture.csv")
        return state

    @guarded
    def choose(self, kind):
        import webview

        file_types = {
            "old": "EDA 工程或单板 (*.eprj3;*.epcb2)",
            "new": "EDA 工程或单板 (*.eprj3;*.epcb2)",
            "fixture": "针表 (*.csv)",
            "rules": "检查规则 (*.json)",
        }
        if kind == "folder":
            selected = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        else:
            selected = self._window.create_file_dialog(
                webview.FileDialog.OPEN, file_types=(file_types[kind],)
            )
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
    def catalogue(self, side):
        if side not in self._paths:
            raise InputError("请先选择要查看的工程")
        board = load_board(self._paths[side])
        refs = Counter(p.ref for p in board.pads)
        match = Counter()
        identities = set()
        other = "new" if side == "old" else "old"
        if other in self._paths:
            pads = load_board(self._paths[other]).pads
            match = Counter(p.ref for p in pads)
            identities = {p.uid for p in pads}
        result = []
        for p in board.pads:
            name = (
                p.ref
                if p.ref and refs[p.ref] == 1 and "," not in p.ref and "，" not in p.ref
                else p.uid
            )
            common = match[p.ref] == 1 if name != p.uid else name in identities
            result.append(
                dict(
                    name=name,
                    ref=p.ref,
                    net=p.net,
                    uid=p.uid,
                    x=round(p.at[0], 6),
                    y=round(p.at[1], 6),
                    side=p.side,
                    test=p.test,
                    hole=p.drilled,
                    mask=p.mask,
                    usable=bool(p.net and not p.drilled and not p.special and p.side != "multi"),
                    datum=bool(common and (not p.drilled or p.hole_mm)),
                )
            )
        return result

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
                for ch, net, *rest in rows:
                    writer.writerow([safe_cell(ch), safe_cell(net), *rest])
            problem = prepare(old, new, read_fixture(table), Rules.load(config))
            self._folder.mkdir(parents=True, exist_ok=True)
            out = self._folder / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            out.mkdir()
            data = generate(problem, out)
            (out / "fixture.csv").write_bytes(table.read_bytes())
            (out / "rules.json").write_bytes(config.read_bytes())
        self._last = out
        self._checked = problem
        return dict(
            status=data["status"],
            directory=str(out),
            html=(out / "report.html").read_text(encoding="utf-8"),
        )

    def _verify_file(self, path):
        if self._checked is None:
            raise InputError("请先生成本次报告")
        result = verify(self._checked, path)
        result["file"] = Path(path).name
        return result

    @guarded
    def recheck(self):
        """Use the same in-memory boards and constraints as the open report."""
        import webview

        if self._last is None:
            raise InputError("请先生成本次报告")
        selected = self._window.create_file_dialog(
            webview.FileDialog.OPEN,
            directory=str(self._last),
            file_types=("改针方案 (*.csv)",),
        )
        if not selected:
            return None
        return self._verify_file(selected[0] if isinstance(selected, (list, tuple)) else selected)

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

    webview.settings["ALLOW_FILE_URLS"] = False
    bridge = Desktop()
    html = (HERE / "desktop.html").read_text(encoding="utf-8").replace("@@VERSION@@", __version__)
    bridge._window = webview.create_window(
        "针桥 ProbeBridge · 改版针床复核",
        html=html,
        js_api=bridge,
        width=1220,
        height=850,
        min_size=(880, 640),
        background_color="#eef3f5",
        text_select=True,
    )
    webview.start(private_mode=True, icon=str(HERE / "tools/bridge.ico"))


if __name__ == "__main__":
    launch()
