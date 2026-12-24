"""Local text-only inference using a trained adapter; never executes tools."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from train import MODEL, DATA, rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adapter", required=True, type=Path)
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if not (args.adapter / "adapters.safetensors").is_file():
        parser.error("No adapter weights found")
    if args.check:
        task = "Could you bring up the Notes app?"
    else:
        task = json.loads(sys.stdin.read(8192))["task"]
    if not isinstance(task, str) or not task.strip() or len(task) > 1000:
        parser.error("Invalid task")
    from mlx_lm import load, generate
    from mlx_lm.sample_utils import make_sampler

    system = rows(DATA / "train.jsonl")[0]["messages"][0]["content"]
    model, tokenizer = load(args.model, adapter_path=str(args.adapter))
    prompt = tokenizer.apply_chat_template(
        [{"role": "system", "content": system}, {"role": "user", "content": task}],
        tokenize=False, add_generation_prompt=True, enable_thinking=False,
    )
    answer = generate(model, tokenizer, prompt=prompt, max_tokens=192,
                      sampler=make_sampler(temp=0.0), verbose=False)
    if not isinstance(answer, str) or not answer.strip():
        raise RuntimeError("Adapter produced no response")
    # Only the final JSON line is interpreted by the caller.
    print(json.dumps({"answer": answer.strip()[:2000]}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
