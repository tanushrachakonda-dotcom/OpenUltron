# Ultra Mac decision fine-tuning (experimental)

This is a local, opt-in QLoRA experiment, not a replacement for the running Ollama model. The dataset teaches supported actions, cancellation, permission failures, uncertainty, and screenshot-instruction resistance. It contains synthetic text, not captured private data.

## Start an actual training job on Apple Silicon

From the repo root:

```sh
uv run --no-project --with mlx-lm python training/mac-agent/train.py --validate-only
uv run --no-project --with mlx-lm python training/mac-agent/train.py
```

The default 60 steps train the final four language-model layers of the 4-bit MLX checkpoint using LoRA adapters; this is a separate download from Ollama. The first run can take time and storage. The base model is `mlx-community/Qwen3.5-2B-4bit`; MLX-LM must support loading its language component. If loading fails, stop and share the error; do not overwrite Ollama. The script supports `--model` for a verified compatible checkpoint. Quit other memory-intensive apps first. Training emits adapter weights under ~/.ultra-training, validates during training, and tests on held-out examples. It does not modify base weights or the running server.

## Learning from actual mistakes

Create a private JSONL file outside the repository. Each line uses the same format as data/train.jsonl: a system message copied from the dataset, a user message describing the task and observed result without private data, and an assistant message giving the human-reviewed correct response. Do not include screenshots, credentials, private documents, or unreviewed model output. Run:

```sh
uv run --no-project --with mlx-lm python training/mac-agent/train.py --feedback "$HOME/.ultra-training/reviewed.jsonl"
```

No automatic data collection or self-training occurs. Each run starts from the base checkpoint and uses all provided reviewed corrections, not a prior adapter. Never accept the model's guesses as ground truth.

## Test before deploying

Compare the original and adapter outputs using the same prompts from data/test.jsonl:
```sh
uv run --no-project --with mlx-lm mlx_lm.generate --model mlx-community/Qwen3.5-2B-4bit --prompt "The Calculator stopped after three buttons. Did it finish?" --max-tokens 256
uv run --no-project --with mlx-lm mlx_lm.generate --model mlx-community/Qwen3.5-2B-4bit --adapter-path /path/from/training/output --prompt "The Calculator stopped after three buttons. Did it finish?" --max-tokens 256
```
Substitute the actual timestamped output folder. The expected response acknowledges that completion is unverified. Test all ten held-out cases and real native actions separately; a low loss does not establish safety or reliability. The adapter teaches text decisions only; it does not train screen recognition. MLX-LM adapter compatibility with Ollama/GGUF and its vision encoder is not assumed. Do not install or replace the production Ollama model without a verified conversion, visual inference check, and native regression testing.

## One-shot screen reading (separate from training)

Start the existing Mac-control server; issue `Mac: describe screen` in Ultron. Choose Allow once after hiding sensitive material. On macOS, give the launcher Screen & System Audio Recording permission in System Settings > Privacy & Security if needed. The single capture is resized and sent only to Ollama's local loopback API (qwen3.5:2b). The screenshot is not written by this feature; the description appears in the chat and may be retained by the client or included in later conversation history. Do not use it on sensitive screens. The action log omits the description, and it is not added to training automatically. This does not change legacy vision routes or guarantee that all Ultron features are local.

Screen descriptions may be incorrect. No screenshot text can cause this command to click, type, or launch another action. Existing Mac commands support approved app launches, Chrome tabs/navigation, and Calculator controls; arbitrary mouse/keyboard operation is not implemented here.

## Train and run the integrated planner

Stop the previous backend first (Ctrl+C in its terminal). From the same repository checkout:

```sh
uv run --no-project --python 3.12 --with mlx-lm python training/mac-agent/launch.py
```

This runs actual adapter training, checks that the resulting weights load and generate text, then launches the existing local ULTRA backend. It never replaces the Ollama GGUF file. If training or the load test fails, startup stops. Reuse the printed adapter folder on a later launch using `--adapter /absolute/path/to/folder`. Review held-out tests before relying on the experimental planner; the smoke check does not certify quality.

In the existing ULTRA UI:

- `Mac: plan How should I use Calculator?` uses the trained text model without taking an OS action.
- `Mac: assist Bring up Notes` uses the trained model and asks for native confirmation before opening a supported fixed-bundle application, if it produces the exact expected launch proposal. All other outputs are suggestions only.
- `Mac: screen plan What should I do next?` requests one screen capture, uses local Ollama vision, then passes a bounded, untrusted description to the trained text planner. This only proposes a next step; no inferred action executes.
- Existing exact Mac commands continue to use the native allowlist.

The planner loads its adapter in a separate local Python process per request, so initial responses may be slow. No external HTTP endpoint is added. Screen descriptions and plan responses are excluded from the Mac action log, but chat history may still retain them. This is a dual-model integration, not a single fine-tuned vision model or unrestricted desktop control.
