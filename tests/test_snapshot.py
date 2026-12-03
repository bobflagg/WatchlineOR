"""The SQLite records layer end to end on a tiny hand-built snapshot (no Postgres needed)."""
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from build_snapshot import DDL  # noqa: E402

from watchline_or.records import dossier  # noqa: E402
from watchline_or.records.db import connect  # noqa: E402


def _snapshot(path):
    c = sqlite3.connect(path)
    c.executescript(DDL)
    for bbl, owner in (("1000010001", "ACME REALTY LLC"), ("1000010002", "ACME HOLDINGS LLC")):
        c.execute("INSERT INTO pluto(bbl,address,bldgclass,unitsres,ownername,numfloors) VALUES(?,?,?,?,?,'6')",
                  (bbl, f"{bbl[-1]} MAIN ST", "C0", 6, owner))
        c.execute("INSERT INTO coop VALUES(?,0,'')", (bbl,))
        c.execute("INSERT INTO deeds VALUES(?,?,?,?,?,?)", (bbl, f"D{bbl}", "DEED", "2020-01-02", 1500000, 1))
        c.execute("INSERT INTO deed_parties VALUES(?,?,?)", (f"D{bbl}", 1, "SELLER ONE"))
        c.execute("INSERT INTO deed_parties VALUES(?,?,?)", (f"D{bbl}", 2, owner))
        c.execute("INSERT INTO hpd_contacts(bbl,type,firstname,lastname,businesshousenumber,businessstreetname) "
                  "VALUES(?,?,?,?,?,?)", (bbl, "HeadOfficer", "JANE", "DOE", "10", "BROADWAY"))
    c.execute("INSERT INTO addr_footprint VALUES('10 BROADWAY', 3, 1)")
    c.execute("INSERT INTO dos(normname,currententityname) VALUES('ACMEREALTYLLC','ACME REALTY, LLC')")
    c.commit(); c.close()


def test_pair_dossier_from_snapshot(tmp_path):
    db = tmp_path / "records.sqlite"
    _snapshot(db)
    conn = connect(str(db))
    pair = {"pair_id": "T1", "a": {"ref": "A", "name": "ACME REALTY LLC", "bbls": ["1000010001"]},
            "b": {"ref": "B", "name": "ACME HOLDINGS LLC", "bbls": ["1000010002"]}}
    d = dossier.pair_dossier(conn, pair, with_dos=True)
    assert d["a"]["buildings"]["1000010001"]["ownername"] == "ACME REALTY LLC"
    row = d["a"]["deeds"]["1000010001"][0]
    assert row["grantees"] == ["ACME REALTY LLC"] and row["docamount"] == 1500000
    assert str(d["a"]["buildings"]["1000010001"]["numfloors"]) == "6"
    assert "ACME REALTY LLC" in d["a"]["dos"]
    names = {s["name"] for s in d["overlap"]["shared_names"]}
    assert "JANE DOE" in names
    assert d["overlap"]["shared_addresses"][0]["n_buildings"] == 3
    try:
        conn.execute("INSERT INTO meta VALUES('x','y')")
        assert False, "snapshot must be read-only"
    except sqlite3.OperationalError:
        pass
