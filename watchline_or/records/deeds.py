"""Full ACRIS conveyance chain per building — the load-bearing evidence for owner adjudication.

We return EVERY deed for each bbl (newest first) with grantor(s) and grantee(s) — the *chain* (who
sold to whom, when) is the evidence, not any single row. We never single out "the linking deed"; the
annotator reconstructs the link themselves. Each row carries a deep link to the ACRIS document so the
assembled view can be verified against source.

`documentid DESC` is a deterministic same-date tiebreak: ACRIS document ids encode intra-day recording
sequence, so on a same-day two-hop transfer (A->B then B->C) the higher id is the later conveyance and
rows[0] is the current owner of record.
"""
from __future__ import annotations

from decimal import Decimal

from watchline_or.config import ACRIS_DOC_URL
from watchline_or.records.db import marks


def deeds(conn, bbls: list[str]) -> dict[str, list[dict]]:
    """bbl -> [deed rows newest-first], each with grantors, grantees, date, amount, and a source URL."""
    bbls = [str(b).strip() for b in bbls]
    out: dict[str, list[dict]] = {b: [] for b in bbls}
    if not bbls:
        return out
    rows = conn.execute(
        "SELECT bbl, documentid, doctype, date, docamount, n_parcels FROM deeds "
        f"WHERE bbl IN ({marks(len(bbls))}) "
        "ORDER BY bbl, date IS NULL, date DESC, documentid DESC", bbls).fetchall()
    ids = sorted({r["documentid"] for r in rows})
    parties: dict[str, dict[int, set]] = {}
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        for p in conn.execute(
                "SELECT documentid, partytype, name FROM deed_parties "
                f"WHERE documentid IN ({marks(len(chunk))})", chunk).fetchall():
            if p["name"] is not None:   # a NULL party name carries no information
                parties.setdefault(p["documentid"], {1: set(), 2: set()}).setdefault(
                    p["partytype"], set()).add(p["name"])
    for r in rows:
        pt = parties.get(r["documentid"], {})
        r["grantors"] = sorted(pt.get(1, ())) or None
        r["grantees"] = sorted(pt.get(2, ())) or None
        r["docamount"] = Decimal(r["docamount"]) if r["docamount"] is not None else None   # stored as text
        r["source_url"] = ACRIS_DOC_URL.format(documentid=r["documentid"])
        out.setdefault(r["bbl"], []).append(r)
    return out
