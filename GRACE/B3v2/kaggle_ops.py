#!/usr/bin/env python3
"""Stage / run / fetch one B3 v2 Kaggle job on one of the two accounts.

Accounts (profiles are folders holding .kaggle/access_token; the Kaggle CLI ignores KAGGLE_CONFIG_DIR, so the
second account is selected by pointing HOME/USERPROFILE at its profile folder):
  quang  -> default profile (C:/Users/yungn/.kaggle)             owner quangdung1111
  duchuy -> C:/Users/yungn/.kaggle-duchuy/profile                 owner duchuynguyen1802
  huuhieu -> C:/Users/yungn/.kaggle-huuhieu3333/profile           owner huuhieu3333
  tomandjerry -> C:/Users/yungn/.kaggle-tomandjerry223/profile    owner tomandjerry223
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
GRACE = HERE.parent
sys.path.insert(0, str(HERE))
import build_bundle_v2 as bb  # noqa: E402

PROFILE_DUCHUY = Path("C:/Users/yungn/.kaggle-duchuy/profile")
PROFILE_HUUHIEU = Path("C:/Users/yungn/.kaggle-huuhieu3333/profile")
PROFILE_TOMANDJERRY = Path("C:/Users/yungn/.kaggle-tomandjerry223/profile")
ACCOUNTS = {"quang": {"owner": "quangdung1111", "home": None},
            "duchuy": {"owner": "duchuynguyen1802", "home": PROFILE_DUCHUY},
            "huuhieu": {"owner": "huuhieu3333", "home": PROFILE_HUUHIEU},
            "tomandjerry": {"owner": "tomandjerry223", "home": PROFILE_TOMANDJERRY}}
RESULTS = GRACE / "output/b3v2/results"
MODEL_KERNEL = "quangdung1111/qwen3coder30b-prepare-notebook"


def kaggle(account: str, *args: str, check=True) -> str:
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    home = ACCOUNTS[account]["home"]
    if home:
        env["HOME"] = str(home)
        env["USERPROFILE"] = str(home)
    p = subprocess.run(["kaggle", *args], env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = (p.stdout or "") + (p.stderr or "")
    if check and p.returncode:
        raise RuntimeError(f"kaggle {' '.join(args)} failed: {out[-600:]}")
    return out


def whoami(account: str) -> str:
    out = kaggle(account, "config", "view")
    return [ln for ln in out.splitlines() if "username" in ln][0].split(":")[1].strip()


def stage(account, arm, split, dataset):
    owner = ACCOUNTS[account]["owner"]
    if whoami(account) != owner:
        raise RuntimeError(f"profile {account} is not {owner}")
    d = bb.build(arm, split, dataset, owner, MODEL_KERNEL)
    slug = bb.slug_of(arm, split, dataset)
    out = kaggle(account, "datasets", "create", "-p", str(d / "dataset"), check=False)
    if "already" in out.lower() or "exists" in out.lower() or "409" in out:
        out = kaggle(account, "datasets", "version", "-p", str(d / "dataset"), "-m", "refresh")
    print(out.strip()[-300:])
    for _ in range(90):
        st = kaggle(account, "datasets", "status", f"{owner}/{slug}-inputs", check=False).strip()
        print("dataset status:", st[-80:], flush=True)
        if "ready" in st.lower():
            break
        time.sleep(10)
    else:
        raise RuntimeError("dataset did not become ready")
    out = kaggle(account, "kernels", "push", "-p", str(d / "kernel"), "--accelerator", "NvidiaTeslaT4")
    print(out.strip()[-400:])
    return f"{owner}/{slug}"


def status(account, kernel):
    return kaggle(account, "kernels", "status", kernel, check=False).strip()


def fetch(account, arm, split, dataset):
    owner = ACCOUNTS[account]["owner"]
    kernel = f"{owner}/{bb.slug_of(arm, split, dataset)}"
    dest = RESULTS / arm / split / dataset
    dest.mkdir(parents=True, exist_ok=True)
    print(kaggle(account, "kernels", "output", kernel, "-p", str(dest)).strip()[-400:])
    return dest


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("stage", "status", "fetch", "whoami"))
    ap.add_argument("account", choices=tuple(ACCOUNTS))
    ap.add_argument("arm", nargs="?")
    ap.add_argument("split", nargs="?")
    ap.add_argument("dataset", nargs="?")
    a = ap.parse_args()
    if a.cmd == "whoami":
        print(whoami(a.account))
    elif a.cmd == "stage":
        print(json.dumps({"kernel": stage(a.account, a.arm, a.split, a.dataset)}))
    elif a.cmd == "status":
        print(status(a.account, f"{ACCOUNTS[a.account]['owner']}/{bb.slug_of(a.arm, a.split, a.dataset)}"))
    else:
        print(fetch(a.account, a.arm, a.split, a.dataset))
