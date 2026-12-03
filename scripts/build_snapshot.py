#!/usr/bin/env python3
"""Build the self-contained records snapshot for a review queue (run by the maintainer, not reviewers).

Reads the BBLs named in the queue from the records Postgres and writes:
  snapshot/records.sqlite        — only the public records those buildings need
  snapshot/review_queue.jsonl    — the (blinding-validated) queue, copied alongside

Usage (RECORDS_DSN / PLUTO_TABLE are read from .env at the repo root, or the environment):
  uv run --extra build python scripts/build_snapshot.py path/to/review_queue.jsonl
"""
from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")   # RECORDS_DSN, PLUTO_TABLE

from watchline_or.records import buildings as B, deeds as D, hpd as H, dossier as DOSSIER  # noqa: E402
from watchline_or.records.db import norm_name  # noqa: E402
from watchline_or.records.fingerprint import _addr  # noqa: E402
from watchline_or.review.queue import load_queue  # noqa: E402

G = "hpd_registrations_grouped_by_bbl_with_contacts"
ADDR_EXPR = (r"upper(regexp_replace(btrim(coalesce(c.businesshousenumber,'') || ' ' || "
             r"coalesce(c.businessstreetname,'')), '\s+', ' ', 'g'))")
AGENT_EXPR = ("upper(btrim(coalesce(c.corporationname, "
              "btrim(coalesce(c.firstname,'') || ' ' || coalesce(c.lastname,'')))))")

DDL = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE pluto(bbl TEXT PRIMARY KEY, address TEXT, borough TEXT, bldgclass TEXT, unitsres INTEGER,
                   unitstotal INTEGER, yearbuilt INTEGER, numfloors TEXT,  -- numeric in Postgres; kept as text, read as Decimal
                    ownername TEXT, zipcode TEXT);
CREATE TABLE coop(bbl TEXT PRIMARY KEY, any_coop_condo INTEGER, modal_description TEXT);
CREATE TABLE deeds(bbl TEXT, documentid TEXT, doctype TEXT, date TEXT, docamount INTEGER, n_parcels INTEGER);
CREATE INDEX deeds_bbl ON deeds(bbl);
CREATE TABLE deed_parties(documentid TEXT, partytype INTEGER, name TEXT);
CREATE INDEX deed_parties_doc ON deed_parties(documentid);
CREATE TABLE hpd_contacts(bbl TEXT, type TEXT, contactdescription TEXT, corporationname TEXT, firstname TEXT,
                          lastname TEXT, businesshousenumber TEXT, businessstreetname TEXT,
                          businessapartment TEXT, businesscity TEXT, businessstate TEXT, businesszip TEXT);
CREATE INDEX hpd_bbl ON hpd_contacts(bbl);
CREATE TABLE dos(normname TEXT, currententityname TEXT, ceoname TEXT, dosprocessname TEXT,
                 registeredagentname TEXT, dosprocessaddress1 TEXT, dosprocesscity TEXT,
                 dosprocessstate TEXT, dosprocesszip TEXT, entitytype TEXT, county TEXT,
                 initialdosfilingdate TEXT);
