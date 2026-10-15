"""Reparse reusable V5 Joern DOT/CPG artifacts for the frozen Reveal test set."""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import shutil
import subprocess
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any


NODE_LINE = re.compile(r'^\s*(?P<id>"[^"]+"|[^\s\[]+)\s*\[(?P<attrs>.*)\]\s*;?\s*$')
EDGE_LINE = re.compile(r'^\s*(?P<src>"[^"]+"|[^\s\[]+)\s*->\s*(?P<dst>"[^"]+"|[^\s\[]+)(?:\s*\[(?P<attrs>.*)\])?')
LABEL_QUOTED = re.compile(r'label\s*=\s*"(?P<quoted>(?:\\.|[^"])*)"', re.S)
LABEL_HTML = re.compile(r'label\s*=\s*<', re.S)
SINK_RE = re.compile(r'\b(memcpy|memmove|strcpy|strncpy|strcat|sprintf|snprintf|gets|scanf|malloc|calloc|realloc|free|read|write|copy)\b', re.I)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows), encoding="utf-8")


def write_json(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(row, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def card_for(root: Path, record_id: str) -> Path:
    return root / "cpg" / hashlib.sha256(record_id.encode()).hexdigest()[:24]


def label_from_attrs(attrs: str) -> str:
    match = LABEL_QUOTED.search(attrs or "")
    if match:
        value = match.group("quoted").replace("\\n", " ").replace("\\r", " ").replace('\\"', '"')
        return re.sub(r"\s+", " ", html.unescape(value)).strip()[:600]
    match = LABEL_HTML.search(attrs or "")
    if not match:
        return ""
    value = (attrs or "")[match.end():].strip().removesuffix(">")
    value = re.sub(r"<[^>]*>", " ", value)
    return re.sub(r"\s+", " ", html.unescape(value)).strip()[:600]


def parse_dot(dot_dir: Path) -> tuple[dict[str, str], list[dict[str, str]]]:
    nodes: dict[str, str] = {}
    edges: list[dict[str, str]] = []
    for path in sorted(dot_dir.glob("*.dot")):
        for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            edge = EDGE_LINE.match(line)
            if edge:
                edges.append({"src": edge.group("src").strip('"'), "dst": edge.group("dst").strip('"'), "label": label_from_attrs(edge.group("attrs") or "")})
                continue
            node = NODE_LINE.match(line)
            if node:
                node_id = node.group("id").strip('"')
                label = label_from_attrs(node.group("attrs"))
                # DOT graph defaults such as `node [shape="rect"]` are not
                # CPG nodes and must not make an otherwise empty export look valid.
                if label:
                    nodes[node_id] = label
    return nodes, edges


def render_edges(edges: list[dict[str, str]]) -> list[str]:
    return [f"{edge['src']} -> {edge['dst']} [{edge.get('label', '')}]".rstrip() for edge in edges]


def joern_command(tool: Path, args: list[str]) -> list[str]:
    if os.name == "nt":
        return [str(tool), *args]
    if os.access(tool, os.X_OK):
        return [str(tool), *args]
    return ["sh", str(tool), *args]


def resolve_joern() -> tuple[Path, Path, str]:
    candidates = [Path(os.environ["JOERN_HOME"])] if os.environ.get("JOERN_HOME") else []
    candidates += [Path("/home/yungn/tools/joern/y/joern-cli"), Path("/home/yungn/tools/joern/joern-cli"), Path("/opt/joern/joern-cli")]
    for home in candidates:
        parse, export = home / "joern-parse", home / "joern-export"
        if parse.is_file() and export.is_file():
            help_result = subprocess.run(joern_command(parse, ["--help"]), capture_output=True, text=True, timeout=30)
            help_text = (help_result.stdout or "") + (help_result.stderr or "")
            return parse, export, "--output" if "--output" in help_text else "--out"
    raise FileNotFoundError("Set JOERN_HOME to the directory containing joern-parse and joern-export (WSL/Linux).")


def graphverb(graph: dict[str, Any]) -> tuple[str, int, int]:
    labels = graph.get("node_labels", {})
    edges = graph.get("edge_records", [])
    if graph.get("graph_status") != "joern_exported" or not labels or not edges:
        return ("JOERN PDG STATUS: no admissible parsed node-and-edge graph was produced for this target.", 0, 0)
    sinks = {key for key, value in labels.items() if SINK_RE.search(value)}
    reverse: dict[str, set[str]] = {}
    for edge in edges:
        reverse.setdefault(edge["dst"], set()).add(edge["src"])
    selected = set(sinks)
    queue = deque(sinks)
    while queue:
        for previous in reverse.get(queue.popleft(), ()):
            if previous not in selected:
                selected.add(previous)
                queue.append(previous)
    if not selected:
        selected = set(list(labels)[:40])
    chosen_edges = [edge for edge in edges if edge["src"] in selected and edge["dst"] in selected][:80]
    text = ["SECURITY-RELEVANT CPG BACKWARD SLICE", "SINK NODES:"]
    text.extend(f"- {labels[key]}" for key in sorted(sinks)[:20])
    text.append("SLICE NODES:")
    text.extend(f"- {key}: {labels[key]}" for key in sorted(selected)[:40])
    text.append("SLICE EDGES:")
    text.extend(f"- {line}" for line in render_edges(chosen_edges))
    return "\n".join(text), len(selected), len(chosen_edges)


def run_extraction(target_path: Path, previous_graphs_path: Path, previous_cpg_root: Path,
                   output_root: Path, graphverb_root: Path, workers: int = 10, timeout: int = 180) -> dict[str, Any]:
    targets = read_jsonl(target_path)
    previous = read_jsonl(previous_graphs_path)
    by_id = {row["record_id"]: row for row in previous}
    if len(by_id) != len(previous) or set(by_id) != {row["record_id"] for row in targets}:
        raise ValueError("Previous V5 graph rows do not exactly cover frozen target record_ids")
    for target in targets:
        graph = by_id[target["record_id"]]
        if graph.get("code_sha256") != target.get("code_sha256"):
            raise ValueError(f"V5 graph/code hash mismatch for {target['record_id']}")

    graphs: dict[str, dict[str, Any]] = {}
    missing: list[dict[str, Any]] = []
    reuse_index = []
    for target in targets:
        rid = target["record_id"]
        card = card_for(previous_cpg_root, rid)
        cpg, pdg = card / "target.bin", card / "pdg"
        nodes, edges = parse_dot(pdg) if cpg.is_file() and pdg.is_dir() else ({}, [])
        status = "joern_exported" if nodes and edges else "joern_exported_empty"
        graph = {"record_id": rid, "code_sha256": target["code_sha256"], "graph_status": status,
                 "nodes": [f"{key}: {value}" for key, value in sorted(nodes.items())], "node_labels": nodes,
                 "edges": render_edges(edges), "edge_records": edges, "node_count": len(nodes), "edge_count": len(edges),
                 "parser_version": "dot-labels-v2", "artifact_origin": "reparsed_v5_joern_dot",
                 "source_cpg": str(cpg), "source_pdg_dir": str(pdg)}
        graphs[rid] = graph
        reuse_index.append({"record_id": rid, "code_sha256": target["code_sha256"], "target_bin": str(cpg), "pdg_dir": str(pdg), "reparsed_node_count": len(nodes), "reparsed_edge_count": len(edges)})
        if status != "joern_exported":
            missing.append(target)

    repaired = 0
    repair_root = output_root / "joern_repair"
    if missing:
        parse_tool, export_tool, output_flag = resolve_joern()
        def repair(target: dict[str, Any]) -> tuple[str, dict[str, Any]]:
            rid = target["record_id"]
            card = card_for(repair_root, rid)
            card.mkdir(parents=True, exist_ok=True)
            source, binary, pdg = card / "target.c", card / "target.bin", card / "pdg"
            source.write_text(target["code"], encoding="utf-8")
            for stale in (binary,):
                if stale.exists(): stale.unlink()
            if pdg.exists(): shutil.rmtree(pdg)
            try:
                parsed = subprocess.run(joern_command(parse_tool, [str(source), output_flag, str(binary)]), capture_output=True, text=True, timeout=timeout)
                if parsed.returncode != 0 or not binary.is_file():
                    return rid, {"error": ((parsed.stderr or "") + (parsed.stdout or ""))[-2000:] or "joern-parse produced no CPG"}
                exported = subprocess.run(joern_command(export_tool, ["--repr", "pdg", "--out", str(pdg), str(binary)]), capture_output=True, text=True, timeout=timeout)
                if exported.returncode != 0 or not pdg.is_dir():
                    return rid, {"error": ((exported.stderr or "") + (exported.stdout or ""))[-2000:] or "joern-export produced no PDG"}
                nodes, edges = parse_dot(pdg)
                return rid, {"nodes": nodes, "edges": edges, "binary": str(binary), "pdg": str(pdg)}
            except subprocess.TimeoutExpired as exc:
                return rid, {"error": f"Joern repair timed out after {timeout}s: {exc}"}
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            futures = [pool.submit(repair, row) for row in missing]
            for future in as_completed(futures):
                rid, result = future.result()
                if "error" in result:
                    graphs[rid]["repair_error"] = result["error"]
                    continue
                nodes, edges = result["nodes"], result["edges"]
                if nodes and edges:
                    graphs[rid].update({"graph_status": "joern_exported", "nodes": [f"{k}: {v}" for k, v in sorted(nodes.items())],
                        "node_labels": nodes, "edges": render_edges(edges), "edge_records": edges,
                        "node_count": len(nodes), "edge_count": len(edges), "artifact_origin": "fresh_joern_repair",
                        "source_cpg": result["binary"], "source_pdg_dir": result["pdg"]})
                    repaired += 1

    ordered_graphs = [graphs[row["record_id"]] for row in targets]
    verbs = []
    for graph in ordered_graphs:
        text, slice_nodes, slice_edges = graphverb(graph)
        verbs.append({"record_id": graph["record_id"], "code_sha256": graph["code_sha256"],
            "graph_status": graph["graph_status"], "graph_view": "verbalized_backward_sink_slice_v2",
            "graphverb": text, "slice_node_count": slice_nodes, "slice_edge_count": slice_edges})

    output_root.mkdir(parents=True, exist_ok=True)
    graphverb_root.mkdir(parents=True, exist_ok=True)
    write_jsonl(output_root / "graphs.jsonl", ordered_graphs)
    write_jsonl(output_root / "reused_cpg_index.jsonl", reuse_index)
    write_jsonl(graphverb_root / "graphverb.jsonl", verbs)
    status_counts = dict(Counter(row["graph_status"] for row in ordered_graphs))
    manifest = {"artifact_version": "reveal_cpg_graphverb_reparsed_v1", "dataset": "reveal", "split": "test",
        "target_source": str(target_path), "target_count": len(targets), "previous_graph_source": str(previous_graphs_path),
        "previous_cpg_root": str(previous_cpg_root), "join_key": ["record_id", "code_sha256"],
        "reused_dot_count": len(targets), "joern_repair_attempt_count": len(missing), "joern_repair_success_count": repaired,
        "joern_workers": workers, "status_counts": status_counts,
        "real_graphverb_count": sum(row["slice_node_count"] > 0 for row in verbs),
        "graph_claim_ready": all(row["graph_status"] == "joern_exported" for row in ordered_graphs),
        "outputs": {"graphs": str(output_root / "graphs.jsonl"), "graphverb": str(graphverb_root / "graphverb.jsonl"), "cpg_index": str(output_root / "reused_cpg_index.jsonl")}}
    write_json(output_root / "manifest.json", manifest)
    write_json(graphverb_root / "manifest.json", {**manifest, "artifact_type": "graphverb", "artifact_file": str(graphverb_root / "graphverb.jsonl")})
    return manifest
