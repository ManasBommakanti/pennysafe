import sqlite3

import pytest

import migrations


def _conn(path):
    c = sqlite3.connect(str(path))
    c.row_factory = sqlite3.Row
    return c


def _version(c):
    return c.execute("PRAGMA user_version").fetchone()[0]


def test_existing_database_is_baselined_backed_up_and_migrated(tmp_path):
    folder = tmp_path / "migrations"
    folder.mkdir()
    (folder / "V002__add_notes.sql").write_text("CREATE TABLE notes (id INTEGER PRIMARY KEY, body TEXT);")
    (folder / "V003__seed_notes.py").write_text(
        "def migrate(conn):\n    conn.execute(\"INSERT INTO notes (body) VALUES ('hello')\")\n")
    (folder / "README.md").write_text("ignored")

    db = tmp_path / "data" / "app.db"
    db.parent.mkdir()
    c = _conn(db)
    c.execute("CREATE TABLE things (id INTEGER PRIMARY KEY)")  # a database from before versioning
    c.commit()

    assert migrations.run(c, folder) == [2, 3]
    assert _version(c) == 3
    assert c.execute("SELECT body FROM notes").fetchone()[0] == "hello"
    backups = list((db.parent / "backups").glob("app-v1-*.db"))
    assert len(backups) == 1
    assert (backups[0].stat().st_mode & 0o777) == 0o600
    assert _version(_conn(backups[0])) == 1                    # the copy is from before the migration

    assert migrations.run(c, folder) == []                     # nothing runs twice
    assert len(list((db.parent / "backups").glob("*.db"))) == 1


def test_fresh_database_skips_backup(tmp_path):
    folder = tmp_path / "m"
    folder.mkdir()
    (folder / "V002__x.sql").write_text("CREATE TABLE x (id INTEGER);")
    c = _conn(tmp_path / "new.db")
    assert migrations.run(c, folder, fresh=True) == [2]
    assert not (tmp_path / "backups").exists()


def test_failed_migration_rolls_back(tmp_path):
    folder = tmp_path / "m"
    folder.mkdir()
    (folder / "V002__ok.sql").write_text("CREATE TABLE ok (id INTEGER);")
    (folder / "V003__broken.sql").write_text("CREATE TABLE half (id INTEGER);\nINSERT INTO missing VALUES (1);")
    c = _conn(tmp_path / "a.db")
    with pytest.raises(RuntimeError, match="V003__broken.sql"):
        migrations.run(c, folder)
    assert _version(c) == 2                                    # V002 stays applied
    tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "ok" in tables and "half" not in tables


def test_failed_python_migration_rolls_back(tmp_path):
    folder = tmp_path / "m"
    folder.mkdir()
    (folder / "V002__boom.py").write_text(
        "def migrate(conn):\n    conn.execute('CREATE TABLE t (id INTEGER)')\n    raise ValueError('nope')\n")
    c = _conn(tmp_path / "a.db")
    with pytest.raises(RuntimeError, match="nope"):
        migrations.run(c, folder)
    assert _version(c) == 1
    assert c.execute("SELECT name FROM sqlite_master WHERE name='t'").fetchone() is None


@pytest.mark.parametrize("names", [["V2_missing_underscore.sql"], ["V001__baseline.sql"], ["V002__a.sql", "V2__b.sql"]])
def test_bad_file_names_are_rejected(tmp_path, names):
    for n in names:
        (tmp_path / n).write_text("SELECT 1;")
    with pytest.raises(RuntimeError):
        migrations.available(tmp_path)


def test_app_database_is_on_the_latest_version(client):
    import config
    c = _conn(config.DB_PATH)
    assert _version(c) == max([migrations.BASELINE] + [v for v, _, _ in migrations.available()])
    cols = {r["name"] for r in c.execute("PRAGMA table_info(transactions)")}
    assert {"tags_locked", "split_locked"} <= cols
    assert "liquid" in {r["name"] for r in c.execute("PRAGMA table_info(accounts)")}
    assert not (config.DB_PATH.parent / "backups").exists()     # brand-new database: nothing to back up


def test_migrations_folder_starts_empty():
    """schema.sql is version 1; the next migration is V002."""
    assert migrations.available() == []
