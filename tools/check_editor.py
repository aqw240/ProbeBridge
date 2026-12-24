"""Verify coupons against the installed JLCEDA/EasyEDA Pro desktop CLI.

Always use temporary copies, check both CLI and business results, and close
only the headless session opened here. No edits to the original projects.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from probebridge.board import MM, load_board

READ = """
if (!await eda.dmt_Project.waitForReady(__CLI__.args.project,30000))
    throw Error("project tree unavailable");
const boards=await eda.dmt_Pcb.getAllPcbsInfo();
if (boards.length!==1) throw Error("expected one PCB");
const tab=await eda.dmt_EditorControl.openDocument(boards[0].uuid);
if (!tab || !await eda.dmt_EditorControl.waitForDocumentReady(tab,30000))
    throw Error("PCB not ready");
const pads=await eda.pcb_PrimitivePad.getAll();
for(const c of await eda.pcb_PrimitiveComponent.getAll())
    pads.push(...await c.getAllPins());
const drc=await eda.pcb_Drc.check(true,false,true);
if (!Array.isArray(drc)) throw Error("unexpected DRC response");
await eda.dmt_EditorControl.zoomToAllPrimitives(tab);
return {version:eda.sys_Environment.getEditorCurrentVersion(),uuid:boards[0].uuid,
        drc:drc.length,pads:pads.map(p=>[p.getState_PrimitiveId(),p.getState_PadNumber(),
        p.getState_Net()||"",p.getState_X(),p.getState_Y(),p.getState_Layer(),p.getState_Rotation()])};
"""
CAPTURE = """
const image=await eda.dmt_EditorControl.getCurrentRenderedAreaImage();
if (!image?.size) throw Error("empty render");
const u=new Uint8Array(await image.arrayBuffer());
let s="";
for(let i=0;i<u.length;i+=8192) s+=String.fromCharCode(...u.subarray(i,i+8192));
return btoa(s);
"""


def run(exe, *args):
    result = subprocess.run(
        [exe, *args], capture_output=True, encoding="utf-8", errors="replace", timeout=145
    )
    try:
        response = json.loads(result.stdout)
    except ValueError:
        raise RuntimeError(result.stderr[:300] or "Missing CLI response") from None
    if not response.get("ok") or result.returncode:
        raise RuntimeError(response.get("error", "CLI failed"))
    return response["value"]


def unique_pads(records):
    # Some builds also return component pins in getAll(). Merge only identical
    # observations, never hide an API disagreement over the same primitive.
    by_id = {}
    for rec in records:
        if rec != by_id.setdefault(rec[0], rec):
            raise RuntimeError(f"editor APIs disagree for pad {rec[0]}")
    return list(by_id.values())


def cross_check(board, seen):
    if seen["uuid"] != board.uuid:
        raise RuntimeError("different board loaded")
    index = {p.uid: p for p in board.pads}
    if len(index) != len(seen["pads"]):
        raise RuntimeError(f"pad count mismatch: file {len(index)}, editor {len(seen['pads'])}")
    maximum = 0
    for uid, ref, net, x, y, layer, angle in seen["pads"]:
        pad = index.pop(uid)
        distance = math.dist(pad.at, (x * MM, y * MM))
        delta = abs((pad.angle - angle + 180) % 360 - 180)
        if (
            pad.net != net
            or pad.side != {1: "top", 2: "bottom", 12: "multi"}[layer]
            or distance > 0.002
            or delta > 0.001
        ):
            raise RuntimeError(f"{ref} ({uid}) differs from editor")
        maximum = max(maximum, distance)
    return round(maximum, 8)


def check(exe, folder, output, capture=False, legacy=False):
    board = load_board(folder)
    file = folder / "pcb" / board.file
    options = ["--lenient"] if legacy else []
    validation = run(exe, "format", "validate", "--file", file.as_posix(), *options)
    if not validation["ok"]:
        raise RuntimeError(validation["problems"][:3])
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / folder.name
        shutil.copytree(folder, work)
        path = next(work.glob("*.eprj3")).as_posix()
        session = run(exe, "open", "--path", path, "--headless")["sessionId"]
        try:
            call = ["invoke", "--session", session]
            deadline = time.monotonic() + 60
            while True:
                state = run(exe, *call, "--code", "return await eda.dmt_Project.getReadyState()")
                if state == "ready":
                    break
                if state == "failed" or time.monotonic() >= deadline:
                    raise RuntimeError(f"load: {state}")
                time.sleep(0.25)
            seen = run(exe, *call, "--code", READ, "--args", json.dumps({"project": path}))
            observed = len(seen["pads"])
            seen["pads"] = unique_pads(seen["pads"])
            delta = cross_check(board, seen)
            if capture:
                data = base64.b64decode(run(exe, *call, "--code", CAPTURE))
                if data[:8] != b"\x89PNG\r\n\x1a\n":
                    raise RuntimeError("Unexpected screenshot format")
                (output / (folder.name + ".png")).write_bytes(data)
        finally:
            closed = run(exe, "session", "close", "--session", session, "--destroy")
            if closed.get("status") != "closed":
                raise RuntimeError("check CLI session cleanup")
    if seen["drc"] and not legacy:
        raise RuntimeError(f"{folder.name} DRC count: {seen['drc']}")
    return dict(
        case=folder.name,
        sha256_lf=hashlib.sha256(file.read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
        editor=seen["version"],
        validation=validation["summary"],
        mode="legacy" if legacy else "strict",
        pads=len(seen["pads"]),
        max_center_delta_mm=delta,
        duplicate_observations=observed - len(seen["pads"]),
        mismatches=0,
        drc=seen["drc"],
        session="closed",
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", default=shutil.which("lceda-pro") or shutil.which("easyeda-pro"))
    parser.add_argument("--capture", action="store_true", help="save editor canvas PNGs")
    parser.add_argument("--out", type=Path, default=ROOT / "build/editor")
    parser.add_argument("--stress", type=int, help="include files from tools/stress.py --pairs N")
    parser.add_argument("--official", type=Path, help="optional original eprj3-example folder")
    args = parser.parse_args()
    if not args.exe:
        parser.error("Install a recent JLCEDA Pro or EasyEDA Pro desktop client first")
    args.out.mkdir(parents=True, exist_ok=True)
    targets = [ROOT / "examples" / name for name in ("base", "rotate", "eco", "crowded", "blocked")]
    if args.stress:
        targets.extend(ROOT / "build" / f"stress-{args.stress}" / name for name in ("prev", "next"))
    if args.official:
        targets.append(args.official.resolve())
    results = []
    for path in targets:
        external = bool(args.official and path == args.official.resolve())
        row = check(args.exe, path, args.out, args.capture and not external, external)
        results.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
        (args.out / "checks.json").write_text(
            json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )


if __name__ == "__main__":
    main()
