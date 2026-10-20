"""Selective context repair. Source experiments are read-only; no API calls on import."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections import defaultdict
from types import SimpleNamespace
import gzip
import hashlib
import importlib.util
import json
import math
import os
import re
import threading
import time

HERE = Path(__file__).resolve().parent


def local_path(value):
    """Resolve historical Windows paths and separators on the running OS."""
    value = str(value).replace("\\", "/")
    if os.name != "nt" and re.match(r"^[A-Za-z]:/", value):
        value = "/mnt/" + value[0].lower() + value[2:]
    elif os.name == "nt":
        match = re.match(r"^/mnt/([A-Za-z])/(.*)$", value)
        if match:
            value = match[1].upper() + ":/" + match[2]
    return Path(value)


def read_json(path):
    return json.loads(local_path(path).read_text(encoding="utf-8-sig"))


def rows(path):
    path = local_path(path)
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8-sig") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def digest(value):
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(value.encode()).hexdigest()


def save_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf8")
    temp.replace(path)


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def settings(context_limit=None, workers=4):
    import yaml
    project = HERE.parent
    contract = yaml.safe_load((project / "STANDARD_FOR_ALL_INFERENCES/evaluation_contract.yaml").read_text(encoding="utf-8-sig"))
    provider = load_module(project / "Ablation_V2/Reproduced-Code-Based/fpt_provider.py", "selective_fpt_provider")
    fpt = provider.load_fpt_settings()
    identity = provider.fpt_identity(fpt) if fpt is not None else contract["backbone_llm"]
    cfg = {
        "identity": identity, "context_limit": int(context_limit or contract["prompt_context_policy"]["context_limit"]),
        "context_unit": "UTF-8 bytes (application budget, not model token window)",
        "graph_limit": {k: contract["prompt_context_policy"]["truncation_policy"][k] for k in ("graph_nodes_max", "graph_edges_max")},
        "inference": contract["inference_config"], "workers": int(workers),
        "threshold": 0.30, "output_root": str(HERE / "results"),
        "shared_cache_path": str(HERE.parent / "_selective_context_rerun/results/shared_success_cache.jsonl"),
    }
    if cfg["context_limit"] < 1 or cfg["workers"] < 1:
        raise ValueError("context_limit and workers must be positive")
    return cfg


def fit_prompt(parts, limit):
    """Keep historical template, demos, target/graph caps and truncation order."""
    effective = int(limit)
    for _ in range(100):
        target, graph, demos = parts["target"], parts["graph"], list(parts["demos"])
        def render():
            return (parts["prefix"] + "### TARGET CODE\n" + target
                    + "\n\n### GRAPH CONTEXT\n" + graph
                    + "\n\n### REFERENCE EXAMPLES\n"
                    + "\n\n".join(label + " example:\n" + code for label, code in zip(parts["labels"], demos))
                    + "\n\n### OUTPUT CONTRACT" + parts["tail"])
        prompt = render()
        while len(prompt) > effective and any(demos):
            i = max(range(len(demos)), key=lambda j: len(demos[j]))
            demos[i] = demos[i][:max(0, len(demos[i]) - (len(prompt) - effective))]
            prompt = render()
        if len(prompt) > effective:
            graph = graph[:max(0, len(graph) - (len(prompt) - effective))]
            prompt = render()
        if len(prompt) > effective:
            target = target[:max(0, len(target) - (len(prompt) - effective))]
            prompt = render()
        if len(prompt) > effective:
            raise ValueError("Budget cannot fit the fixed instruction/template")
        if not parts["byte_bound"] or len(prompt.encode()) <= limit:
            return prompt, {"context_limit": limit, "graph_chars_used": len(graph), "target_chars_used": len(target), "demo_chars_used": [len(d) for d in demos], "prompt_utf8_bytes": len(prompt.encode())}
        effective -= max(1, len(prompt.encode()) - limit)
    raise ValueError("UTF-8 fitter did not converge")


def result_dir(arm, cfg):
    # Separate every model/context/inference configuration to prevent stale reuse.
    signature = digest({k: cfg[k] for k in ("identity", "context_limit", "graph_limit", "inference", "threshold")})[:16]
    return local_path(cfg["output_root"]) / signature / arm["key"]


def prepared_prompts(arm, cfg):
    bundle = local_path(HERE / arm["bundle"])
    if hashlib.sha256(bundle.read_bytes()).hexdigest() != arm["bundle_sha256"]:
        raise ValueError("Prepared bundle changed: " + str(bundle))
    for row in rows(bundle):
        parts = row.pop("parts")
        prompt, truncation = fit_prompt(parts, cfg["context_limit"])
        # The new budget always uses the conservative UTF-8 bound.
        if len(prompt.encode()) > cfg["context_limit"]:
            parts["byte_bound"] = True
            prompt, truncation = fit_prompt(parts, cfg["context_limit"])
        lost = len(parts["target"]) + len(parts["graph"]) + sum(map(len, parts["demos"])) - truncation["target_chars_used"] - truncation["graph_chars_used"] - sum(truncation["demo_chars_used"])
        row.update(prompt=prompt, prompt_sha256=digest(prompt), prompt_truncation=truncation,
                   remaining_loss_fraction=lost / row["full_prompt_chars"])
        if cfg["context_limit"] <= row["old_context_limit"] or len(prompt) <= row["old_prompt_chars"]:
            raise ValueError(f"{row['record_id']}: new context did not restore content; increase CONTEXT_LIMIT")
        yield row


def request_key(prompt, cfg):
    return digest({"prompt_sha256": prompt["prompt_sha256"], "identity": cfg["identity"], "inference": cfg["inference"]})


def _good(row):
    return row.get("request_status") == "ok" and bool(row.get("raw_response")) and not row.get("request_error")


def _read_checkpoint(path):
    """Recover a killed final append; reject corruption anywhere else."""
    if not Path(path).is_file():
        return []
    data = Path(path).read_bytes()
    lines = data.splitlines(keepends=True)
    output, offset = [], 0
    for i, line in enumerate(lines):
        try:
            output.append(json.loads(line))
            offset += len(line)
        except (json.JSONDecodeError, UnicodeDecodeError):
            if i != len(lines) - 1 or line.endswith(b"\n"):
                raise
            with Path(path).open("r+b") as f:
                f.truncate(offset)
    if data and lines and not lines[-1].endswith(b"\n") and len(output) == len(lines):
        with Path(path).open("ab") as f:
            f.write(b"\n")
    return output


def run_arm(key, cfg):
    """One notebook inference cell calls this. Only selected records are sent."""
    manifest = read_json(HERE / "manifest.json")
    arm = next(a for a in manifest["arms"] if a["key"] == key)
    prompts = list(prepared_prompts(arm, cfg))  # Validate the whole cell before charging.
    out = result_dir(arm, cfg)
    out.mkdir(parents=True, exist_ok=True)
    save_json(out / "run_config.json", cfg)
    with gzip.open(out / "selected_prompts.jsonl.gz", "wt", encoding="utf8") as f:
        for p in prompts:
            # Persist the exact rendered prompt for the chosen runtime context.
            f.write(json.dumps({k: v for k, v in p.items() if not k.startswith("prepared_")}, ensure_ascii=False) + "\n")
    if not prompts:
        print(arm["title"], "— 0 mẫu vượt 30%; không gọi API.")
        return
    cache_path = local_path(cfg.get("shared_cache_path", str(Path(cfg["output_root"]) / "shared_success_cache.jsonl")))
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache = {r["request_key"]: r for r in _read_checkpoint(cache_path) if _good(r)}
    groups = defaultdict(list)
    for p in prompts:
        groups[request_key(p, cfg)].append(p)
    todo = [(k, ps[0]) for k, ps in groups.items() if k not in cache]
    print(f"{arm['title']}: chọn {len(prompts)}/{arm['cohort_n']}; API mới {len(todo)}; cache {len(groups)-len(todo)}", flush=True)
    provider = load_module(HERE.parent / "Ablation_V2/Reproduced-Code-Based/fpt_provider.py", "selective_fpt_live")
    fpt = provider.load_fpt_settings()
    live_identity = provider.fpt_identity(fpt) if fpt is not None else None
    if (live_identity is not None and live_identity != cfg["identity"]) or (live_identity is None and cfg["identity"].get("provider") == "FPT AI Factory"):
        raise RuntimeError("Provider/model changed since cell 1. Run cell 1 again.")
    if todo and fpt is not None and not fpt["api_key"]:
        raise RuntimeError("Điền FPT_API trong D:/JUNIOR/LabThayTho/.env")
    if todo and fpt is None and not all(os.environ.get(k) for k in ("VERTEX_PROJECT", "VERTEX_LOCATION")):
        raise RuntimeError("Set VERTEX_PROJECT and VERTEX_LOCATION for Vertex")
    inf = cfg["inference"]
    attempts = re.search(r"max_attempts=(\d+)", inf["retry_policy"])
    backoff = re.search(r"exponential_backoff=(\d+)s\.\.(\d+)s", inf["retry_policy"])
    if not attempts or not backoff:
        raise ValueError("Unsupported retry policy")
    local, clients, clients_lock = threading.local(), [], threading.Lock()
    def request(item):
        key_, p = item
        if not hasattr(local, "client"):
            if fpt is not None:
                local.client = provider.FPTClient(fpt)
                local.config = SimpleNamespace(temperature=inf["temperature"], seed=inf["seed"], max_output_tokens=inf["max_tokens"])
            else:
                from google import genai
                from google.genai import types
                local.client = genai.Client(vertexai=True, project=os.environ["VERTEX_PROJECT"], location=os.environ["VERTEX_LOCATION"])
                local.config = types.GenerateContentConfig(temperature=inf["temperature"], seed=inf["seed"], max_output_tokens=inf["max_tokens"])
            with clients_lock:
                clients.append(local.client)
        raw, error = "", None
        for attempt in range(1, int(attempts[1]) + 1):
            try:
                raw = local.client.models.generate_content(model=cfg["identity"]["model"], contents=p["prompt"], config=local.config).text or ""
                if not raw.strip():
                    raise RuntimeError("Empty LLM response")
                error = None
                break
            except Exception as exc:
                # Error details may contain URLs/keys; never persist the exception text.
                error = type(exc).__name__
                if attempt < int(attempts[1]):
                    time.sleep(min(int(backoff[2]), int(backoff[1]) * 2 ** (attempt - 1)))
        return {"request_key": key_, "prompt_sha256": p["prompt_sha256"], "model": cfg["identity"]["model"], "provider": cfg["identity"]["provider"], "raw_response": raw, "request_status": "ok" if error is None else "invalid_exhausted", "request_error": error, "attempts": attempt}
    results = {k: cache[k] for k in groups if k in cache}
    checkpoint = out / "requests.checkpoint.jsonl"
    # Recover arm checkpoint too, including requests persisted just before shared cache.
    for response in _read_checkpoint(checkpoint):
        if response.get("request_key") in groups and _good(response):
            results[response["request_key"]] = response
    todo = [(k, p) for k, p in todo if k not in results]
    try:
        if todo:
            with ThreadPoolExecutor(max_workers=cfg["workers"]) as pool, checkpoint.open("a", encoding="utf8") as ch, cache_path.open("a", encoding="utf8") as sh:
                futures = [pool.submit(request, item) for item in todo]
                for i, future in enumerate(as_completed(futures), 1):
                    response = future.result()
                    line = json.dumps(response, ensure_ascii=False) + "\n"
                    ch.write(line); ch.flush(); os.fsync(ch.fileno())
                    if _good(response):
                        sh.write(line); sh.flush(); os.fsync(sh.fileno())
                    results[response["request_key"]] = response
                    if i % 25 == 0 or i == len(todo):
                        print(f"  {i}/{len(todo)} API requests", flush=True)
    finally:
        for client in clients:
            client.close()
    response_path = out / "selected_responses.jsonl"
    with response_path.open("w", encoding="utf8") as f:
        for p in prompts:
            r = results[request_key(p, cfg)]
            f.write(json.dumps({**r, "record_id": p["record_id"], "old_prompt_sha256": p["old_prompt_sha256"], "old_loss_fraction": p["old_loss_fraction"], "remaining_loss_fraction": p["remaining_loss_fraction"]}, ensure_ascii=False) + "\n")
    failed = sum(not _good(r) for r in results.values())
    save_json(out / "completion.json", {"selected": len(prompts), "unique_requests": len(groups), "failed_requests": failed, "response_path": str(response_path)})
    print(f"Xong. Lỗi request: {failed}. Chạy cell benchmark ngay dưới. Kết quả: {out}")


def _prediction(row):
    if row.get("request_error") or row.get("request_status") not in (None, "ok"):
        return None
    lines = [s.strip() for s in str(row.get("raw_response", "")).splitlines() if s.strip()]
    return int(lines[-1]) if lines and lines[-1] in ("0", "1") else None


def metrics(cohort, responses, labels):
    tp = tn = fp = fn = invalid = missing = 0
    for rid in cohort:
        if rid not in labels:
            raise ValueError("Missing label: " + rid)
        row = responses.get(rid)
        if row is None:
            missing += 1
        pred = None if row is None else _prediction(row)
        if pred is None:
            invalid += 1
            continue
        y = labels[rid]
        tp += pred == 1 and y == 1
        tn += pred == 0 and y == 0
        fp += pred == 1 and y == 0
        fn += pred == 0 and y == 1
    def ratio(a, b):
        return a / b if b else None
    precision, recall, specificity = ratio(tp, tp + fp), ratio(tp, tp + fn), ratio(tn, tn + fp)
    denom = math.sqrt((tp + fp) * (tp + fn) * (tn + fp) * (tn + fn))
    return {"n": len(cohort), "valid": len(cohort) - invalid, "invalid": invalid, "missing": missing,
            "tp": tp, "tn": tn, "fp": fp, "fn": fn, "precision": precision, "recall": recall,
            "f1": ratio(2 * tp, 2 * tp + fp + fn), "mcc": ratio(tp * tn - fp * fn, denom),
            "balanced_accuracy": None if recall is None or specificity is None else (recall + specificity) / 2,
            "invalid_rate": ratio(invalid, len(cohort)), "predicted_positive_rate_valid": ratio(tp + fp, tp + tn + fp + fn)}


def benchmark_arm(key, cfg):
    arm = next(a for a in read_json(HERE / "manifest.json")["arms"] if a["key"] == key)
    out = result_dir(arm, cfg)
    baseline = list(rows(HERE / arm["baseline_bundle"]))
    cohort = {r["record_id"]: r for r in baseline}
    old = {r["record_id"]: r["response"] for r in baseline if r["response"] is not None}
    labels, hashes = {}, {}
    # Labels enter only this benchmark function, never selection or prompt rendering.
    for r in rows(arm["labels_path"]):
        labels[r["record_id"]] = int(r.get("sealed_label", r.get("label")))
        hashes[r["record_id"]] = r["code_sha256"]
    for rid, p in cohort.items():
        if hashes.get(rid) != p["code_sha256"]:
            raise ValueError("Label/code identity mismatch: " + rid)
    selected = {r["record_id"] for r in rows(HERE / arm["bundle"])}
    path = out / "selected_responses.jsonl"
    if selected and not path.is_file():
        raise RuntimeError("Chạy cell inference của nhánh này trước.")
    updated = {r["record_id"]: r for r in rows(path)} if path.is_file() else {}
    expected = {r["record_id"]: r for r in prepared_prompts(arm, cfg)}
    for rid, r in updated.items():
        if rid not in expected or r["prompt_sha256"] != expected[rid]["prompt_sha256"] or r["request_key"] != request_key(expected[rid], cfg):
            raise ValueError("Rerun response identity mismatch: " + rid)
    if set(updated) != selected:
        raise ValueError("Rerun output does not cover exactly the selected IDs")
    # Replace even failed new responses: never silently mask failures with old outputs.
    merged = {**old, **updated}
    old_models = sorted({r.get("model") or "unknown" for r in old.values()})
    report = {
        "arm": arm["title"], "scope": arm["benchmark_scope"], "selected_n": len(selected),
        "old_models": old_models, "new_model": cfg["identity"]["model"],
        "mixed_models": bool(selected) and any(m != cfg["identity"]["model"] for m in old_models),
        "budget_scope": "partial repair: unselected samples retain original context/results",
        "before_full_cohort": metrics(cohort, old, labels), "after_full_cohort": metrics(cohort, merged, labels),
        "before_selected": metrics(selected, old, labels), "after_selected": metrics(selected, updated, labels),
    }
    save_json(out / "benchmark.json", report)
    out.mkdir(parents=True, exist_ok=True)
    with (out / "merged_responses.jsonl").open("w", encoding="utf8") as f:
        for rid in cohort:
            f.write(json.dumps({"record_id": rid, **merged.get(rid, {"raw_response": "", "request_status": "missing"})}, ensure_ascii=False) + "\n")
    # Explicitly reread the persisted benchmark, so the cell works after kernel restart.
    report = read_json(out / "benchmark.json")
    print(arm["title"], "—", arm["benchmark_scope"])
    for name in ("before_full_cohort", "after_full_cohort", "before_selected", "after_selected"):
        print(name, json.dumps(report[name], ensure_ascii=False))
    if report["mixed_models"]:
        print("Kết quả ghép dùng nhiều model; không phải benchmark thuần của model mới.")
    print("Đã đọc:", out / "benchmark.json")
    return report
