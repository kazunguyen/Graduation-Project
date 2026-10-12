"""Joern-backed GraphVerb extraction for the external and holdout runs.

The bundled Joern version writes a CPG archive with ``joern-parse --output``
and exports Neo4j CSV files with ``joern-export``.  Older code expected a
directory containing ``nodes.csv``/``edges.csv`` and silently converted every
Joern failure into a placeholder.  This adapter uses the current CLI and
raises on failures so a bad graph run cannot be mistaken for a completed one.
"""

from __future__ import annotations

import csv
import os
import re
import shutil
import subprocess
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any


PLACEHOLDER = "(No graph information available)"
SINK_APIS = {
    "strcpy", "strcat", "sprintf", "gets", "scanf", "vsprintf", "memcpy",
    "memmove", "memset", "bcopy", "malloc", "calloc", "realloc", "free",
    "alloca", "kmalloc", "kfree", "kzalloc", "vmalloc", "read", "write",
    "fread", "fwrite", "recv", "send",
}
RELEVANT_EDGE_TYPES = {
    "DDG", "CDG", "REACHING_DEF", "CALL", "CFG", "DOMINATE", "POST_DOMINATE",
}
DATA_EDGE_TYPES = {"DDG", "CDG", "REACHING_DEF", "CALL"}


class GraphVerbError(RuntimeError):
    """Raised when Joern cannot produce a usable graph."""


def _command(tool: Path, arguments: list[str]) -> list[str]:
    """Return an executable command on Windows, WSL and POSIX hosts."""
    tool = tool.resolve()
    if not tool.is_file():
        raise FileNotFoundError(tool)
    if os.name == "nt":
        return [str(tool), *arguments]
    if tool.suffix.lower() == ".bat":
        cmd = shutil.which("cmd.exe")
        if not cmd:
            raise GraphVerbError(f"Cannot execute Windows batch file from this host: {tool}")
        return [cmd, "/c", str(tool), *arguments]
    if os.access(tool, os.X_OK):
        return [str(tool), *arguments]
    # Files on /mnt/c often lose the executable bit when accessed from WSL.
    return ["sh", str(tool), *arguments]


def resolve_export_tool(joern_parse: Path, joern_export: Path | None = None) -> Path:
    if joern_export is not None:
        return joern_export.resolve()
    name = joern_parse.name.lower()
    if "joern-parse" in name:
        candidates = [
            joern_parse.with_name(name.replace("joern-parse", "joern-export")),
            joern_parse.with_name("joern-export"),
            joern_parse.with_name("joern-export.bat"),
        ]
    else:
        candidates = [joern_parse.with_name("joern-export"), joern_parse.with_name("joern-export.bat")]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError("Could not find joern-export next to joern-parse; pass --joern-export explicitly.")


def _run(command: list[str], timeout: int, label: str) -> None:
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise GraphVerbError(f"{label} timed out after {timeout}s") from exc
    if completed.returncode != 0:
        stderr = (completed.stderr or completed.stdout or "").strip()
        raise GraphVerbError(f"{label} failed with exit code {completed.returncode}: {stderr[-2000:]}")


def _header_for(data_file: Path) -> Path:
    name = data_file.name.replace("_data.csv", "_header.csv")
    header = data_file.with_name(name)
    if not header.is_file():
        raise GraphVerbError(f"Missing Neo4j CSV header for {data_file}")
    return header


def _read_neo4j_rows(data_file: Path) -> list[dict[str, str]]:
    with _header_for(data_file).open(encoding="utf-8", errors="replace", newline="") as handle:
        header = next(csv.reader(handle), None)
    if not header:
        return []
    rows: list[dict[str, str]] = []
    with data_file.open(encoding="utf-8", errors="replace", newline="") as handle:
        for values in csv.reader(handle):
            if not values:
                continue
            padded = values + [""] * max(0, len(header) - len(values))
            rows.append({key: padded[index] for index, key in enumerate(header)})
    return rows


def _node_value(row: dict[str, str], *keys: str) -> str:
    for key in keys:
        value = row.get(key)
        if value:
            return value
    return ""


