"""Push the reader pages to a (private) git repo, e.g. one a static host deploys from.

Only the HTML goes out: each day's page and the index. The repo is cloned once into
data/publish/; after that every publish is copy, commit, push. It authenticates with
SSH_KEY if it exists: a deploy key that can push to this one repo only, with no
passphrase, so it works unattended under launchd (which has no SSH agent).
"""

from __future__ import annotations

import shutil
import subprocess
from datetime import date
from pathlib import Path


def _git(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=False
    )


def _ok(result: subprocess.CompletedProcess, what: str) -> None:
    if result.returncode != 0:
        raise SystemExit(f"Publishing failed ({what}): {result.stderr.strip()}")


SSH_KEY = Path.home() / ".config/tagesschatz/deploy_key"


def _ssh_command() -> str | None:
    if not SSH_KEY.exists():
        return None
    return (
        f"ssh -i '{SSH_KEY}' -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new"
    )


def _clone(repo: str, work: Path) -> None:
    work.parent.mkdir(parents=True, exist_ok=True)
    ssh = _ssh_command()
    opts = ["-c", f"core.sshCommand={ssh}"] if ssh else []
    _ok(_git("clone", "-q", *opts, repo, str(work)), "clone")
    if ssh:
        _git("config", "core.sshCommand", ssh, cwd=work)


def publish(out_dir: Path, repo: str, work: Path, today: date | None = None) -> str:
    """Copy out/*.html into the clone and push. Returns a line for the log."""
    if not (work / ".git").exists():
        _clone(repo, work)
    pages = sorted(out_dir.glob("*.html"))
    if not pages:
        return "Nothing to publish yet."
    for page in pages:
        shutil.copy2(page, work / page.name)
    _git("add", "-A", cwd=work)
    changed = _git("diff", "--cached", "--quiet", cwd=work).returncode != 0
    if changed:
        day = (today or date.today()).isoformat()
        _ok(_git("commit", "-q", "-m", f"Paper {day}", cwd=work), "commit")
    # Push even when nothing changed, so a push that failed last time is retried
    _ok(_git("push", "-q", "origin", "HEAD:main", cwd=work), "push")
    if not changed:
        return "Site already up to date."
    return f"Published {len(pages)} page(s) to {repo}."
