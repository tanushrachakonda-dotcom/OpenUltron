"""Opt-in, local-only macOS control. No model-supplied scripts or shell commands.

Native actions are scoped to known applications, Calculator buttons, and
explicitly requested Chrome navigation. Each task requires a fresh native
confirmation, independently of the language model. No general shell access.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
from urllib.parse import quote_plus, urlsplit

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
    "Mac: chrome new tab; Mac: chrome open https://example.com; Mac: chrome search weather; "
    "Mac: calculator calculate 125 * 24. "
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


# Browser scripts receive only validated URL strings as argv, never code.
_CHROME_SCRIPT = """on run argv
    set targetURL to item 1 of argv
    tell application id "com.google.Chrome"
        if (count of windows) is 0 then
            make new window
            if targetURL is not "" then set URL of active tab of front window to targetURL
        else
            if targetURL is "" then
                make new tab at end of tabs of front window
            else
                make new tab at end of tabs of front window with properties {URL:targetURL}
            end if
            set active tab index of front window to (count of tabs of front window)
        end if
        activate
        return "tab requested"
    end tell
end run"""

# Use named calculator buttons, not global keystrokes. Never read other apps.
_CALC_SCRIPT = """on run argv
    set sequence to argv
    tell application id "com.apple.calculator" to activate
    tell application "System Events"
        tell application process "Calculator"
            repeat 30 times
                if exists window 1 then exit repeat
                delay 0.1
            end repeat
            if not (exists window 1) then error "Calculator window unavailable"
            set completed to 0
            repeat with tokenRef in sequence
                set choices to my aliasesFor(contents of tokenRef)
                set matched to false
                set allItems to entire contents of window 1
                repeat with element in allItems
                    set candidate to false
                    try
                        if role of element is "AXButton" and enabled of element then
                            set labels to {}
                            try
                                set end of labels to name of element as text
                            end try
                            try
                                set end of labels to description of element as text
                            end try
                            repeat with labelRef in labels
                                if (contents of labelRef) is in choices then set candidate to true
                            end repeat
                        end if
                    end try
                    if candidate then
                        click element
                        set matched to true
                        exit repeat
                    end if
                end repeat
                if not matched then return "stopped:" & completed
                set completed to completed + 1
                delay 0.08
            end repeat
            return "pressed:" & completed
        end tell
    end tell
end run

on aliasesFor(token)
    if token is "AC" then return {"AC", "All Clear", "Clear All", "Clear"}
    if token is "0" then return {"0", "Zero"}
    if token is "1" then return {"1", "One"}
    if token is "2" then return {"2", "Two"}
    if token is "3" then return {"3", "Three"}
    if token is "4" then return {"4", "Four"}
    if token is "5" then return {"5", "Five"}
    if token is "6" then return {"6", "Six"}
    if token is "7" then return {"7", "Seven"}
    if token is "8" then return {"8", "Eight"}
    if token is "9" then return {"9", "Nine"}
    if token is "+" then return {"+", "Add", "Plus"}
    if token is "-" then return {"-", "−", "Subtract", "Minus"}
    if token is "*" then return {"*", "×", "Multiply", "Multiplication"}
    if token is "/" then return {"/", "÷", "Divide", "Division"}
    if token is "." then return {".", "Decimal", "Decimal Point"}
    if token is "=" then return {"=", "Equals", "Equal"}
    return {}
