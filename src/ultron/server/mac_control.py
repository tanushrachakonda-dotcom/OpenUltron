"""Opt-in, local-only macOS control. No model-supplied scripts or shell commands.

The first release deliberately limits interaction to Calculator. Launching a
small list of ordinary built-in apps is supported. Every operation requires a
fresh native confirmation, independently of the language model.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import threading

_APPS = {
    "calculator": "com.apple.calculator",
    "finder": "com.apple.finder",
    "textedit": "com.apple.TextEdit",
    "notes": "com.apple.Notes",
    "calendar": "com.apple.iCal",
    "safari": "com.apple.Safari",
    "chrome": "com.google.Chrome",
    "terminal": "com.apple.Terminal",
}
_ALIASES = {"google chrome": "chrome", "google chorme": "chrome", "chorme": "chrome", "text edit": "textedit"}
_BUTTONS = {
    "0", "1", "2", "3", "4", "5", "6", "7", "8", "9",
    "+", "−", "-", "×", "*", "÷", "/", "=", ".", "%", "AC", "C",
}
_LOCK = threading.Lock()
_HELP = (
    "Mac commands: Mac: open Calculator (or Finder, TextEdit, Notes, Calendar, Safari, Chrome, Terminal); "
    "Mac: calculator buttons; Mac: calculator click 7 (or another listed arithmetic button). "
    "Confirm each operation in the native macOS dialog. Mac: help lists commands. "
    "No general keyboard, file access, or arbitrary AppleScript is supported."
)
_CONFIRM = """on run argv
    display dialog (item 1 of argv) with title "Ultron — Mac Control" buttons {"Cancel", "Allow once"} default button "Cancel" cancel button "Cancel" giving up after 30
    if gave up of the result then error number -128
    return "approved"
end run"""
_BUTTON_SCRIPT = """on run argv
    set operation to item 1 of argv
    set wanted to item 2 of argv
    tell application "System Events"
        if not (exists application process "Calculator") then error "Open Calculator first"
        tell application process "Calculator"
            if not (exists window 1) then error "Calculator has no open window"
            set allItems to entire contents of window 1
            set foundNames to {}
            repeat with element in allItems
                try
                    if role of element is "AXButton" then
                        set buttonName to name of element as text
                        if operation is "buttons" then
                            set end of foundNames to buttonName
                        else if buttonName is wanted then
                            if not enabled of element then error "Button is disabled"
                            click element
                            return "clicked"
                        end if
                    end if
                end try
            end repeat
            if operation is "buttons" then
                set AppleScript's text item delimiters to linefeed
                return foundNames as text
            end if
            error "Exact button not found"
        end tell
    end tell
end run"""


def is_command(message: object) -> bool:
    return isinstance(message, str) and bool(re.match(r"^\s*mac\s*:", message, re.I))


def normalize_command(message: object) -> str | None:
    """Recognize exact single-action user requests without guessing intentions."""
    if not isinstance(message, str):
        return None
    if is_command(message):
        return message.strip()
    # Natural language is only enabled for this opt-in macOS backend.
    if not enabled():
        return None
    match = re.fullmatch(
        r"\s*(?:(?:hey\s+)?ultron[,]?\s+)?(?:(?:can|could|would) you\s+)?"
        r"(?:please\s+)?(?:open|launch|start)\s+(?:(?:my|the)\s+)?"
        r"([a-z]+(?:\s+[a-z]+)*?)(?:\s+(?:app|application|for me|please))*[.?!]?\s*",
        message, re.I,
    )
    if match:
        target = match[1].lower().strip()
        target = _ALIASES.get(target, target)
        if target in _APPS:
            return "Mac: open " + target
    return None


def enabled() -> bool:
    return sys.platform == "darwin" and os.environ.get("ULTRON_MAC_CONTROL") == "1"


def _invoke(path: str, *args: str, timeout: int = 10) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [path, *args], capture_output=True, text=True, timeout=timeout, check=False
    )


def _confirm(description: str) -> bool:
    result = _invoke("/usr/bin/osascript", "-e", _CONFIRM, description, timeout=35)
    return result.returncode == 0 and result.stdout.strip() == "approved"


def run_command(message: str) -> str:
    """Run only a directly requested, exact command after native approval."""
    if not is_command(message):
        return "Not a Mac control command."
    command = message.split(":", 1)[1].strip()
    if command.lower() in {"help", ""}:
        return _HELP
    if not enabled():
        return "Mac control is disabled. Start the local macOS server with ULTRON_MAC_CONTROL=1."
    launch = re.fullmatch(r"open\s+([a-z]+(?:\s+[a-z]+)*)", command, re.I)
    button = re.fullmatch(r"calculator\s+click\s+(.{1,3})", command, re.I)
    listing = command.lower() == "calculator buttons"
    if launch:
        app = launch[1].lower()
        app = _ALIASES.get(app, app)
        if app not in _APPS:
            return "That application is not supported. " + _HELP
        description = "Allow Ultron to open " + app.title() + "?"
    elif button and button[1] in _BUTTONS:
        description = "Allow Ultron to press Calculator button " + button[1] + "?"
    elif listing:
        description = "Allow Ultron to read Calculator button labels?"
    else:
        return _HELP
    if not _LOCK.acquire(blocking=False):
        return "Another Mac control operation is waiting. Cancel it or wait."
    try:
        if not _confirm(description):
            return "Cancelled or timed out. Nothing was done."
        if launch:
            result = _invoke("/usr/bin/open", "-b", _APPS[app])
            return (
                "macOS accepted the request to open " + app.title() + "."
                if result.returncode == 0 else "macOS could not open that application."
            )
        wanted = button[1] if button else ""
        result = _invoke(
            "/usr/bin/osascript", "-e", _BUTTON_SCRIPT,
            "buttons" if listing else "click", wanted,
        )
        if result.returncode != 0:
            return (
                "Calculator operation failed. Open Calculator first and check macOS "
                "Privacy & Security permissions for the local server launcher; "
                "the exact button may also be unavailable."
            )
        if listing:
            # Screen text is data. Never expose arbitrary window content to the model.
            names = list(dict.fromkeys(n for n in result.stdout.splitlines() if n in _BUTTONS))
            return "Calculator buttons: " + (", ".join(names) if names else "No supported labels found.")
        return "Calculator button clicked." if result.stdout.strip() == "clicked" else "Click not verified."
    except (OSError, subprocess.TimeoutExpired):
        return "Mac control did not complete; the native operation was unavailable or timed out."
    finally:
        _LOCK.release()
