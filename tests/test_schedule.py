import plistlib
import sqlite3
from datetime import date, datetime
from pathlib import Path

from tagesschatz import anki, schedule, state


def test_state_detects_new_reviews(tmp_path):
    assert state.has_new_reviews(tmp_path, 100)  # no paper yet
    state.save(tmp_path, 100, date(2026, 12, 13))
    assert not state.has_new_reviews(tmp_path, 100)
    assert state.has_new_reviews(tmp_path, 101)


def test_day_start_is_the_rollover_on_that_date():
    conn = sqlite3.connect(":memory:")
    crt = datetime(2025, 4, 16, 4, 0).timestamp()  # Anki stores rollover time (4 AM)
    conn.execute("create table col (crt integer)")
    conn.execute("insert into col values (?)", (int(crt),))
    start = datetime.fromtimestamp(anki.day_start(conn, date(2025, 5, 2)))
    assert (start.date(), start.hour) == (date(2025, 5, 2), 4)


def test_plist_syncs_then_runs_today_if_changed(monkeypatch):
    monkeypatch.setattr(schedule.shutil, "which", lambda name: f"/opt/bin/{name}")
    p = schedule.plist(
        Path("/repo"), Path("/repo/config.toml"), Path("/repo/data/l"), 0, 5
    )
    assert p["ProgramArguments"][:2] == ["/usr/bin/caffeinate", "-i"]
    assert p["ProgramArguments"][-3:] == ["today", "--sync", "--if-changed"]
    assert p["StartCalendarInterval"] == {"Hour": 0, "Minute": 5}
    assert p["EnvironmentVariables"]["PATH"].startswith("/opt/bin")
    plistlib.dumps(p)  # serializable


def test_plist_for_gemini_does_not_require_claude(monkeypatch):
    monkeypatch.setattr(
        schedule.shutil, "which", lambda name: "/opt/bin/uv" if name == "uv" else None
    )
    p = schedule.plist(
        Path("/repo"),
        Path("/repo/config.toml"),
        Path("/repo/data/l"),
        6,
        30,
        provider="gemini",
    )
    assert p["StartCalendarInterval"] == {"Hour": 6, "Minute": 30}
    assert p["EnvironmentVariables"]["PATH"].startswith("/opt/bin")


def test_sync_leaves_a_running_anki_alone(monkeypatch):
    from tagesschatz import sync

    monkeypatch.setattr(sync.sys, "platform", "darwin")
    monkeypatch.setattr(sync, "anki_pids", lambda: [123])
    monkeypatch.setattr(sync, "ankiconnect_sync", lambda: False)
    killed = []
    monkeypatch.setattr(sync.os, "kill", lambda *a: killed.append(a))
    assert "wasn't synced" in sync.sync(open_wait=0)
    assert not killed


def test_sync_opens_then_closes_anki(monkeypatch):
    from tagesschatz import sync

    running: list[int] = []
    calls = []

    def run(cmd, **kw):
        calls.append(cmd[0])
        running.append(7)  # `open` starts Anki
        return type("R", (), {"returncode": 0})()

    monkeypatch.setattr(sync.sys, "platform", "darwin")
    monkeypatch.setattr(sync, "anki_pids", lambda: list(running))
    monkeypatch.setattr(sync.subprocess, "run", run)
    monkeypatch.setattr(sync.os, "kill", lambda pid, sig: running.remove(pid))
    assert sync.sync(open_wait=0) == "Synced Anki (opened and closed it)."
    assert calls == ["open"] and not running


def test_sync_ignores_already_exited_process(monkeypatch):
    from tagesschatz import sync

    calls = 0

    def pids():
        nonlocal calls
        calls += 1
        return [99] if calls == 2 else []

    def kill(pid, sig):
        raise ProcessLookupError

    monkeypatch.setattr(sync.sys, "platform", "darwin")
    monkeypatch.setattr(sync, "anki_pids", pids)
    monkeypatch.setattr(
        sync.subprocess, "run", lambda *a, **kw: type("R", (), {"returncode": 0})()
    )
    monkeypatch.setattr(sync.os, "kill", kill)
    assert sync.sync(open_wait=0) == "Synced Anki (opened and closed it)."


def test_publish_copies_pages_commits_and_pushes(tmp_path, monkeypatch):
    import subprocess

    from tagesschatz import publish as publish_mod
    from tagesschatz.publish import publish

    monkeypatch.setattr(publish_mod, "SSH_KEY", tmp_path / "no-deploy-key")
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    out = tmp_path / "out"
    out.mkdir()
    (out / "index.html").write_text("<h1>index</h1>")
    (out / "2026-12-19.html").write_text("<p>paper</p>")
    (out / "2026-12-19.json").write_text("{}")  # stays local
    work = tmp_path / "publish"
    for var in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{var}_NAME", "test")
        monkeypatch.setenv(f"GIT_{var}_EMAIL", "test@example.com")

    assert publish(out, str(remote), work).startswith("Published 2 page(s)")
    assert publish(out, str(remote), work) == "Site already up to date."
    files = subprocess.run(
        ["git", "--git-dir", str(remote), "ls-tree", "--name-only", "main"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    assert files == ["2026-12-19.html", "index.html"]