CREATE INDEX dos_norm ON dos(normname);
CREATE TABLE addr_footprint(addr TEXT PRIMARY KEY, n_buildings INTEGER, n_head_officers INTEGER);
CREATE TABLE agent_footprint(name TEXT PRIMARY KEY, n_buildings INTEGER);
"""


def _plain(v):
    """Postgres value -> SQLite-storable (dates ISO text, Decimal/other -> text)."""
    if v is None or isinstance(v, (int, float, str)):
        return v
    if isinstance(v, date):
        return v.isoformat()
    return str(v)


def copy(pg, lite, table, cols, sql, params):
    rows = [[_plain(r[c]) for c in cols] for r in pg.execute(sql, params).fetchall()]
    lite.executemany(f"INSERT INTO {table}({','.join(cols)}) VALUES({','.join('?' * len(cols))})", rows)
    print(f"  {table:<16}{len(rows):>9,} rows")
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("queue")
    ap.add_argument("--out", default=str(ROOT / "snapshot"))
    ap.add_argument("--dsn", default=os.environ.get("RECORDS_DSN"))
    ap.add_argument("--pluto-table", default=os.environ.get("PLUTO_TABLE", "pluto_latest"))
    a = ap.parse_args()
    if not a.dsn:
        sys.exit("set RECORDS_DSN (or --dsn) to the records Postgres")
    import psycopg
    from psycopg.rows import dict_row

    pairs = load_queue(a.queue)   # raises on any blinding violation
    bbls = sorted({str(b).strip() for p in pairs for s in ("a", "b") for b in p[s]["bbls"]})
    print(f"{len(pairs)} pairs, {len(bbls)} unique BBLs")
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    tmp = out / "records.sqlite.tmp"; tmp.unlink(missing_ok=True)
    pg = psycopg.connect(a.dsn, row_factory=dict_row, autocommit=True)
    pg.execute("SET default_transaction_read_only = on")
    lite = sqlite3.connect(tmp); lite.executescript(DDL)

    copy(pg, lite, "pluto", ["bbl", "address", "borough", "bldgclass", "unitsres", "unitstotal", "yearbuilt",
                             "numfloors", "ownername", "zipcode"],
         f"SELECT btrim(bbl::text) AS bbl, address, borough, bldgclass, unitsres, unitstotal, yearbuilt, "
         f"numfloors, ownername, zipcode FROM {a.pluto_table} WHERE btrim(bbl::text) = ANY(%s)", (bbls,))
    copy(pg, lite, "coop", ["bbl", "any_coop_condo", "modal_description"],
         f"""SELECT g.bbl AS bbl, bool_or(c.contactdescription IN ('CO-OP','CONDO'))::int AS any_coop_condo,
                    mode() WITHIN GROUP (ORDER BY c.contactdescription) AS modal_description
             FROM hpd_contacts c JOIN {G} g ON g.registrationid = c.registrationid
             WHERE c.type IN ('HeadOfficer','IndividualOwner','CorporateOwner') AND g.bbl = ANY(%s)
             GROUP BY g.bbl""", (bbls,))
    deed_rows = copy(pg, lite, "deeds", ["bbl", "documentid", "doctype", "date", "docamount", "n_parcels"],
         """SELECT l.bbl AS bbl, m.documentid, m.doctype, COALESCE(m.docdate, m.recordedfiled)::date AS date,
                   m.docamount,
                   (SELECT count(DISTINCT l2.bbl) FROM real_property_legals l2
                    WHERE l2.documentid = m.documentid) AS n_parcels
            FROM real_property_legals l JOIN real_property_master m ON m.documentid = l.documentid
            WHERE l.bbl = ANY(%s) AND m.doctype ILIKE '%%DEED%%'""", (bbls,))
    docs = sorted({r[1] for r in deed_rows})
    copy(pg, lite, "deed_parties", ["documentid", "partytype", "name"],
         "SELECT DISTINCT documentid, partytype, name FROM real_property_parties "
         "WHERE documentid = ANY(%s) AND partytype IN (1, 2) AND name IS NOT NULL", (docs,))
    copy(pg, lite, "hpd_contacts",
         ["bbl", "type", "contactdescription", "corporationname", "firstname", "lastname",
          "businesshousenumber", "businessstreetname", "businessapartment", "businesscity",
          "businessstate", "businesszip"],
         f"""SELECT g.bbl AS bbl, c.type, c.contactdescription, c.corporationname, c.firstname, c.lastname,
                    c.businesshousenumber, c.businessstreetname, c.businessapartment, c.businesscity,
                    c.businessstate, c.businesszip
             FROM hpd_contacts c JOIN {G} g ON g.registrationid = c.registrationid
             WHERE g.bbl = ANY(%s) ORDER BY g.bbl, c.type""", (bbls,))
    lite.commit()

    # Citywide busy-office / agent counts, only for the addresses and agents these buildings carry.
    copy(pg, lite, "addr_footprint", ["addr", "n_buildings", "n_head_officers"],
         f"""WITH cand AS (SELECT DISTINCT {ADDR_EXPR} AS k FROM hpd_contacts c
                            JOIN {G} g ON g.registrationid = c.registrationid WHERE g.bbl = ANY(%s))
             SELECT {ADDR_EXPR} AS addr, count(DISTINCT g.bbl) AS n_buildings,
                    count(DISTINCT upper(btrim(coalesce(c.firstname,'')||' '||coalesce(c.lastname,''))))
                      FILTER (WHERE c.type = 'HeadOfficer'
                              AND btrim(coalesce(c.firstname,'')||coalesce(c.lastname,'')) <> '')
                      AS n_head_officers
             FROM hpd_contacts c JOIN {G} g ON g.registrationid = c.registrationid
             JOIN cand ON cand.k = {ADDR_EXPR} GROUP BY {ADDR_EXPR}""", (bbls,))
    copy(pg, lite, "agent_footprint", ["name", "n_buildings"],
         f"""WITH cand AS (SELECT DISTINCT {AGENT_EXPR} AS k FROM hpd_contacts c
                            JOIN {G} g ON g.registrationid = c.registrationid
                            WHERE c.type = 'Agent' AND g.bbl = ANY(%s))
             SELECT {AGENT_EXPR} AS name, count(DISTINCT g.bbl) AS n_buildings
             FROM hpd_contacts c JOIN {G} g ON g.registrationid = c.registrationid
             JOIN cand ON cand.k = {AGENT_EXPR} WHERE c.type = 'Agent' GROUP BY {AGENT_EXPR}""", (bbls,))
    lite.commit()

    # DOS: the names the viewer would resolve for each entity (same rule as the dossier), via the
    # snapshot tables just written.
    ro = lite
    ro.row_factory = lambda cur, row: {d[0]: v for d, v in zip(cur.description, row)}
    names: set[str] = set()
    for p in pairs:
        for s in ("a", "b"):
            eb = [str(b).strip() for b in p[s]["bbls"]]
            names |= DOSSIER._dos_names(B.buildings(ro, eb), D.deeds(ro, eb), H.contacts(ro, eb))
    keys = sorted({norm_name(n) for n in names if n})
    lite.row_factory = None
    cols = ["currententityname", "ceoname", "dosprocessname", "registeredagentname", "dosprocessaddress1",
            "dosprocesscity", "dosprocessstate", "dosprocesszip", "entitytype", "county",
            "initialdosfilingdate"]
    rows = pg.execute(
        f"SELECT {', '.join(cols)} FROM dos_active_corporations "
        "WHERE regexp_replace(upper(currententityname), '[^A-Z0-9]', '', 'g') = ANY(%s)", (keys,)).fetchall()
    lite.executemany(f"INSERT INTO dos(normname,{','.join(cols)}) VALUES(?,{','.join('?' * len(cols))})",
                     [[norm_name(r["currententityname"])] + [_plain(r[c]) for c in cols] for r in rows])
    print(f"  {'dos':<16}{len(rows):>9,} rows ({len(keys):,} names looked up)")
    # The fingerprint also folds DOS process addresses into the shared-address check, so those need
    # their citywide HPD footprint too (HPD addresses were covered above).
    dos_addrs = sorted({(r["dosprocessaddress1"] or "").strip().upper() for r in rows} - {""})
    n_before = lite.execute("SELECT count(*) FROM addr_footprint").fetchone()[0]
    for r in pg.execute(
            f"""SELECT {ADDR_EXPR} AS addr, count(DISTINCT g.bbl) AS n_buildings,
                       count(DISTINCT upper(btrim(coalesce(c.firstname,'')||' '||coalesce(c.lastname,''))))
                         FILTER (WHERE c.type = 'HeadOfficer'
                                 AND btrim(coalesce(c.firstname,'')||coalesce(c.lastname,'')) <> '')
                         AS n_head_officers
                FROM hpd_contacts c JOIN {G} g ON g.registrationid = c.registrationid
                WHERE {ADDR_EXPR} = ANY(%s) GROUP BY {ADDR_EXPR}""", (dos_addrs,)).fetchall():
        lite.execute("INSERT OR IGNORE INTO addr_footprint VALUES(?,?,?)",
                     (r["addr"], r["n_buildings"], r["n_head_officers"]))
    n_after = lite.execute("SELECT count(*) FROM addr_footprint").fetchone()[0]
    print(f"  {'addr_footprint':<16}{n_after - n_before:>9,} more rows (DOS process addresses)")
    lite.executemany("INSERT INTO meta VALUES(?,?)", [
        ("built", date.today().isoformat()), ("pairs", str(len(pairs))), ("bbls", str(len(bbls)))])
    lite.commit(); lite.execute("VACUUM"); lite.close()
    os.replace(tmp, out / "records.sqlite")
    shutil.copyfile(a.queue, out / "review_queue.jsonl")
    print(f"wrote {out / 'records.sqlite'} ({(out / 'records.sqlite').stat().st_size / 1e6:.1f} MB) "
          f"and {out / 'review_queue.jsonl'}")


if __name__ == "__main__":
    main()
