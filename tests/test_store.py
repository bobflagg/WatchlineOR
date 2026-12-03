"""The store round-trips the `severe` flag: set on a DIFFERENT call, exported for the scorer's veto."""
from watchline_or.review import store


def _isolate(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "STORE_PATH", str(tmp_path / "annotations.sqlite"))


def test_severe_roundtrips_on_different(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    store.record("P1", "ann_1", "DIFFERENT", ["T3"], None, "two people", 100, severe=True)
    store.record("P2", "ann_1", "DIFFERENT", ["T3"], None, "different, low stakes", 100, severe=False)
    latest = {r["pair_id"]: r for r in store.latest()}
    assert latest["P1"]["severe"] is True
    assert latest["P2"]["severe"] is False


def test_severe_defaults_null_when_absent(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    store.record("P1", "ann_1", "SAME", ["T2"], None, "same", 100)   # severe omitted
    assert store.latest()[0]["severe"] is None


def test_severe_column_migrates_onto_a_pre_severe_table(tmp_path, monkeypatch):
    import sqlite3
    db = str(tmp_path / "annotations.sqlite")
    monkeypatch.setattr(store, "STORE_PATH", db)
    # Create the OLD table shape (no `severe` column), with one legacy row.
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE annotations (id INTEGER PRIMARY KEY AUTOINCREMENT, pair_id TEXT NOT NULL, "
              "annotator_id TEXT NOT NULL, label TEXT NOT NULL, evidence_tiers TEXT NOT NULL, "
              "c2_checks TEXT, rationale TEXT, duration_ms INTEGER, ts TEXT NOT NULL)")
    c.execute("INSERT INTO annotations(pair_id,annotator_id,label,evidence_tiers,ts) "
              "VALUES('OLD','ann_1','DIFFERENT','[\"T3\"]','2026-01-01T00:00:00Z')")
    c.commit(); c.close()
    # A new write must migrate the table in place and read both rows back.
    store.record("NEW", "ann_1", "DIFFERENT", ["T3"], None, "n", 100, severe=True)
    latest = {r["pair_id"]: r for r in store.latest()}
    assert latest["OLD"]["severe"] is None      # legacy row: null, not an error
    assert latest["NEW"]["severe"] is True
