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


def test_plist_runs_today_if_changed(monkeypatch):
    monkeypatch.setattr(schedule.shutil, "which", lambda name: f"/opt/bin/{name}")
    p = schedule.plist(
        Path("/repo"), Path("/repo/config.toml"), Path("/repo/data/l"), 0, 5
    )
    assert p["ProgramArguments"][-2:] == ["today", "--if-changed"]
    assert p["StartCalendarInterval"] == {"Hour": 0, "Minute": 5}
    assert p["EnvironmentVariables"]["PATH"].startswith("/opt/bin")
    plistlib.dumps(p)  # serializable
