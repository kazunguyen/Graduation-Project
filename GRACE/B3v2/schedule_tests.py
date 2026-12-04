#!/usr/bin/env python3
"""Stage the remaining B3 v2 test jobs (swap, flip) on whichever account has a free GPU session.

Each account may hold at most 2 GPU kernels (running or queued). A job is staged only when its account shows
fewer than 2 unfinished kernels of this project. Logs to output/b3v2/schedule_tests.log.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kaggle_ops as ko  # noqa: E402

LOG = ko.GRACE / "output/b3v2/schedule_tests.log"
RUNNING = {"quang": [("B3", "devign"), ("B3", "reveal")], "duchuy": [("B3-nodiff", "devign"), ("B3-nodiff", "reveal")]}
QUEUE = [("B3-swap", "devign"), ("B3-swap", "reveal"), ("B3-flip", "devign"), ("B3-flip", "reveal")]
LAUNCHED: list = []


def log(msg):
    line = time.strftime("%H:%M ") + msg
    print(line, flush=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def state(account, arm, ds):
    out = ko.status(account, f"{ko.ACCOUNTS[account]['owner']}/{ko.bb.slug_of(arm, 'test', ds)}")
    return out.rsplit("KernelWorkerStatus.", 1)[-1].strip('" \n') if "KernelWorkerStatus" in out else "UNKNOWN"


def busy(account):
    n = 0
    for arm, ds in RUNNING[account]:
        if state(account, arm, ds) in ("RUNNING", "QUEUED"):
            n += 1
    return n


def main():
    os.environ["HF_HUB_OFFLINE"] = "1"
    pending = list(QUEUE)
    while pending:
        for account in ("quang", "duchuy"):
            if not pending:
                break
            if busy(account) < 2:
                arm, ds = pending[0]
                try:
                    log(f"staging {arm}/{ds} on {account}")
                    ko.stage(account, arm, "test", ds)
                except Exception as e:  # noqa: BLE001
                    log(f"stage failed for {arm}/{ds} on {account}: {str(e)[-200:]}")
                    continue
                pending.pop(0)
                RUNNING[account].append((arm, ds))
                log(f"launched {arm}/{ds} on {account}; pending={pending}")
        if pending:
            time.sleep(600)
    log("ALL STAGED")


if __name__ == "__main__":
    main()
