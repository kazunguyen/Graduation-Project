"""Build selected prompt bundles and notebook locally; never call an LLM."""
from pathlib import Path
from collections import defaultdict
import ast
import gzip
import hashlib
import json
import re
import statistics
import sys

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
AUDIT = PROJECT.parent / "tmp/context-truncation-audit-2026-10-19"
sys.path.insert(0, str(HERE))
import runtime as rt


def reconstruction_module():
    """Copy only the read-only reconstruction portion, not audit's output loop."""
    source = (AUDIT / "audit_context.py").read_text(encoding="utf-8-sig")
    prefix = source.split("\ndef response_map(run):", 1)[0]
    # Freeze provenance while leaving the original audit entirely untouched.
    prefix = prefix.replace("OUT=Path(__file__).resolve().parent", "OUT=Path(" + repr(str(AUDIT)) + ")")
    path = HERE / "reconstruct.py"
    path.write_text(prefix, encoding="utf8")
    return rt.load_module(path, "selective_reconstruct")


def version_rank(summary):
    match = re.search(r"_v(\d+)$", summary["version"])
    return int(match[1]) if match else 1


def choose_runs(summaries):
    grouped, chosen, superseded = defaultdict(list), [], []
    for s in summaries:
        if s["family"] in ("Ablation_V2", "Reproduced-Code-Based", "Reproduced-Paper-Based"):
            grouped[(s["family"], s["dataset"], s["arm"])].append(s)
        else:
            # Hashed H1/H3 runs can represent distinct heads or cascade roles.
            # Keep each observed configuration; shared response cache deduplicates API work.
            chosen.append(s)
    for group in grouped.values():
        ordered = sorted(group, key=version_rank, reverse=True)
        chosen.append(ordered[0])
        superseded.extend(ordered[1:])
    return chosen, superseded


def parts_for(row, audit_row, recon, feature_index):
    graph, _, method = recon.graph_before(row, feature_index)
    if graph is None or recon.rendered_graph(row) != graph[:row["prompt_truncation"]["graph_chars_used"]]:
        raise ValueError("Cannot verify original graph: " + row["record_id"] + " " + method)
    if recon.code_hashes.get(row["record_id"]) != row["code_sha256"]:
        raise ValueError("Target hash mismatch: " + row["record_id"])
    if "selected_demos" in row:
        demos = [d.get("code", "")[:1500] for d in row["selected_demos"]]
    else:
        demos = [recon.demo_prefixes[rid] for rid in row.get("selected_demo_ids", [])]
        for rid, expected in zip(row.get("selected_demo_ids", []), row.get("selected_demo_code_sha256", [])):
            if recon.code_hashes[rid] != expected:
                raise ValueError("Demo hash mismatch: " + rid)
    prefix, rest = row["prompt"].split("### TARGET CODE\n", 1)
    reference = rest.split("\n\n### REFERENCE EXAMPLES\n", 1)[1]
    refs, tail = reference.rsplit("\n\n### OUTPUT CONTRACT", 1)
    labels = re.findall(r"(?m)^(Vulnerable|Non-vulnerable) example:", refs)
    if len(labels) != len(demos):
        raise ValueError("Demo count mismatch")
    parts = {"prefix": prefix, "target": recon.target_prefixes[row["record_id"]], "graph": graph,
             "labels": labels, "demos": demos, "tail": tail,
             "byte_bound": "effective_character_budget" in row["prompt_truncation"]}
    replay, _ = rt.fit_prompt(parts, row["prompt_truncation"]["context_limit"])
    if replay != row["prompt"] or rt.digest(replay) != row["prompt_sha256"]:
        raise ValueError("Old prompt replay mismatch: " + row["record_id"])
    return parts


def compact_response(r):
    return {k: r.get(k) for k in ("raw_response", "request_status", "request_error", "model", "prompt_sha256")}


