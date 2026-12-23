"""Run `tagesschatz today --sync --if-changed` daily via a macOS launchd agent.

launchd rather than cron: if the Mac is asleep at the scheduled time, launchd runs the job
when it wakes up; cron silently skips it. caffeinate keeps the Mac awake while it runs.
"""

from __future__ import annotations

import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

LABEL = "com.tagesschatz.daily"
PLIST = Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"


def _domain() -> str:
    return f"gui/{os.getuid()}"


def _require_macos() -> None:
    if sys.platform != "darwin":
        raise SystemExit("Scheduling uses launchd, so it's macOS-only for now.")


def plist(repo: Path, config: Path, log: Path, hour: int, minute: int) -> dict:
    uv = shutil.which("uv")
    claude = shutil.which("claude")
    if not uv or not claude:
        raise SystemExit("Need both `uv` and `claude` on PATH to schedule the job.")
    # launchd starts jobs with a bare PATH: include where uv and claude live
    path = os.pathsep.join(
        dict.fromkeys(
            [
                str(Path(uv).parent),
                str(Path(claude).parent),
                "/opt/homebrew/bin",
                "/usr/local/bin",
                "/usr/bin",
                "/bin",
                "/usr/sbin",
                "/sbin",
            ]
        )
    )
    return {
        "Label": LABEL,
        "ProgramArguments": [
            "/usr/bin/caffeinate",
            "-i",
            uv,
            "run",
            "--project",
            str(repo),
            "tagesschatz",
            "--config",
            str(config),
            "today",
            "--sync",
            "--if-changed",
        ],
        "WorkingDirectory": str(repo),
        "StartCalendarInterval": {"Hour": hour, "Minute": minute},
        "EnvironmentVariables": {"PATH": path, "HOME": str(Path.home())},
        "StandardOutPath": str(log),
        "StandardErrorPath": str(log),
        "ProcessType": "Background",
    }


def install(repo: Path, config: Path, log: Path, at: str) -> None:
    _require_macos()
    try:
        hour, minute = (int(x) for x in at.split(":"))
        if not (0 <= hour < 24 and 0 <= minute < 60):
            raise ValueError
    except ValueError:
        raise SystemExit(f"--at must be HH:MM, got {at!r}") from None
    if not config.exists():
        raise SystemExit(f"No config at {config}")
    log.parent.mkdir(parents=True, exist_ok=True)
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    uninstall(quiet=True)
    PLIST.write_bytes(plistlib.dumps(plist(repo, config, log, hour, minute)))
    subprocess.run(["launchctl", "bootstrap", _domain(), str(PLIST)], check=True)
    print(
        f"Scheduled daily at {hour:02d}:{minute:02d}: sync Anki, then write the paper "
        "if you've reviewed the deck."
    )
    print(f"  Job:  {PLIST}")
    print(f"  Log:  {log}")
    from tagesschatz.llm import TOKEN_FILE

    if not TOKEN_FILE.exists():
        print(
            "\nFor reliable unattended runs, create a long-lived Claude token:\n"
            "  claude setup-token\n"
            f"and save it (only the token) to {TOKEN_FILE} (chmod 600)."
        )


def uninstall(quiet: bool = False) -> None:
    _require_macos()
    if PLIST.exists():
        subprocess.run(
            ["launchctl", "bootout", f"{_domain()}/{LABEL}"],
            check=False,
            capture_output=True,
        )
        PLIST.unlink()
        if not quiet:
            print("Removed the daily job.")
    elif not quiet:
        print("No daily job installed.")


def status(log: Path) -> None:
    _require_macos()
    if not PLIST.exists():
        print("No daily job installed. Run: uv run tagesschatz schedule install")
        return
    when = plistlib.loads(PLIST.read_bytes())["StartCalendarInterval"]
    loaded = (
        subprocess.run(
            ["launchctl", "print", f"{_domain()}/{LABEL}"],
            capture_output=True,
            check=False,
        ).returncode
        == 0
    )
    print(
        f"Daily at {when['Hour']:02d}:{when['Minute']:02d}; "
        f"{'loaded' if loaded else 'NOT loaded'} in launchd."
    )
    if log.exists():
        tail = log.read_text().strip().splitlines()[-5:]
        print("Last log lines:\n  " + "\n  ".join(tail))