end aliasesFor"""


def _web_url(raw: str) -> str | None:
    """Reject code schemes, credentials, whitespace and ambiguous destinations."""
    if not raw or len(raw) > 1000 or any(
        ch.isspace() or ord(ch) < 32 or ord(ch) == 127 or ch == "\\" for ch in raw
    ):
        return None
    try:
        url = urlsplit(raw)
        if url.scheme not in {"http", "https"} or not url.hostname:
            return None
        if url.username is not None or url.password is not None:
            return None
        # Validate a supplied port; do not silently reinterpret invalid ports.
        _ = url.port
    except ValueError:
        return None
    return raw


def _calculation(raw: str) -> list[str] | None:
    """One binary operation, bounded digits, no code or arbitrary key sequences."""
    match = re.fullmatch(
        r"\s*(\d{1,8}(?:\.\d{1,4})?)\s*([+\-−*×/÷])\s*(\d{1,8}(?:\.\d{1,4})?)\s*",
        raw,
    )
    if match is None:
        return None
    left, op, right = match.groups()
    op = {"×": "*", "÷": "/", "−": "-"}.get(op, op)
    if op == "/" and float(right) == 0:
        return None
    return ["AC", *left, op, *right, "="]


def _task_from_natural(utterance: str) -> str | None:
    """Only direct, unambiguous requests; everything else stays normal chat."""
    raw = utterance.strip()
    # Common polite prefixes; never strip negation or instructions in quoted text.
    text = re.sub(r"^(?:ultron[, ]+)?(?:(?:can|could|would) you\s+)?(?:please\s+)?", "", raw, flags=re.I)
    if re.fullmatch(r"open (?:a )?new tab in (?:my )?(?:google )?chrome[.!?]?", text, flags=re.I):
        return "Mac: chrome new tab"
    match = re.fullmatch(r"open (https?://\S+) in (?:my )?(?:google )?chrome", text, flags=re.I)
    if match and _web_url(match[1]):
        return "Mac: chrome open " + match[1]
    match = re.fullmatch(r"search (?:google|the web) for (.{1,200})", text, flags=re.I)
    if match and not re.search(r"\b(?:then|and then)\b", match[1], flags=re.I):
        return "Mac: chrome search " + match[1]
    match = re.fullmatch(r"use (?:the )?calculator(?: app(?:lication)?)? to calculate (.+)", text, flags=re.I)
    if not match:
        match = re.fullmatch(r"calculate (.+) (?:in|using) (?:the )?calculator(?: app(?:lication)?)?", text, flags=re.I)
    if match:
        expression = match[1].rstrip(".?!")
        if _calculation(expression) is not None:
            return "Mac: calculator calculate " + expression
    return None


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
    task = _task_from_natural(message)
    if task is not None:
        return task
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


def action_kind(message: str) -> str:
    """Keep URLs, search terms and other arguments out of the action log."""
    command = message.split(":", 1)[-1].strip().lower()
    for prefix, kind in (
        ("chrome new tab", "chrome_new_tab"),
        ("chrome open ", "chrome_open"),
        ("chrome search ", "chrome_search"),
        ("calculator calculate ", "calculator_calculate"),
        ("calculator click ", "calculator_click"),
        ("calculator buttons", "calculator_buttons"),
        ("open ", "open_app"),
    ):
        if command.startswith(prefix):
            return kind
    return "mac_help"


def required_switch(message: str) -> str:
    kind = action_kind(message)
    if kind == "open_app":
        return "open_app"
    if kind.startswith("chrome_"):
        return "open_website"
    return ""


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
    chrome_tab = command.lower() == "chrome new tab"
    chrome_open = re.fullmatch(r"chrome open (.+)", command, re.I)
    chrome_search = re.fullmatch(r"chrome search (.{1,200})", command, re.I)
    calc = re.fullmatch(r"calculator calculate (.+)", command, re.I)
    chrome_url = ""
    calc_tokens = None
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
    elif chrome_tab:
        description = "Allow Ultron to open a new tab in Google Chrome?"
    elif chrome_open:
        chrome_url = _web_url(chrome_open[1])
        if chrome_url is None:
            return "Only explicit http or https URLs without credentials are supported."
        description = "Allow Ultron to open this URL in a new Chrome tab?\n" + chrome_url
    elif chrome_search:
        query = chrome_search[1].strip()
        if not query or any(ord(c) < 32 or ord(c) == 127 for c in query):
            return "Enter a single-line search query."
        chrome_url = "https://www.google.com/search?q=" + quote_plus(query)
        description = "Allow Ultron to send this search to Google in a new Chrome tab?\n" + query
    elif calc:
        calc_tokens = _calculation(calc[1])
        if calc_tokens is None:
            return "Use one arithmetic expression, such as 125 * 24 (division by zero is not supported)."
        description = "Allow Ultron to open Calculator, clear it, press these buttons and evaluate?\n" + calc[1]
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
        if chrome_tab or chrome_open or chrome_search:
            result = _invoke("/usr/bin/osascript", "-e", _CHROME_SCRIPT, chrome_url, timeout=20)
            if result.returncode == 0 and result.stdout.strip() == "tab requested":
                return "Chrome accepted the new tab request. The page contents were not inspected."
            return "Chrome did not confirm the tab request. Check Chrome installation and Automation permission."
        if calc_tokens is not None:
            result = _invoke("/usr/bin/osascript", "-e", _CALC_SCRIPT, *calc_tokens, timeout=25)
            if result.returncode != 0:
                return "Calculator operation did not complete; check Accessibility and Automation permissions."
            output = result.stdout.strip()
            if output == f"pressed:{len(calc_tokens)}":
                return "Opened Calculator and pressed all requested buttons. Check its display; I did not read the result."
            if re.fullmatch(r"stopped:\d+", output):
                count = int(output.split(":")[1])
                return f"Calculator stopped after {count} of {len(calc_tokens)} buttons; the next button was not found."
            return "Calculator did not report a verified completion."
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
