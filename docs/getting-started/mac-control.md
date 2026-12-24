# Experimental macOS control (Mac control branch)

This is a deliberately limited, opt-in first step, not a macOS port of
Windows Pilot. It operates only on the Mac where the backend runs.
No arbitrary shell commands, general mouse/keyboard access, screen recording,
password entry, file operations, or autonomous sequences are available.

## Start

Check out this branch in a separate folder to leave the existing installation
untouched. Use an existing local Ollama model and the repository's normal server
dependencies:

```bash
git clone --branch mac-control https://github.com/tanushrachakonda-dotcom/OpenUltron.git OpenUltron-Mac
cd OpenUltron-Mac
uv sync --extra server
ULTRON_MAC_CONTROL=1 uv run ultron serve --host 127.0.0.1 --port 8000
```

Stop the existing backend normally first if it is already using port 8000.
Keep the existing frontend open if it points at this local server.

Every command displays a native macOS approval dialog with Cancel as the default.
Cancel or do not respond to deny the operation. No approvals are remembered.
Only the latest user message in the local chat endpoint is eligible; a model
cannot emit a tool call to run these commands.

## Smoke test in the browser chat

1. Type `Mac: help`.
2. Type `Mac: open Calculator`. Approve once in the native dialog.
3. Type `Mac: calculator buttons`. If macOS requests Automation/Accessibility
   permission for the server launcher, review the prompt; only grant access
   if you trust the checkout and need this feature. Do not grant Full Disk Access.
4. Type `Mac: calculator click 7` if 7 appeared in the button list. Confirm once.
5. Repeat a command and choose Cancel to verify that the action does not run.

Other supported app launches are Finder, TextEdit, Notes, Calendar, Safari, Chrome and Terminal. Simple single-action requests such as `Open Calculator.` or `Can you open my Google Chrome please?` now work in both normal chat and voice mode when opted in; compound requests do not match the shortcut. Opening Terminal does not run commands.
The Calculator command names depend on the actual Accessibility labels: only
the exact safe arithmetic labels visible to the backend are returned.

To disable control, restart the server without ULTRON_MAC_CONTROL=1.
No permission changes are made programmatically. This feature does not
enable the Windows-only Pilot stream or general desktop interactions.

## Test status

The platform-independent unit tests mock OS commands and approvals. They test
disabled mode, exact parsing, natural-language allowlist and rejection of
compound commands, cancellation, injection rejection, fixed application
launches, filtered labels and click failure. Real AppleScript and
macOS Accessibility behavior still require a physical Mac smoke test.

These regression tests improve routing behavior; they do not fine-tune model weights. The macOS voice prompt also explicitly tells the model that Windows-only desktop tools are unavailable.

## Mac task agent (experimental)

In either browser chat or the voice interface, try:

- `Open a new tab in Google Chrome`
- `Open https://example.com in Chrome`
- `Search Google for tomorrow's weather`
- `Use the Calculator application to calculate 125 × 24`

The task layer recognizes only direct, narrowly scoped commands. It previews the exact
action in a native confirmation dialog; cancelling does not execute any step. Chrome
receives only an explicit HTTP(S) destination or the user's search query after approval.
Calculator receives a bounded list of button labels rather than global keystrokes or
shell commands. If it cannot find a button, it stops; even a completed button sequence
does not assert the display result was verified.

Chrome Automation or Calculator Accessibility permissions may be needed. Grant only
the requested app-specific permissions after reviewing their scope. The activity log
records the action category and result, not the URL or search text.

The tests cover parsing, cancellation, fixed native command arguments, rejecting
unsafe URL formats and invalid expressions, and handling partial failures. Actual native
AppleScript execution must be verified on a Mac. This is not unrestricted autonomous
desktop control or model fine-tuning.

## Expanded app discovery and decision checks

Use `Mac: list apps` to see exact names of application bundles in standard local
Applications folders, followed by `Mac: open Example App` to request a particular
installed app. Symlinks and ambiguous duplicate names are rejected; the approval
dialog shows the chosen path. No arbitrary files or executable commands are accepted.
App names are shown in the local chat, not copied to the action log.

Basic arithmetic prompts such as `What is 2 + 2?` and greetings are handled locally
without opening an app or searching for personal data. If a native Calculator
operation fails, the assistant distinguishes its separate locally calculated answer
from a verified Calculator display. Native errors are classified without exposing raw
stderr. Confirmations and restricted actions are retained.

### Live smoke-test observations

- A natural-language Calculator launch returned macOS's successful launch response.
- Chrome's new-tab operation returned a successful native response.
- The Calculator multi-button sequence failed; root cause not yet confirmed.
- A cancelled diagnostic executed no operation. Do not retry it without fresh consent.

These are limited action results, not proof of arbitrary desktop control. Subsequent
work should repeat the failed Calculator test only with the user's permission.
No personal conversation corpus, account data, installed app inventory or private
files were used to develop this change. The regression examples are behavior tests,
not fine-tuning of the language-model weights.

## Local screen description and experimental decision training

Use `Mac: describe screen` after hiding sensitive content; a native confirmation approves a single capture passed to local Ollama. See [the experimental Qwen LoRA training kit](../../training/mac-agent/README.md) for a separate, opt-in training job and reviewed feedback workflow. The current Ollama weights are not changed by the training kit.

## Experimental see-and-act mode

The local backend must be running (the frontend's "Cannot reach Ultron backend" means no live Mac action can occur). Start it from the mac-control checkout with:

```sh
ULTRON_MAC_CONTROL=1 uv run --no-sync ultron serve --engine ollama --model qwen3.5:2b --host 127.0.0.1 --port 8000
```

Run one of these from the ULTRA chat:

- `Mac: describe screen` — approval for one local screenshot.
- `Mac: type in TextEdit: Hello ULTRA` — creates a fresh unsaved TextEdit document, focuses its unique empty accessibility text area, enters the literal, and verifies it.
- `Mac: desktop task click 7 in Calculator` — after Calculator is opened, captures one screen with approval, asks local Qwen to choose a single supported action, validates the proposal, requests action approval and clicks the named button.
- `Mac: desktop task type Hello ULTRA in TextEdit` — screens, plans and enters approved text into a new unsaved doc using accessibility.

Allow the specific launcher in macOS Privacy & Security > Accessibility, Automation and Screen & System Audio Recording as needed. The desktop task requires both the read-screen and open-app HUD toggles. It permits only named Calculator actions and literal single-line printable ASCII text (1–200 characters) in new TextEdit documents. It has no arbitrary mouse coordinates, keyboard shortcuts, Terminal commands, saving, or editing existing documents. The native accessibility calls must be tested on the Mac; a failed TextEdit action may leave an unsaved document. Each capture and action asks separately; cancelled, invalid or failed steps stop, without automatic retry. The Qwen vision model and local Ollama planner are used; a trained MLX text adapter is not required for see-and-act mode. No screen details or typed text are included in the action log, although the chat client may retain prompts or descriptions.
