"""Black-box checks for every public example, changed rules and a damaged plan."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "examples"
OUT = ROOT / "build/acceptance"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def inputs():
    return {
        file.relative_to(ROOT).as_posix(): digest(file)
        for file in sorted(SAMPLES.rglob("*"))
        if file.is_file()
    }


def cli(*argv, code=0):
    proc = subprocess.run(
        [sys.executable, "-m", "probebridge", *map(str, argv)],
        capture_output=True,
        encoding="utf-8",
        cwd=ROOT,
        env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
        timeout=45,
    )
    require(
        proc.returncode == code,
        f"{argv} expected {code}, got {proc.returncode}\n{proc.stdout}{proc.stderr}",
    )
    return proc.stdout


def run():
    before = inputs()
    records = {}
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=OUT) as temp:
        base = Path(temp)
        original = json.loads((SAMPLES / "rules.json").read_text(encoding="utf-8"))
        common = ["examples/base", "examples/eco", "--fixture", "examples/fixture.csv"]
        # Some outcomes intentionally have no printable drawing.
        for case, status, code, greedy, solved, missing, edits in [
            ("rotate", "REUSE", 0, 8, 8, [], {}),
            ("eco", "MODIFY", 0, 8, 8, [], {}),
            ("crowded", "MODIFY", 0, 7, 8, [], {}),
            ("blocked", "BLOCKED", 2, 5, 6, ["P04", "P08"], {}),
            ("no_rewire", "BLOCKED", 2, 6, 6, ["P02", "P03"], {"allow_rewire": False}),
            ("limited", "REVIEW", 2, 8, 8, [], {"node_limit": 1}),
        ]:
            folder = base / case
            board = "eco" if edits else case
            rules = SAMPLES / "rules.json"
            if edits:
                rules = base / (case + ".json")
                rules.write_text(json.dumps({**original, **edits}), encoding="utf-8")
                args = ["check", *common, "--rules", rules]
            else:
                args = ["demo", case]
            cli(*args, "-o", folder, code=code)
            data = json.loads((folder / "audit.json").read_text(encoding="utf-8"))
            s = data["solver"]
            check = data["verification"]
            rows = {r["probe"]["channel"]: r for r in data["channels"]}
            require(
                (data["status"], s["greedy_required"], s["covered"], s["required"])
                == (status, greedy, solved, 8),
                case,
            )
            require(check["valid"] and check["missing"] == missing, f"{case} readback")
            require(check["pairs"] == solved * (solved - 1) // 2, f"{case} pairs")
            require((folder / "fixture-top.svg").exists() == (code == 0), f"{case} SVG")
            require((folder / "report.html").is_file(), f"{case} report")
            plan = folder / "plan.csv"
            result = json.loads(
                cli(
                    "verify",
                    "examples/base",
                    f"examples/{board}",
                    "--fixture",
                    "examples/fixture.csv",
                    "--rules",
                    rules,
                    "--plan",
                    plan,
                    code=2 if missing else 0,
                )
            )
            require(result == check, f"{case} stand-alone verification")
            if case == "eco":
                require(
                    rows["P02"]["hit"]["actual"] == "GND"
                    and rows["P03"]["hit"]["actual"] == "VBAT",
                    "swapped networks not detected",
                )
                require(
                    rows["P05"]["hit"]["margin"] < 0 < rows["P05"]["selected"]["margin"],
                    "expected margin recovery",
                )
                require(check["retire"] == ["P05", "P06", "P07"], "retired sockets")
                require(sum(r["hit"]["code"] != "OK" for r in rows.values()) == 5, "old issues")
            if case == "crowded":
                require(
                    rows["P01"]["selected"]["ref"] == "B1"
                    and rows["P02"]["selected"]["ref"] == "T2",
                    "joint reassignment",
                )
            if case == "rotate":
                require(abs(data["transform"]["angle"] - 90) < 1e-5, "rotation")
            if case == "limited":
                require(not s["optimal"], "node limit")
            records[case] = dict(
                status=status,
                exit_code=code,
                greedy=greedy,
                covered=solved,
                missing=missing,
                checked_pairs=result["pairs"],
                plan_sha256_lf=digest(plan),
            )
            print(
                f"{case:10} {status:8}  {greedy}/8 -> {solved}/8   pairs {result['pairs']:2}   exit {code}"
            )
        # Alter a copy only. The verifier must find the discrepancy even if coordinates agree.
        text = (base / "eco/plan.csv").read_text(encoding="utf-8-sig")
        altered = list(csv.reader(io.StringIO(text)))
        altered[2][altered[0].index("net")] = "GND"
        damaged = base / "changed.csv"
        with damaged.open("w", newline="", encoding="utf-8") as file:
            csv.writer(file).writerows(altered)
        rejected = json.loads(
            cli("verify", *common, "--rules", "examples/rules.json", "--plan", damaged, code=2)
        )
        require(
            not rejected["valid"] and any("P02" in msg for msg in rejected["errors"]),
            "changed net accepted",
        )
        cli("demo", "eco", "--require-reuse", "-o", base / "strict", code=2)
        cli("demo", "rotate", "--require-reuse", "-o", base / "strict", code=0)
        require("VBAT" in cli("inspect", "examples/base", "--net", "VBAT"), "inspect")
    require(before == inputs(), "input changed")
    result = dict(
        version=cli("--version").strip(),
        cases=records,
        altered_net=rejected["errors"],
        strict_reuse=dict(rotate=0, eco=2),
        input_sha256_lf=before,
        inputs_unchanged=True,
    )
    (OUT / "checks.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    print("PASS  |  changed network rejected  |  inputs unchanged")


if __name__ == "__main__":
    run()
