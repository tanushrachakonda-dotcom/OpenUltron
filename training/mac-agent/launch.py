"""Train and launch ULTRA with the local MLX text planner (experimental)."""
from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import platform
import shutil
import socket
import subprocess
import sys

from train import MODEL

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent


def port_in_use(port: int) -> bool:
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", port))
            return False
        except OSError:
            return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iters", type=int, default=60)
    parser.add_argument("--adapter", type=Path, help="Reuse an existing trained adapter instead of training")
    parser.add_argument("--feedback", type=Path, help="Manually reviewed private correction examples")
    args = parser.parse_args()
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        parser.error("Run this on the Apple Silicon Mac, not a remote Linux machine.")
    if args.adapter and args.feedback:
        parser.error("--feedback requires a new training run")
    uv = shutil.which("uv")
    if not uv:
        parser.error("Install uv first.")
    if port_in_use(8000):
        parser.error("Port 8000 is in use. Stop the old ULTRA backend, then retry.")
    adapter = (args.adapter or (
        Path.home() / ".ultra-training" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    )).expanduser().resolve()
    if not args.adapter:
        command = [sys.executable, str(HERE / "train.py"), "--output", str(adapter),
                   "--model", MODEL, "--iters", str(args.iters)]
        if args.feedback:
            command.extend(["--feedback", str(args.feedback.expanduser().resolve())])
        result = subprocess.run(command, cwd=ROOT, check=False)
        if result.returncode:
            return result.returncode
    if not (adapter / "adapters.safetensors").is_file():
        parser.error("No trained adapter found; the existing Ollama model was not altered.")
    print("Checking that MLX can load and generate with the adapter...", flush=True)
    env = os.environ.copy()
    env["HF_HUB_OFFLINE"] = "1"
    try:
        check = subprocess.run(
            [sys.executable, str(HERE / "worker.py"), "--adapter", str(adapter), "--check"],
            env=env, text=True, capture_output=True, timeout=300, check=False,
        )
        if check.returncode:
            print(check.stderr[-4000:], file=sys.stderr)
            raise ValueError("Adapter load or inference failed")
        answer = json.loads(check.stdout.strip().splitlines()[-1])["answer"]
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError("Adapter returned no text")
        print("Smoke-test answer:", answer, flush=True)
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, IndexError) as exc:
        print("Adapter check failed; not enabling the planner:", exc, file=sys.stderr)
        return 1
    if port_in_use(8000):
        parser.error("Port 8000 became occupied. Stop the other server and rerun with --adapter.")
    print(f"Adapter loaded for ULTRA: {adapter}", flush=True)
    print("Use Mac: plan <task> or Mac: assist <app-launch task> in ULTRA.", flush=True)
    print("This is a load smoke test, not evidence of improved decision quality.", flush=True)
    env.pop("VIRTUAL_ENV", None)
    env.update(ULTRON_MAC_CONTROL="1", ULTRON_MLX_ADAPTER=str(adapter),
               ULTRON_MLX_PYTHON=sys.executable)
    return subprocess.run(
        [uv, "run", "--no-sync", "ultron", "serve", "--engine", "ollama",
         "--model", "qwen3.5:2b", "--host", "127.0.0.1", "--port", "8000"],
        env=env, cwd=ROOT, check=False,
    ).returncode


if __name__ == "__main__":
    raise SystemExit(main())
