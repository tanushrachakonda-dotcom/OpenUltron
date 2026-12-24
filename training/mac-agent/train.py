"""Opt-in local Qwen LoRA training. Never collects screen or conversation data."""
from __future__ import annotations

import argparse
from datetime import datetime
import importlib.util
import json
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

DATA = Path(__file__).resolve().parent / "data"
MODEL = "mlx-community/Qwen3.5-2B-4bit"


def rows(path: Path) -> list[dict]:
    result = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
            messages = record["messages"]
            if [m["role"] for m in messages] != ["system", "user", "assistant"]:
                raise ValueError("expected system, user, assistant")
            for m in messages:
                if not isinstance(m["content"], str) or not m["content"].strip():
                    raise ValueError("empty or non-text message")
            if any(set(m) != {"role", "content"} for m in messages):
                raise ValueError("only role and text content allowed")
        except (ValueError, KeyError, TypeError) as exc:
            raise ValueError(f"{path}:{lineno}: invalid training example") from exc
        result.append(record)
    if not result:
        raise ValueError(f"{path}: no examples")
    return result


def prepare(feedback: Path | None) -> dict[str, list[dict]]:
    splits = {name: rows(DATA / f"{name}.jsonl") for name in ("train", "valid", "test")}
    if feedback:
        splits["train"].extend(rows(feedback))
    seen = set()
    for records in splits.values():
        for record in records:
            prompt = " ".join(record["messages"][1]["content"].lower().split())
            if prompt in seen:
                raise ValueError("Duplicate user prompt; keep train/validation/test disjoint.")
            seen.add(prompt)
    return splits


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--feedback", type=Path, help="Optional manually reviewed private JSONL file")
    parser.add_argument("--iters", type=int, default=60, help="Start small; increase only after evaluation")
    parser.add_argument("--output", type=Path, help="New adapter directory (must not exist)")
    parser.add_argument("--model", default=MODEL, help="Compatible MLX-LM Qwen checkpoint or local path")
    args = parser.parse_args()
    if not 1 <= args.iters <= 1000:
        parser.error("--iters must be 1-1000")
    try:
        splits = prepare(args.feedback)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print("Dataset:", ", ".join(f"{k}={len(v)}" for k, v in splits.items()), flush=True)
    if args.validate_only:
        return 0
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        parser.error("Training requires Apple Silicon macOS (MLX).")
    if importlib.util.find_spec("mlx_lm") is None:
        parser.error("Install mlx-lm in an isolated training environment first (see README).")
    output = args.output or (Path.home() / ".ultra-training" / datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    output.mkdir(parents=True, mode=0o700, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="ultra-training-") as tmp:
        dataset = Path(tmp)
        for name, records in splits.items():
            (dataset / f"{name}.jsonl").write_text(
                "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records),
                encoding="utf-8",
            )
        command = [
            sys.executable, "-m", "mlx_lm", "lora",
            "--model", args.model, "--data", str(dataset), "--train", "--test",
            "--iters", str(args.iters), "--batch-size", "1", "--num-layers", "4",
            "--max-seq-length", "512", "--learning-rate", "1e-5", "--mask-prompt",
            "--steps-per-report", "5", "--steps-per-eval", "20",
            "--val-batches", "-1", "--test-batches", "-1",
            "--save-every", "20", "--adapter-path", str(output),
        ]
        print(f"Training adapter locally in {output}", flush=True)
        print("The first run may download the checkpoint. No cloud training job is used.", flush=True)
        completed = subprocess.run(command, check=False)
    if completed.returncode:
        print(f"Training failed (exit {completed.returncode}); existing Ollama model is unchanged.", file=sys.stderr)
        return completed.returncode
    if not (output / "adapters.safetensors").is_file():
        print("Trainer exited but no adapter weights were found.", file=sys.stderr)
        return 1
    print(f"Actual LoRA adapter written to {output}")
    print("Evaluate before deployment. This does not replace your Ollama model.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
