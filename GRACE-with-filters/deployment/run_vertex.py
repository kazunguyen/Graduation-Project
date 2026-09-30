"""Dispatch the shared Vertex image to a concrete GRACE-with-filters step."""

from __future__ import annotations

import os
import sys


SCRIPTS = {"step03": "/app/deployment/run_step03_vertex.py", "step04": "/app/deployment/run_step04_vertex.py"}


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] not in SCRIPTS:
        raise SystemExit(f"First argument must be one of: {', '.join(SCRIPTS)}")
    os.execv(sys.executable, [sys.executable, SCRIPTS[sys.argv[1]], *sys.argv[2:]])


if __name__ == "__main__":
    main()
