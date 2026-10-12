#!/usr/bin/env python3
"""Run the registered enum-output ablation on an existing, frozen prompt JSONL.

This changes only response formatting. Prompt text and shared contract inference
values (including max_output_tokens=256) are read/validated and left unchanged.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from pathlib import Path
from typing import Any


HERE = Path(__file__).resolve()
GRADUATION_ROOT = HERE.parents[2]
V3_SHARED = GRADUATION_ROOT / "GRACE_V3_EnhancedV1_Contracted" / "[src]" / "_shared"
DELTA_SHARED = GRADUATION_ROOT / "Grace-with-filters-v2" / "[src]" / "_shared"
sys.path.insert(0, str(V3_SHARED))
sys.path.insert(0, str(DELTA_SHARED))

from checkpointing import JsonlCheckpoint, file_sha256, stage_fingerprint  # noqa: E402
from contract_runtime import SHARED_CONTRACT, provenance, run_config  # noqa: E402
from delta_common import read_jsonl, write_json  # noqa: E402


API_TRANSPORT = "vertex_openai_compatible_chat_completions_v1"
OUTPUT_CONTRACT = "prompt_contract_exact_last_line_binary_v1"


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", errors="replace")).hexdigest()


def load_prompts(path: Path, dataset: str, split: str, limit: int | None) -> list[dict[str, Any]]:
    prompts = list(read_jsonl(path))
    if limit is not None:
        if limit <= 0:
            raise ValueError("--limit must be a positive integer")
        prompts = prompts[:limit]
    if not prompts:
        raise ValueError(f"No prompt rows found in {path}")
    seen: set[str] = set()
    for index, row in enumerate(prompts, start=1):
        record_id = row.get("record_id")
        prompt_text = row.get("prompt")
        if not record_id or not isinstance(prompt_text, str) or not prompt_text:
            raise ValueError(f"Prompt row {index} must contain record_id and non-empty prompt")
        if record_id in seen:
            raise ValueError(f"Duplicate record_id in prompts: {record_id}")
        seen.add(record_id)
        if row.get("dataset") != dataset or row.get("split") != split:
            raise ValueError(
                f"Prompt {record_id} is for {row.get('dataset')}/{row.get('split')}, "
                f"not requested {dataset}/{split}"
            )
        if "sealed_label" in row or "groundtruth" in row:
            raise ValueError(f"Target label leaked into prompt artifact for {record_id}")
        expected_hash = row.get("prompt_sha256")
        if not expected_hash:
            raise ValueError(f"Prompt artifact has no prompt_sha256 for {record_id}")
        if expected_hash != sha256_text(prompt_text):
            raise ValueError(f"Prompt hash mismatch for {record_id}; refusing changed prompt text")
    return prompts


def vertex_openai_base_url(location: str) -> str:
    """Vertex MaaS OpenAI-compatible endpoint for the selected location."""
    host = "aiplatform.googleapis.com" if location == "global" else f"{location}-aiplatform.googleapis.com"
    return f"https://{host}/v1"


def openai_model_name(contract_model: str) -> str:
    """Translate contract publisher path to the Vertex MaaS OpenAI model ID."""
    match = re.fullmatch(r"publishers/([^/]+)/models/(.+)", contract_model)
    if not match:
        raise ValueError(
            f"Expected a Vertex publisher model path 'publishers/<publisher>/models/<id>', got {contract_model!r}"
        )
    publisher, model_id = match.groups()
    return f"{publisher}/{model_id}"


def openai_response_fields(payload: dict[str, Any]) -> tuple[str, str | None, dict[str, Any] | None, dict[str, Any]]:
    """Extract completion text and trace metadata from Vertex Chat Completions."""
    choices = payload.get("choices") or []
    choice = choices[0] if choices else {}
    message = choice.get("message") or {}
    content = message.get("content")
    text = content if isinstance(content, str) else ""
    finish_reason = choice.get("finish_reason")
    usage = payload.get("usage")
    usage_metadata = None
    if isinstance(usage, dict):
        usage_metadata = {
            key: usage[key]
            for key in ("prompt_tokens", "completion_tokens", "total_tokens")
            if usage.get(key) is not None
        } or None
    diagnostics = {
        "candidate_count": len(choices),
        "choices": [
            {
                "finish_reason": item.get("finish_reason"),
                "has_text": isinstance((item.get("message") or {}).get("content"), str)
                and bool((item.get("message") or {}).get("content", "").strip()),
                "text_chars": len((item.get("message") or {}).get("content") or ""),
            }
            for item in choices
        ],
        "response_id": payload.get("id"),
        "model": payload.get("model"),
    }
    return text, finish_reason, usage_metadata, diagnostics


def run(args: argparse.Namespace) -> None:
    runtime = run_config(args.dataset, args.split)
    llm = runtime["backbone_llm"]
    inference = runtime["inference_config"]
    if int(inference["max_tokens"]) != 256:
        raise ValueError(
            "This registered ablation is frozen to max_tokens=256; "
            "the shared contract currently specifies a different value. "
            "Create a separately registered token-budget factor instead."
        )
    prompts = load_prompts(args.prompts, args.dataset, args.split, args.limit)

    retry_policy = str(inference["retry_policy"])
    attempts_match = re.search(r"max_attempts=(\d+)", retry_policy)
    delays_match = re.search(r"exponential_backoff=(\d+)s\.\.(\d+)s", retry_policy)
    if not attempts_match or not delays_match:
        raise ValueError(f"Unsupported retry policy in shared contract: {retry_policy}")
    max_attempts = int(attempts_match.group(1))
    initial_delay, max_delay = int(delays_match.group(1)), int(delays_match.group(2))
    effective_max_attempts = 1 if args.single_attempt else max_attempts
    effective_retry_policy = "single_attempt_diagnostic" if args.single_attempt else retry_policy

    import google.auth
    from google.auth.transport.requests import AuthorizedSession

    credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    session = AuthorizedSession(credentials)
    endpoint = (
        f"{vertex_openai_base_url(args.location)}/projects/{args.project}"
        f"/locations/{args.location}/endpoints/openapi/chat/completions"
    )
    api_model = openai_model_name(str(llm["model"]))

    settings = {
        "dataset": args.dataset,
        "split": args.split,
        "project": args.project,
        "location": args.location,
        "api_transport": API_TRANSPORT,
        "api_endpoint": endpoint,
        "api_model": api_model,
        "model": llm["model"],
        "provider": llm["provider"],
        "generation_from_shared_contract": {
            "temperature": inference["temperature"],
            "seed": inference["seed"],
            "max_tokens": inference["max_tokens"],
        },
        "registered_output_format_override": {
            "mode": "prompt_only_enum; no Gemini-only response_mime_type/response_schema sent",
            "output_contract": OUTPUT_CONTRACT,
            "prompt_modified": False,
            "max_tokens_override": False,
        },
        "retry_policy": retry_policy,
        "effective_retry_policy": effective_retry_policy,
        "single_attempt_diagnostic": args.single_attempt,
        "limit": args.limit,
        "contract_provenance": provenance(),
    }
    fingerprint, material = stage_fingerprint(
        "enum_raw_responses",
        settings,
        [args.prompts.resolve(), SHARED_CONTRACT, HERE],
        HERE,
    )
    checkpoint = JsonlCheckpoint(args.output, "enum_raw_responses", fingerprint, material)
    print(
        f"enum inference checkpoint: resuming {len(checkpoint.rows)} records; "
        f"file={checkpoint.path}",
        flush=True,
    )
    print(
        f"Vertex MaaS model={api_model}; max_tokens={inference['max_tokens']}; "
        f"transport={API_TRANSPORT}; output={OUTPUT_CONTRACT}; "
        f"prompts={len(prompts)}",
        flush=True,
    )

    for index, prompt_row in enumerate(prompts):
        record_id = prompt_row["record_id"]
        if record_id in checkpoint.rows:
            continue
        raw_response, request_error, attempts = "", None, 0
        finish_reason, usage_metadata, response_debug = None, None, None
        for attempt in range(1, effective_max_attempts + 1):
            attempts = attempt
            try:
                response = session.post(
                    endpoint,
                    json={
                        "model": api_model,
                        "messages": [{"role": "user", "content": prompt_row["prompt"]}],
                        "temperature": float(inference["temperature"]),
                        "seed": int(inference["seed"]),
                        "max_tokens": int(inference["max_tokens"]),
                    },
                    timeout=(30, 300),
                )
                if not response.ok:
                    raise RuntimeError(
                        f"Vertex Chat Completions HTTP {response.status_code}: {response.text[:2000]}"
                    )
                raw_response, finish_reason, usage_metadata, response_debug = openai_response_fields(
                    response.json()
                )
                request_error = None
                if not raw_response.strip():
                    request_error = "Vertex returned a completion with no message.content"
                    if attempt < effective_max_attempts:
                        time.sleep(min(max_delay, initial_delay * (2 ** (attempt - 1))))
                        continue
                break
            except Exception as exc:  # noqa: BLE001 - persisted for diagnosis and retry
                request_error = repr(exc)
                if attempt < effective_max_attempts:
                    time.sleep(min(max_delay, initial_delay * (2 ** (attempt - 1))))

        result = {
            **prompt_row,
            "raw_response": raw_response,
            "request_status": "ok" if request_error is None and raw_response.strip() else "invalid_exhausted",
            "request_error": request_error,
            "attempts": attempts,
            "retry_policy": effective_retry_policy,
            "model": llm["model"],
            "api_transport": API_TRANSPORT,
            "api_model": api_model,
            "provider": llm["provider"],
            "temperature": inference["temperature"],
            "seed": inference["seed"],
            "max_tokens": inference["max_tokens"],
            "response_format": "prompt_only_enum",
            "output_contract": OUTPUT_CONTRACT,
            "prompt_sha256_verified": sha256_text(prompt_row["prompt"]),
            "finish_reason": finish_reason,
            "usage_metadata": usage_metadata,
            "response_diagnostics": response_debug,
        }
        checkpoint.append(result)
        done = len(checkpoint.rows)
        if not raw_response.strip():
            print(
                "WARNING: provider returned an empty response; "
                f"diagnostics={json.dumps(response_debug, ensure_ascii=False, sort_keys=True)}",
                flush=True,
            )
            if args.abort_on_empty:
                print("Stopping as requested to avoid spending on additional empty responses.", flush=True)
                break
        if done % 25 == 0 or done == len(prompts):
            print(f"enum inference checkpoint: {done}/{len(prompts)}", flush=True)

    count = checkpoint.finalize(
        args.output / "raw_responses.jsonl",
        (row["record_id"] for row in prompts),
    )
    write_json(
        args.output / "inference_manifest.json",
        {
            "stage": "enum_output_ablation",
            "status": "complete",
            "count": count,
            "dataset": args.dataset,
            "split": args.split,
            "prompt_file": str(args.prompts.resolve()),
            "prompt_file_sha256": file_sha256(args.prompts.resolve()),
            "checkpoint_file": str(checkpoint.path),
            "model": llm["model"],
            "temperature": inference["temperature"],
            "seed": inference["seed"],
            "max_tokens": inference["max_tokens"],
            "api_transport": API_TRANSPORT,
            "api_model": api_model,
            "response_format": {
                "mode": "prompt_only_enum",
                "output_contract": OUTPUT_CONTRACT,
                "is_registered_contract_extension": True,
            },
            "prompt_modified": False,
            "contract_provenance": provenance(),
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", choices=("devign", "reveal"), required=True)
    parser.add_argument("--split", choices=("validation", "test"), required=True)
    parser.add_argument("--prompts", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--location", required=True)
    parser.add_argument("--limit", type=int, help="Optional smoke-test limit; omit for all prompt rows")
    parser.add_argument(
        "--abort-on-empty",
        action="store_true",
        help="Stop after the first empty model response (recommended for a one-row diagnostic probe)",
    )
    parser.add_argument(
        "--single-attempt",
        action="store_true",
        help="Diagnostic only: make exactly one provider request, overriding contract retries for the probe",
    )
    run(parser.parse_args())


if __name__ == "__main__":
    main()