def prepare():
    summaries = rt.read_json(AUDIT / "run_summary.json")
    chosen, superseded = choose_runs(summaries)
    wanted = {s["run"]: s for s in chosen}
    details = defaultdict(dict)
    for r in rt.rows(AUDIT / "per_prompt.jsonl"):
        if r["run"] in wanted:
            details[r["run"]][r["record_id"]] = r
    recon = reconstruction_module()
    cfg = rt.settings()
    bundles = HERE / "bundles"
    bundles.mkdir(exist_ok=True)
    arms = []
    for i, summary in enumerate(chosen, 1):
        source = Path(summary["prompts_path"])
        actual_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        if actual_hash != summary["prompt_file_sha256"]:
            raise ValueError("Historical prompts changed since audit: " + str(source))
        run = Path(summary["run"])
        title = " / ".join([summary["family"], summary["dataset"], summary.get("split") or ("validation" if "validation" in run.parts else "test"), summary["arm"], summary["version"]])
        key = re.sub(r"[^a-zA-Z0-9_-]+", "_", title) + "_" + rt.digest(str(run))[:8]
        # Prefer final responses, then apply durable checkpoint progress if present.
        response_files = [run / "raw_responses.jsonl", run / "inference/raw_responses.jsonl", run / "raw_responses.checkpoint.jsonl", run / "inference/raw_responses.checkpoint.jsonl"]
        responses = defaultdict(list)
        for p in response_files:
            if p.is_file():
                for r in rt.rows(p):
                    responses[r["record_id"]].append(r)
        feature_path = run / "graph_feature_index.jsonl"
        if not feature_path.is_file() and summary["family"] == "Ablation_V2":
            feature_path = PROJECT / "Ablation_V2/Reproduced-Code-Based" / summary["dataset"] / "test/graph_feature_index.jsonl"
        features = {r["code_sha256"]: r for r in rt.rows(feature_path)} if feature_path.is_file() else {}
        selected_path = bundles / (key + ".selected.jsonl.gz")
        baseline_path = bundles / (key + ".baseline.jsonl.gz")
        losses, all_losses, total, restored = [], [], 0, 0
        split = None
        with gzip.open(selected_path, "wt", encoding="utf8", compresslevel=6) as selected, gzip.open(baseline_path, "wt", encoding="utf8", compresslevel=6) as baseline:
            for row in rt.rows(source):
                total += 1
                split = row["split"]
                a = details[summary["run"]][row["record_id"]]
                if row["prompt_sha256"] != a["prompt_sha256"]:
                    raise ValueError("Audit row identity mismatch")
                matches = [r for r in responses[row["record_id"]] if r.get("prompt_sha256") == row["prompt_sha256"]]
                response = next((r for r in reversed(matches) if rt._good(r)), matches[-1] if matches else None)
                baseline.write(json.dumps({"record_id": row["record_id"], "code_sha256": row["code_sha256"], "prompt_sha256": row["prompt_sha256"], "response": compact_response(response) if response is not None else None}, ensure_ascii=False) + "\n")
                lost_fields = [a["graph_lost_chars"], a["demo_lost_chars"], a["target_context_lost_chars"]]
                if any(v is None for v in lost_fields):
                    raise ValueError("Unmeasured prompt component: " + row["record_id"])
                lost = sum(lost_fields)
                full_chars = len(row["prompt"]) + lost
                fraction = lost / full_chars
                all_losses.append(fraction)
                if fraction <= .30:
                    continue
                parts = parts_for(row, a, recon, features)
                newparts = {**parts, "byte_bound": True}
                newprompt, truncation = rt.fit_prompt(newparts, cfg["context_limit"])
                record = {"record_id": row["record_id"], "code_sha256": row["code_sha256"],
                          "old_prompt_sha256": row["prompt_sha256"], "old_context_limit": row["prompt_truncation"]["context_limit"],
                          "old_prompt_chars": len(row["prompt"]), "full_prompt_chars": full_chars, "old_lost_chars": lost,
                          "old_loss_fraction": fraction, "old_graph_loss_fraction": a["graph_lost_chars"] / a["graph_before_chars"] if a["graph_before_chars"] else 0,
                          "prepared_context_limit": cfg["context_limit"], "prepared_prompt": newprompt, "prepared_prompt_sha256": rt.digest(newprompt),
                          "prepared_prompt_truncation": truncation, "parts": newparts,
                          "selected_demo_ids": row.get("selected_demo_ids", [d.get("record_id") for d in row.get("selected_demos", [])]),
                          "graph_view": row.get("graph_view", "raw_whole_cpg_contract_cap")}
                if len(newprompt) <= len(row["prompt"]):
                    raise ValueError("Selected prompt gains no content at the configured new budget")
                selected.write(json.dumps(record, ensure_ascii=False) + "\n")
                losses.append(fraction)
                restored += len(newprompt) - len(row["prompt"])
        scope = "LLM prompt cohort / " + str(split)
        if "BenchmarkEnsemble" in summary["family"]:
            scope += " — LLM expert only; not final ensemble benchmark"
        elif "CalibratedCascade" in summary["family"]:
            scope += " — this expert cohort only; skip/direct routes unchanged"
        arms.append({"key": key, "title": title, "family": summary["family"], "dataset": summary["dataset"], "arm": summary["arm"], "version": summary["version"],
                     "split": split, "source_run": str(run), "source_prompts": str(source), "source_prompt_file_sha256": actual_hash,
                     "cohort_n": total, "selected_n": len(losses), "selected_pct": 100 * len(losses) / total,
                     "mean_loss_selected": statistics.fmean(losses) if losses else 0, "mean_loss_all": statistics.fmean(all_losses),
                     "restored_chars_at_default_context": restored,
                     "bundle": str(selected_path.relative_to(HERE)), "bundle_sha256": hashlib.sha256(selected_path.read_bytes()).hexdigest(),
                     "baseline_bundle": str(baseline_path.relative_to(HERE)),
                     "labels_path": str(recon.D / "GRACE-H1-SecurityProjection/data" / summary["dataset"] / (split + ".jsonl")),
                     "benchmark_scope": scope})
        print(f"{i}/{len(chosen)} {title}: {len(losses)}/{total} selected", flush=True)
    # Most severe mean loss first; then more affected records, then stable title.
    arms.sort(key=lambda a: (-a["mean_loss_selected"], -a["selected_n"], a["title"]))
    manifest = {"schema": "selective_context_repair_v1", "threshold": .30,
                "selection_formula": "(graph_lost_chars + demo_lost_chars + target_context_lost_chars) / (old_prompt_chars + those_lost_chars) > 0.30",
                "units": "Unicode characters; context fitter enforces UTF-8 bytes; excludes pre-existing 3000/1500 char code caps and graph node/edge caps",
                "sort": "mean lost fraction among selected descending, then selected count descending",
                "version_policy": "latest audited test version for Ablation/Reproduced; every distinct observed hashed H1/H3 configuration retained",
                "default_context_limit": cfg["context_limit"], "graph_limit": cfg["graph_limit"], "arms": arms,
                "superseded_runs": [s["run"] for s in superseded],
                "no_historical_prompts": rt.read_json(AUDIT / "coverage.json"), "audit_source": str(AUDIT)}
    rt.save_json(HERE / "manifest.json", manifest)
    make_notebook(manifest)
    rt.save_json(HERE / "preparation_summary.json", {"arms": len(arms), "arms_with_selected_samples": sum(a["selected_n"] > 0 for a in arms), "selected_samples": sum(a["selected_n"] for a in arms), "cohort_samples": sum(a["cohort_n"] for a in arms), "api_calls_during_preparation": 0})


