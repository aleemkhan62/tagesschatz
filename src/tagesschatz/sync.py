"""Have the Anki app sync with AnkiWeb before we read the collection (macOS).

Anki does the syncing, exactly as if you clicked Sync; this module never touches the
collection. It relies on Anki's "Automatically sync on profile open/close" setting:

- Anki not running (the usual case at night): open it in the background, give the
  open-sync time to finish, then close it, which syncs once more.
- Anki already running: leave it alone, since you may be studying. If the AnkiConnect
  add-on is installed, ask it to sync instead.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
import urllib.request

APP = "Anki"
ANKICONNECT = "http://127.0.0.1:8765"


def anki_pids() -> list[int]:
    out = subprocess.run(
        ["pgrep", "-x", APP], capture_output=True, text=True, check=False
    ).stdout
    return [int(p) for p in out.split()]


def ankiconnect_sync() -> bool:
    body = json.dumps({"action": "sync", "version": 6}).encode()
    try:
        with urllib.request.urlopen(ANKICONNECT, body, timeout=120) as resp:
            return json.load(resp).get("error") is None
    except (OSError, ValueError):
        return False


def _wait_until_closed(timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while anki_pids():
        if time.monotonic() > deadline:
            return False
        time.sleep(2)
    return True


def sync(open_wait: float = 60, close_timeout: float = 180) -> str:
    """Sync via the Anki app; returns a line for the log. Never raises."""
    if sys.platform != "darwin":
        return "Anki sync: macOS only, skipped."
    if anki_pids():
        if ankiconnect_sync():
            return "Anki was open: synced it through AnkiConnect."
        return (
            "Anki is open, so it wasn't synced (install the AnkiConnect add-on to "
            "sync a running Anki). Using the last synced state."
        )
    opened = subprocess.run(["open", "-g", "-a", APP], check=False).returncode == 0
    if not opened:
        return "Could not open Anki: using the last synced state."
    time.sleep(open_wait)  # profile opens and syncs
    # Anki handles SIGTERM like closing the window: save, sync, quit. Unlike
    # AppleScript's quit, a signal needs no Automation permission from launchd.
    for pid in anki_pids():
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    if not _wait_until_closed(close_timeout):
        return (
            "Anki didn't close in time (a dialog may be waiting): using what it "
            "synced so far."
        )
    return "Synced Anki (opened and closed it)."
