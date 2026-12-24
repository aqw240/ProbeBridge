"""Command line interface; all outputs stay on disk, no network calls."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from . import __version__
from .board import load_board
from .config import Rules, read_fixture
from .contact import WHY, prepare
from .export import overlay, render_report
from .records import InputError
from .solver import solve
from .verify import audit_data, verify, write_plan

ROOT = Path(__file__).resolve().parents[1]
CASES = ("rotate", "eco", "crowded", "blocked")
OUTPUTS = ("plan.csv", "report.html", "fixture-top.svg", "fixture-bottom.svg", "audit.json")


def encode(data):
    return json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def problem_from_args(args):
    return prepare(
        load_board(args.old, args.old_pcb),
        load_board(args.new, args.new_pcb),
        read_fixture(args.fixture),
        Rules.load(args.rules),
    )


@contextmanager
def staging(folder, sources):
    """Validate in a temporary directory. Never rewrite an input or foreign file."""
    path = Path(folder)
    path.mkdir(parents=True, exist_ok=True)
    marker = path / ".probebridge"
    ours = (
        marker.is_file()
        and not marker.is_symlink()
        and marker.read_bytes() == b"ProbeBridge output v1\n"
    )
    for name in (*OUTPUTS, marker.name):
        dest = path / name
        if dest.is_symlink() or (dest.exists() and (not ours or not dest.is_file())):
            raise InputError(f"输出与既有文件冲突 {dest}，请另选目录")
        if any(dest.resolve() == Path(p).resolve() for p in sources):
            raise InputError("输出目录会覆盖输入文件")
    with tempfile.TemporaryDirectory(dir=path) as tmp:
        temp = Path(tmp)
        yield temp
        if not ours:
            marker.write_bytes(b"ProbeBridge output v1\n")
        for filename in OUTPUTS:
            source = temp / filename
            dest = path / filename
            if source.exists():
                os.replace(source, dest)
            elif ours and dest.exists():
                dest.unlink()


def run(args):
    p = problem_from_args(args)
    if args.command == "verify":
        check = verify(p, args.plan)
        print(encode(check), end="")
        return 0 if check["valid"] and check["complete"] else 2
    data = generate(p, args.out, [args.old, args.new, args.rules, args.fixture])
    return summarize(data, p, args)


def generate(p, output, sources=()):
    solution = solve(p)
    with staging(output, sources) as folder:
        plan = folder / "plan.csv"
        write_plan(plan, solution)
        check = verify(p, plan)
        data = audit_data(p, solution, check)
        data["version"] = __version__
        (folder / "audit.json").write_text(encode(data), encoding="utf-8")
        (folder / "report.html").write_text(render_report(data), encoding="utf-8")
        if data["status"] in ("REUSE", "MODIFY"):
            for side in sorted({r.side for r in p.probes}):
                (folder / f"fixture-{side}.svg").write_text(overlay(data, side), encoding="utf-8")
    return data


def summarize(data, p, args):
    s, check = data["solver"], data["verification"]
    print(f"{data['status']}  {p.old.file} → {p.new.file}")
    print(
        f"必测 {s['covered']}/{s['required']}  ·  贪心 {s['greedy_required']}/{s['required']}"
        f"  ·  原针异常 {sum(h.code != 'OK' for h in p.hits.values())}  ·  "
        f"复读 {check['checked']} 针 / {check['pairs']} 对"
    )
    for row in data["channels"]:
        ch, hit, opt = row["probe"]["channel"], row["hit"], row["selected"]
        if hit["code"] != "OK" or not opt or opt["action"] != "KEEP":
            info = f"{opt['action']} {opt['ref']}" if opt else "未覆盖"
            print(f"  {ch}  {row['probe']['net']}  {WHY[hit['code']]}  →  {info}")
    print(f"报告 {Path(args.out) / 'report.html'}")
    if data["status"] in ("BLOCKED", "REVIEW"):
        return 2
    return 2 if args.require_reuse and data["status"] != "REUSE" else 0


def parser():
    cli = argparse.ArgumentParser(
        prog="probebridge", description="针桥 · PCB 改版针床复用与错网检查"
    )
    cli.add_argument("--version", action="version", version=__version__)
    sub = cli.add_subparsers(dest="command", required=True)
    scan = sub.add_parser("inspect", help="列出 PCB 焊盘、网络与图元定位信息")
    scan.add_argument("project")
    scan.add_argument("--pcb", help="指定 .epcb2 文件名，不带扩展名")
    scan.add_argument("--net")
    for cmd, text in (
        ("check", "分析改版并导出结果"),
        ("verify", "复读外部针表并校验"),
        ("demo", "运行仓库内的示例"),
    ):
        sp = sub.add_parser(cmd, help=text)
        if cmd == "demo":
            sp.add_argument("case", choices=CASES)
        else:
            sp.add_argument("old")
            sp.add_argument("new")
            sp.add_argument("--old-pcb")
            sp.add_argument("--new-pcb")
            sp.add_argument("--fixture", required=True)
            sp.add_argument("--rules", required=True)
        if cmd == "verify":
            sp.add_argument("--plan", required=True)
        else:
            sp.add_argument("-o", "--out", required=cmd != "demo")
            sp.add_argument("--require-reuse", action="store_true", help="原针表不适配也返回 2")
    return cli


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.command == "inspect":
            board = load_board(args.project, args.pcb)
            print(f"{board.file}  {board.uuid}  {len(board.pads)} pads")
            for p in board.pads:
                if args.net is None or args.net == p.net:
                    print(
                        f"{p.ref:<12} {p.net:<14} {p.side:<6} {p.at[0]:10.4f} {p.at[1]:10.4f}"
                        f"  {p.uid}  L{p.line}" + ("  TEST" if p.test else "")
                    )
            return 0
        if args.command == "demo":
            samples = ROOT / "examples"
            if not (samples / "fixture.csv").exists():
                raise InputError("请在完整仓库根目录运行 demo")
            args.old, args.new = samples / "base", samples / args.case
            args.old_pcb = args.new_pcb = None
            args.fixture, args.rules = samples / "fixture.csv", samples / "rules.json"
            args.out = args.out or Path("build") / args.case
        return run(args)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
        print(f"INPUT_ERROR  {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
