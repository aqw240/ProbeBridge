"""Read JLCEDA Pro folder projects without executing project content."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


class InputError(ValueError):
    """A design or a fixture cannot be checked reliably."""


@dataclass(frozen=True)
class Atom:
    data: dict
    line: int


def records(file: Path):
    """Split on the grammar boundary, never a literal || inside a JSON string."""
    decoder = json.JSONDecoder()
    with file.open(encoding="utf-8-sig") as stream:
        for line, text in enumerate(stream, 1):
            text = text.strip()
            if not text:
                continue
            try:
                meta, offset = decoder.raw_decode(text)
                tail = text[offset:].lstrip()
                if not tail.startswith("||") or not isinstance(meta, dict):
                    raise ValueError("缺少 || 分隔符或元数据")
                data = tail[2:].strip().removesuffix("|").strip()
                # The last atom may have no trailing pipe. Empty payloads delete.
                value = json.loads(data) if data else ""
                if not isinstance(value, dict) and value != "":
                    raise ValueError("图元内容应为对象或删除标记")
                if not isinstance(meta.get("type"), str):
                    raise ValueError("缺少图元类型")
                yield line, meta, value
            except (TypeError, ValueError) as exc:
                raise InputError(f"{file.name}:{line} 记录损坏 · {exc}") from exc


def documents(file: Path) -> dict[tuple[str, str], dict[tuple[str, str], Atom]]:
    """Collapse updates by ticket, then lexicographically smallest client."""
    latest = {}
    doc = None
    for line, meta, value in records(file):
        kind = meta["type"]
        if kind in ("DOCHEAD", "DOCTYPE"):
            if not value or not value.get("docType") or not value.get("uuid"):
                raise InputError(f"{file.name}:{line} 文档头缺失类型或 UUID")
            doc = value["docType"], value["uuid"]
            client = str(value.get("client", ""))
            latest.setdefault(doc, {})
            continue
        if doc is None:
            raise InputError(f"{file.name}:{line} 图元前缺少 DOCHEAD")
        if kind == "DELETE_DOC":
            latest.pop(doc, None)
            doc = None
            continue
        # Only materialise geometry and lookup records required for the audit.
        if doc[0] not in ("PCB", "FOOTPRINT"):
            continue
        if kind not in {
            "META",
            "PAD",
            "ATTR",
            "PAD_NET",
            "COMPONENT",
            "POLY",
            "LINE",
            "NET",
            "CANVAS",
            "VIA",
        }:
            continue
        key, ticket = meta.get("id"), meta.get("ticket", 0)
        if not isinstance(key, str) or not key or type(ticket) is not int:
            raise InputError(f"{file.name}:{line} 图元 ID 或 ticket 无效")
        slot = kind, key
        rank = (-ticket, client)
        prev = latest[doc].get(slot)
        if prev is None or rank < prev[0]:
            latest[doc][slot] = rank, Atom(value, line)
        elif rank == prev[0] and prev[1].data != value:
            raise InputError(f"{file.name}:{line} 同版本图元冲突 {key}")
    return {d: {k: a for k, (_, a) in items.items() if a.data != ""} for d, items in latest.items()}


def open_pcb(path: str | Path, pcb: str | None = None):
    """Require unambiguous board choice, and check that the index agrees."""
    path = Path(path)
    if path.is_dir():
        indices = list(path.glob("*.eprj3"))
        if len(indices) != 1:
            raise InputError("目录中应有且仅有一个 .eprj3 索引")
        path = indices[0]
    if path.suffix.lower() == ".epcb2":
        return path, documents(path), None
    if path.suffix.lower() != ".eprj3":
        raise InputError("输入须为 .eprj3、其工程目录或 .epcb2 文件")
    index = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(index, dict) or index.get("format", "folder") != "folder":
        raise InputError("仅支持文件夹格式的 EDA 工程")
    boards = index.get("profile", {}).get("pcbs", {})
    files = sorted((path.parent / "pcb").glob("*.epcb2"))
    if pcb:
        files = [p for p in files if p.stem == pcb]
    if len(files) != 1:
        raise InputError(f"找到 {len(files)} 个匹配的 PCB，请用文件名指定唯一目标")
    file = files[0]
    docs = documents(file)
    if boards:
        for kind, uid in docs:
            if kind == "PCB" and (uid not in boards or boards[uid].get("title") != file.stem):
                raise InputError(f"索引与 {file.name} 的 UUID 或标题不一致")
    return file, docs, path