def _load_graph(export_dir: Path) -> tuple[dict[str, dict[str, str]], list[tuple[str, str, str]]]:
    nodes: dict[str, dict[str, str]] = {}
    edges: list[tuple[str, str, str]] = []
    for data_file in export_dir.rglob("nodes_*_data.csv"):
        for row in _read_neo4j_rows(data_file):
            node_id = _node_value(row, ":ID", "id", "key")
            if not node_id:
                continue
            label = _node_value(row, ":LABEL", "label", "type")
            nodes[node_id] = {
                "code": _node_value(row, "CODE:string", "CODE", "code").replace("\n", " ").strip(),
                "type": label.split(";")[0] if label else "",
            }
    for data_file in export_dir.rglob("edges_*_data.csv"):
        edge_name = data_file.name.removesuffix("_data.csv")
        edge_type_from_name = edge_name.removeprefix("edges_")
        for row in _read_neo4j_rows(data_file):
            source = _node_value(row, ":START_ID", "start", "source")
            destination = _node_value(row, ":END_ID", "end", "destination")
            edge_type = _node_value(row, ":TYPE", "type") or edge_type_from_name
            if source and destination:
                edges.append((source, destination, edge_type))
    return nodes, edges


def _contains_sink(text: str) -> bool:
    lowered = text.lower()
    return any(re.search(rf"(?<![a-z0-9_]){re.escape(api)}(?![a-z0-9_])", lowered) for api in SINK_APIS)


def _verbalize(nodes: dict[str, dict[str, str]], edges: list[tuple[str, str, str]]) -> str:
    if not nodes:
        raise GraphVerbError("Joern export contained no graph nodes.")
    sinks = {node_id for node_id, info in nodes.items() if _contains_sink(info["code"])}
    if not sinks:
        sinks = {node_id for node_id, info in nodes.items() if info["type"] == "CALL"}
    reverse: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for source, destination, edge_type in edges:
        if edge_type in RELEVANT_EDGE_TYPES:
            reverse[destination].append((source, edge_type))
    relevant = set(sinks)
    frontier = list(sinks)
    sliced: list[tuple[str, str, str]] = []
    for _ in range(3):
        next_frontier: list[str] = []
        for destination in frontier:
            for source, edge_type in reverse[destination]:
                if source not in relevant:
                    relevant.add(source)
                    next_frontier.append(source)
                sliced.append((source, destination, edge_type))
        frontier = next_frontier
    dangerous = [
        f"- {nodes[node_id]['code'][:160]} [{nodes[node_id]['type']}]"
        for node_id in relevant
        if node_id in nodes and _contains_sink(nodes[node_id]["code"])
    ][:12]
    flows = [
        f"- {nodes.get(source, {}).get('code', '?')[:70]} -> {nodes.get(destination, {}).get('code', '?')[:70]} [{edge_type}]"
        for source, destination, edge_type in sliced
        if edge_type in DATA_EDGE_TYPES and source in nodes and destination in nodes
    ][:18]
    sections = [f"Graph summary: {len(nodes)} nodes, {len(edges)} edges exported; {len(relevant)} relevant nodes, {len(sliced)} sliced edges."]
    if dangerous:
        sections.insert(0, "Dangerous operations found:\n" + "\n".join(dangerous))
    if flows:
        sections.append("Data/control-flow evidence:\n" + "\n".join(flows))
    return "\n\n".join(sections)[:2000]


def graphverb(code: str, joern_parse: Path, joern_export: Path | None = None, timeout: int = 120) -> str:
    """Parse and verbalize one function; never silently return a placeholder."""
    export_tool = resolve_export_tool(joern_parse, joern_export)
    with TemporaryDirectory(prefix="grace-graphverb-") as temporary:
        root = Path(temporary) / "input"
        root.mkdir()
        (root / "function.c").write_text(code, encoding="utf-8")
        cpg = Path(temporary) / "cpg.bin.zip"
        export_dir = Path(temporary) / "export"
        _run(_command(joern_parse, [str(root), "--output", str(cpg)]), timeout, "joern-parse")
        _run(_command(export_tool, [str(cpg), "--repr", "cpg", "--format", "neo4jcsv", "--out", str(export_dir)]), timeout, "joern-export")
        nodes, edges = _load_graph(export_dir)
        return _verbalize(nodes, edges)
