"""Export a CPG per patch side with Joern; never silently emit a blank graph.

Joern CLI syntax differs slightly between releases. This wrapper records exact
commands and stderr so a failed export remains visible in the manifest.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[2] / "_shared"))
from delta_common import read_jsonl  # noqa: E402


def run_command(
    command: list[str], timeout_seconds: int
) -> tuple[subprocess.CompletedProcess[str] | None, str | None]:
    """Run Joern on Windows and record launch failures as data, not a crash."""
    executable = Path(command[0])
    if os.name == "nt" and executable.suffix.casefold() in {".bat", ".cmd"}:
        command = [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/s", "/c", subprocess.list2cmdline(command)]
    try:
        return subprocess.run(
            command, text=True, capture_output=True, check=False, timeout=timeout_seconds
        ), None
    except subprocess.TimeoutExpired as exc:
        stderr = exc.stderr if isinstance(exc.stderr, str) else ""
        return None, f"timed out after {timeout_seconds}s; {stderr[-1000:]}"
    except OSError as exc:
        return None, repr(exc)


def configured_joern_home() -> Path | None:
    """Resolve the project-wide .env first, then fall back to the shell."""
    value = None
    env_file = HERE.parents[4] / ".env"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            match = re.match(r"^\s*(?:export\s+)?JOERN_HOME\s*=\s*(.*?)\s*$", line)
            if match:
                value = match.group(1).strip().strip("'").strip('"')
                break
    if not value:
        value = os.environ.get("JOERN_HOME")
    return Path(value).expanduser() if value else None


def find_executable(joern_home: Path, name: str) -> Path:
    """Support the direct and nested Joern bundle layouts used by GRACE."""
    suffixes = (".bat", ".cmd", ".exe", "") if os.name == "nt" else ("", ".sh")
    roots = (
        joern_home,
        joern_home / "joern-cli",
        joern_home / "joern" / "joern" / "joern",
    )
    for root in roots:
        for suffix in suffixes:
            candidate = root / f"{name}{suffix}"
            if candidate.is_file():
                return candidate
    if joern_home.is_dir():
        for suffix in suffixes:
            candidate = next(joern_home.rglob(f"{name}{suffix}"), None)
            if candidate is not None and candidate.is_file():
                return candidate
    return joern_home / name


def completed_card_ids(manifest: Path) -> set[str]:
    """Read durable JSONL checkpoints; discard only a truncated final record."""
    if not manifest.is_file():
        return set()
    completed: set[str] = set()
    for line_number, line in enumerate(manifest.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            print(f"warning: ignoring malformed checkpoint line {line_number} in {manifest}", flush=True)
            continue
        if isinstance(row.get("card_id"), str):
            completed.add(row["card_id"])
    return completed


def nonempty_line_count(path: Path) -> int:
    with path.open(encoding="utf-8") as handle:
        return sum(1 for line in handle if line.strip())


def process_card(
    card: dict,
    parse_bin: Path,
    export_bin: Path,
    output_dir: Path,
    timeout_seconds: int,
) -> dict:
    """Export before/after PDGs for one card; all failures become manifest data."""
    started = time.monotonic()
    card_dir = output_dir / card["card_id"].replace(":", "_")
    card_dir.mkdir(exist_ok=True)
    sides = {}
    for side in ("before", "after"):
        with tempfile.TemporaryDirectory(prefix="delta-grace-") as temp:
            source_root = Path(temp) / "input"
            source_root.mkdir()
            source = source_root / "function.c"
            source.write_text(card[side], encoding="utf-8")
            cpg = card_dir / f"{side}.bin"
            graph_dir = card_dir / side
            parse_cmd = [str(parse_bin), str(source_root), "--output", str(cpg)]
            parse_run, parse_launch_error = run_command(parse_cmd, timeout_seconds)
            export_cmd = [str(export_bin), "--repr", "pdg", "--out", str(graph_dir), str(cpg)]
            export_run, export_launch_error = (
                run_command(export_cmd, timeout_seconds)
                if parse_run is not None and parse_run.returncode == 0
                else (None, None)
            )
            exported_dot_count = len(list(graph_dir.rglob("*.dot"))) if graph_dir.exists() else 0
            sides[side] = {
                "parse_command": parse_cmd,
                "parse_returncode": None if parse_run is None else parse_run.returncode,
                "parse_stderr": "" if parse_run is None else parse_run.stderr[-2000:],
                "parse_launch_error": parse_launch_error,
                "export_command": export_cmd,
                "export_returncode": None if export_run is None else export_run.returncode,
                "export_stderr": "" if export_run is None else export_run.stderr[-2000:],
                "export_launch_error": export_launch_error,
                "cpg_exists": cpg.exists(),
                "export_exists": graph_dir.exists(),
                "exported_dot_count": exported_dot_count,
            }
    status = (
        "joern_exported"
        if all(item["export_returncode"] == 0 and item["exported_dot_count"] > 0 for item in sides.values())
        else "joern_failed_or_empty"
    )
    return {
        "card_id": card["card_id"],
        "graph_status": status,
        "sides": sides,
        "duration_seconds": round(time.monotonic() - started, 3),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cards", type=Path, default=HERE.parents[1] / "output" / "patch_evidence_cards.jsonl")
    parser.add_argument("--output-dir", type=Path, default=HERE.parents[1] / "output" / "cpg")
    parser.add_argument(
        "--joern-home",
        type=Path,
        default=None,
        help="Override JOERN_HOME from Graduation-Project/.env",
    )
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--workers", type=int, default=2, help="Concurrent Joern cards; keep low to protect WSL RAM")
    parser.add_argument("--timeout-seconds", type=int, default=120, help="Per joern-parse/export command timeout")
    parser.add_argument("--progress-every", type=int, default=10, help="Print a checkpoint every N completed cards")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        raise SystemExit("--limit must be positive")
    if args.workers < 1:
        raise SystemExit("--workers must be positive")
    if args.timeout_seconds < 1:
        raise SystemExit("--timeout-seconds must be positive")
    if args.progress_every < 1:
        raise SystemExit("--progress-every must be positive")
    joern_home = args.joern_home or configured_joern_home()
    if joern_home is None:
        raise SystemExit(
            "JOERN_HOME is not configured. Set it in Graduation-Project/.env, "
            "export it in the shell, or pass --joern-home."
        )

    parse_bin, export_bin = find_executable(joern_home, "joern-parse"), find_executable(joern_home, "joern-export")
    if not parse_bin.exists() or not export_bin.exists():
        raise SystemExit(
            "Missing joern-parse and/or joern-export under "
            f"JOERN_HOME={joern_home}. The supported layouts are "
            "JOERN_HOME/{tool}, JOERN_HOME/joern-cli/{tool}, or a nested "
            "Linux Joern bundle. A Windows path like D:\\tools\\joern is "
            "not a valid WSL path."
        )
    args.output_dir.mkdir(parents=True, exist_ok=True)
    manifest = args.output_dir / "cpg_export_manifest.jsonl"
    already_completed = completed_card_ids(manifest)
    total_cards = nonempty_line_count(args.cards)
    pending_cards = (
        card for card in read_jsonl(args.cards) if card["card_id"] not in already_completed
    )
    print(
        f"Joern export: {len(already_completed)}/{total_cards} checkpointed; "
        f"workers={args.workers}, timeout={args.timeout_seconds}s.",
        flush=True,
    )

    submitted = 0
    completed_now = 0
    started = time.monotonic()
    futures: dict[Future, dict] = {}
    executor = ThreadPoolExecutor(max_workers=args.workers, thread_name_prefix="delta-joern")

    def submit_until_full() -> None:
        nonlocal submitted
        while len(futures) < args.workers * 2:
            if args.limit is not None and submitted >= args.limit:
                return
            try:
                card = next(pending_cards)
            except StopIteration:
                return
            future = executor.submit(
                process_card,
                card,
                parse_bin,
                export_bin,
                args.output_dir,
                args.timeout_seconds,
            )
            futures[future] = card
            submitted += 1

    def report_progress(final: bool = False) -> None:
        done = len(already_completed) + completed_now
        elapsed = max(time.monotonic() - started, 0.001)
        rate = completed_now / elapsed
        suffix = " complete" if final else ""
        print(
            f"Joern progress: {done}/{total_cards} cards; "
            f"{rate:.3f} new cards/s; active={len(futures)}{suffix}",
            flush=True,
        )

    try:
        with manifest.open("a", encoding="utf-8", newline="\n") as handle:
            submit_until_full()
            while futures:
                done_futures, _ = wait(futures, return_when=FIRST_COMPLETED)
                for future in done_futures:
                    card = futures.pop(future)
                    try:
                        result = future.result()
                    except Exception as exc:  # Preserve a worker failure as an auditable record.
                        result = {
                            "card_id": card["card_id"],
                            "graph_status": "joern_worker_exception",
                            "worker_error": repr(exc),
                        }
                    handle.write(json.dumps(result, ensure_ascii=False, sort_keys=True) + "\n")
                    handle.flush()
                    os.fsync(handle.fileno())
                    completed_now += 1
                    if completed_now % args.progress_every == 0:
                        report_progress()
                submit_until_full()
    except KeyboardInterrupt:
        executor.shutdown(wait=False, cancel_futures=True)
        print(
            f"Interrupted after checkpointing {completed_now} new cards. "
            "Re-run the same command to resume.",
            flush=True,
        )
        return
    else:
        executor.shutdown(wait=True)
        report_progress(final=True)


if __name__ == "__main__":
    main()
