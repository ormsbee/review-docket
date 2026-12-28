import sqlite3

import pytest

from review_docket import db


def test_a_new_cache_gets_the_current_schema(tmp_path):
    conn = db.connect(tmp_path / "var" / "cache.db")
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    columns = {row[1] for row in conn.execute("PRAGMA table_info(pull_requests)")}
    assert {"viewer_pending_at", "tracked_because", "stack_position"} <= columns


def test_reading_is_possible_while_a_sync_holds_the_write_lock(tmp_path):
    path = tmp_path / "cache.db"
    writer = db.connect(path)
    db.set_meta(writer, "last_sync", "2026-12-01T00:00:00Z")
    writer.commit()
    writer.execute("BEGIN IMMEDIATE")
    db.set_meta(writer, "last_sync", "2026-12-02T00:00:00Z")

    reader = sqlite3.connect(path, timeout=0)  # prove the schema check itself needs no lock
    reader.close()
    reader = db.connect(path)
    assert db.get_meta(reader, "last_sync") == "2026-12-01T00:00:00Z"  # the last committed value

    writer.commit()
    assert db.get_meta(reader, "last_sync") == "2026-12-02T00:00:00Z"


def test_an_older_cache_is_upgraded_and_marked_for_a_full_refetch(tmp_path):
    path = tmp_path / "cache.db"
    conn = db.connect(path)
    conn.execute(
        "INSERT INTO pull_requests (id, repo, number, detail_updated_at) VALUES ('PR1', 'o/r', 1, '2026-12-01T00:00:00Z')"
    )
    conn.execute("INSERT INTO pr_events (id, pr_id, kind, created_at, state) VALUES ('E1', 'PR1', 'review', '2026-12-01', 'PENDING')")
    conn.execute("ALTER TABLE pull_requests DROP COLUMN viewer_pending_at")
    conn.execute("PRAGMA user_version = 2")
    conn.commit()
    conn.close()

    upgraded = db.connect(path)
    row = upgraded.execute("SELECT viewer_pending_at, detail_updated_at FROM pull_requests").fetchone()
    assert (row["viewer_pending_at"], row["detail_updated_at"]) == (None, None)
    assert upgraded.execute("SELECT COUNT(*) FROM pr_events").fetchone()[0] == 0


def test_a_cache_from_before_recently_finished_has_nothing_in_it(tmp_path):
    path = tmp_path / "cache.db"
    conn = db.connect(path)
    conn.execute(
        "INSERT INTO pull_requests (id, repo, number, state, tracked_because, detail_updated_at) "
        "VALUES ('PR1', 'o/r', 1, 'MERGED', '[\"review_requested\"]', '2026-12-01T00:00:00Z')"
    )
    conn.execute("ALTER TABLE pull_requests DROP COLUMN finished_on_list_at")
    conn.execute("PRAGMA user_version = 7")
    conn.commit()
    conn.close()

    upgraded = db.connect(path)
    row = upgraded.execute("SELECT finished_on_list_at, detail_updated_at FROM pull_requests").fetchone()
    # Nothing is guessed at from why a merged pull request was once tracked, and nothing is fetched again for it.
    assert (row["finished_on_list_at"], row["detail_updated_at"]) == (None, "2026-12-01T00:00:00Z")


def test_a_cache_from_before_it_kept_files_fetches_each_open_pull_request_again(tmp_path):
    path = tmp_path / "cache.db"
    conn = db.connect(path)
    for number, state in ((1, "OPEN"), (2, "MERGED")):
        conn.execute(
            "INSERT INTO pull_requests (id, repo, number, state, detail_updated_at) VALUES (?, 'o/r', ?, ?, '2026-12-01T00:00:00Z')",
            (f"PR{number}", number, state),
        )
    conn.execute("DROP TABLE pr_files")
    conn.execute("PRAGMA user_version = 8")
    conn.commit()
    conn.close()

    upgraded = db.connect(path)
    assert upgraded.execute("SELECT COUNT(*) FROM pr_files").fetchone()[0] == 0
    # Only an open one's row says how large it is.
    assert [row[0] for row in upgraded.execute("SELECT detail_updated_at FROM pull_requests ORDER BY id")] == [None, "2026-12-01T00:00:00Z"]


def test_a_cache_from_a_newer_version_is_refused(tmp_path):
    path = tmp_path / "cache.db"
    conn = db.connect(path)
    conn.execute(f"PRAGMA user_version = {db.SCHEMA_VERSION + 1}")
    conn.commit()
    conn.close()
    with pytest.raises(RuntimeError, match="newer than this code"):
        db.connect(path)
