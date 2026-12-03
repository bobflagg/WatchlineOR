"""HPD registration contacts per building — head officer, agent, and business address.

Supporting evidence: a shared head officer or business address across two buildings is a link an
annotator can cite (T3); its *absence* on the hardest (fully-obscured) cases is itself informative.
"""
from __future__ import annotations

from watchline_or.records.db import marks


def contacts(conn, bbls: list[str]) -> dict[str, list[dict]]:
    """bbl -> [registration contact rows]."""
    bbls = [str(b).strip() for b in bbls]
    out: dict[str, list[dict]] = {b: [] for b in bbls}
    if not bbls:
        return out
    for r in conn.execute(
            "SELECT bbl, type, contactdescription, corporationname, firstname, lastname, "
            "businesshousenumber, businessstreetname, businessapartment, businesscity, businessstate, "
            f"businesszip FROM hpd_contacts WHERE bbl IN ({marks(len(bbls))}) ORDER BY bbl, type, rowid",
            bbls).fetchall():
        out.setdefault(r["bbl"], []).append(r)
    return out