def make_notebook(manifest):
    import nbformat as nbf
    nb = nbf.v4.new_notebook()
    # Cell 1 is executable configuration, as requested.
    setup = '''from pathlib import Path
import importlib.util, json, os

# Đọc .env: tồn tại -> FPT; không tồn tại -> Vertex như pipeline cũ.
# Để None để đọc context từ contract. Có thể thay bằng số lớn hơn, ví dụ 48000.
CONTEXT_LIMIT = None
INFERENCE_WORKERS = 4
PROJECT_ROOT = Path("C:/MY-FILES/LAB-THAY-THO/Graduation-Project" if os.name == "nt"
                    else "/mnt/c/MY-FILES/LAB-THAY-THO/Graduation-Project")
HELPER_ROOT = PROJECT_ROOT / "_selective_context_rerun"
# Nạp đúng file helper, kể cả khi kernel đã import module khác tên runtime.
runtime_path = (HELPER_ROOT / "runtime.py").resolve(strict=True)
runtime_spec = importlib.util.spec_from_file_location("selective_context_rerun_runtime", runtime_path)
rerun = importlib.util.module_from_spec(runtime_spec)
runtime_spec.loader.exec_module(rerun)
CFG = rerun.settings(context_limit=CONTEXT_LIMIT, workers=INFERENCE_WORKERS)
MANIFEST = rerun.read_json(HELPER_ROOT / "manifest.json")
print(json.dumps({"model": CFG["identity"]["model"], "provider": CFG["identity"]["provider"],
                  "context_limit": CFG["context_limit"], "context_unit": CFG["context_unit"],
                  "graph_limit": CFG["graph_limit"], "threshold": ">30% của toàn prompt",
                  "generation": CFG["inference"], "workers": CFG["workers"]}, ensure_ascii=False, indent=2))
print("Graph giữ nguyên renderer/cap lịch sử của từng nhánh; context lớn hơn khôi phục phần bị cắt.")
print("Nhánh | mẫu chạy lại/tổng | trung bình prompt bị mất trong nhóm được chọn")
for arm in MANIFEST["arms"]:
    print(f"{arm['title']} | {arm['selected_n']}/{arm['cohort_n']} | {arm['mean_loss_selected']:.1%}")
'''
    nb.cells = [nbf.v4.new_code_cell(setup), nbf.v4.new_markdown_cell(
        "# Chạy lại các mẫu mất trên 30% prompt\n"
        "Prompt đã chuẩn bị trong `_selective_context_rerun/bundles/`. Giữ instruction, demo, code và cách dựng graph của đúng run cũ; chỉ nới context. "
        "Ngưỡng tính trên **toàn prompt** (target + graph + demo bị mất do context), không phải riêng graph và không tính các cap cố định trước context. "
        "Mỗi nhánh/dataset/run có **một cell inference, ngay sau là một cell benchmark**. Xếp theo tỷ lệ mất trung bình của các mẫu được chọn, giảm dần.\n\n"
        "Chỉ chạy cell của nhánh muốn sửa; các cell độc lập sau cell 1. Có checkpoint và cache chung theo model + prompt + cấu hình để chạy tiếp và tránh gọi trùng. "
        "Kết quả cũ được giữ nguyên; benchmark ghép kết quả mới của mẫu được chọn với kết quả cũ của mẫu còn lại, đồng thời in trước/sau trên cùng subset. "
        "Đổi model sẽ được ghi rõ là kết quả ghép nhiều model. Benchmark H3 là cohort LLM expert tương ứng, chưa phải ensemble/cascade cuối cùng.\n\n"
        "Cần Python có `pyyaml`; Vertex cần thêm `google-genai` và credentials như pipeline cũ. FPT dùng thư viện chuẩn. "
        "Không tự gọi API khi tạo notebook hoặc chạy cell 1."
    )]
    for rank, arm in enumerate(manifest["arms"], 1):
        comment = f"# {rank}. {arm['title']}\n# Chọn {arm['selected_n']}/{arm['cohort_n']} mẫu; mất trung bình {arm['mean_loss_selected']:.1%}.\n"
        nb.cells.append(nbf.v4.new_code_cell(comment + f"rerun.run_arm({arm['key']!r}, CFG)"))
        nb.cells.append(nbf.v4.new_code_cell("# Đọc lại benchmark nhánh vừa inference: toàn cohort và subset trước/sau.\n" + f"benchmark = rerun.benchmark_arm({arm['key']!r}, CFG)"))
    nb.cells.append(nbf.v4.new_markdown_cell(
        "## Nhánh không có prompt lịch sử\n"
        "H2 cả 7 nhánh; H1 v2 Devign chưa có run được audit; H3 các route skip/direct không gọi LLM; "
        "H3 chưa có test expert được audit: không có mẫu lịch sử để lọc/chạy lại. "
        "Các thư mục test cũ của Ablation/Reproduced được thay bằng phiên bản test mới nhất đã audit, tránh chạy trùng. "
        "Các cấu hình H1/H3 khác nhau vẫn có cell riêng; cache chung tự tiết kiệm các request trùng."
    ))
    nb.metadata = {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}, "language_info": {"name": "python", "version": "3.11"}}
    nbf.validate(nb)
    nbf.write(nb, PROJECT / "Selective_Context_Rerun.ipynb")


if __name__ == "__main__":
    prepare()
