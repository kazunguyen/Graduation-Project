"""Notebook resource waits; retries allocation failures without changing frozen inputs."""
import errno
import gc
import time
from functools import wraps

MEMORY_RETRY_SECONDS = 30


def is_memory_allocation_error(error):
    seen = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        if isinstance(error, MemoryError):
            return True
        if isinstance(error, OSError) and (
            error.errno == errno.ENOMEM
            or getattr(error, "winerror", None) in {8, 14, 1450, 1455}
        ):
            return True
        if any(message in str(error).lower() for message in (
            "cannot allocate memory", "can't allocate memory",
            "not enough memory", "unable to allocate",
        )):
            return True
        error = error.__cause__ or error.__context__
    return False


def retry_memory(operation, label, release=None):
    attempts = 0
    while True:
        try:
            result = operation()
        except Exception as error:
            if not is_memory_allocation_error(error):
                raise
            detail = str(error)
        else:
            if attempts:
                print(f"[RESUME] {label}: memory allocation succeeded.", flush=True)
            return result
        # Leave the except block before sleeping: its traceback can retain
        # the failed stage's large graphs, vectors, and prompt lists.
        attempts += 1
        if release is not None:
            release()
        gc.collect()
        print(
            f"[WAIT MEMORY] {label}: {detail}; retry {attempts} in "
            f"{MEMORY_RETRY_SECONDS}s. Completed checkpoints are kept.",
            flush=True,
        )
        time.sleep(MEMORY_RETRY_SECONDS)


def configure_resource_wait(runner):
    shared = runner if hasattr(runner, "rp") else runner._module
    shared.rp.Config.wait_for_shared_pipeline = True

    def release():
        shared.CodeBasedPipeline._graph.cache_clear()

    if not getattr(shared.rp.file_hash, "_memory_wait_enabled", False):
        original_hash = shared.rp.file_hash

        @wraps(original_hash)
        def resilient_hash(path):
            return retry_memory(lambda: original_hash(path), f"hash {path}", release)

        resilient_hash._memory_wait_enabled = True
        shared.rp.file_hash = resilient_hash

    original_stage = shared.run_stage
    if getattr(original_stage, "_memory_wait_enabled", False):
        return original_stage

    @wraps(original_stage)
    def resilient_stage(config, arm, stage):
        return retry_memory(
            lambda: original_stage(config, arm, stage),
            f"{config.dataset}/{arm}/{stage}",
            release,
        )

    resilient_stage._memory_wait_enabled = True
    return resilient_stage


def configure_reproduction_resource_wait(pipeline):
    """Retry recoverable allocation failures in every Run All stage."""
    for stage in ("audit", "prepare", "freeze", "infer"):
        original = getattr(pipeline, stage)
        if getattr(original, "_memory_wait_enabled", False):
            continue

        @wraps(original)
        def resilient(*args, _stage=stage, _original=original, **kwargs):
            return retry_memory(
                lambda: _original(*args, **kwargs),
                f"{pipeline.cfg.variant}/{pipeline.cfg.dataset}/{_stage}",
            )

        resilient._memory_wait_enabled = True
        setattr(pipeline, stage, resilient)
    return pipeline
