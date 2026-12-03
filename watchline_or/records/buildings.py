"""Building facts (PLUTO) + a co-op/condo flag from HPD registration contactdescription.

The co-op/condo flag is decision-relevant: co-ops/condos are owned by shareholders/unit-owners, not
a landlord, so a "same owner" judgment across them is usually the wrong frame. We surface it as a
fact, neutrally — we do not act on it. (Precomputed into the snapshot's `coop` table.)
"""
from __future__ import annotations

from decimal import Decimal

from watchline_or.records.db import marks


def buildings(conn, bbls: list[str]) -> dict[str, dict]:
    """bbl -> {pluto facts, coop_condo, coop_condo_modal}. Missing bbls simply absent."""
    bbls = [str(b).strip() for b in bbls]
    out: dict[str, dict] = {}
    if not bbls:
        return out
    for r in conn.execute(
            "SELECT bbl, address, borough, bldgclass, unitsres, unitstotal, yearbuilt, numfloors, "
            f"ownername, zipcode FROM pluto WHERE bbl IN ({marks(len(bbls))})", bbls).fetchall():
        if r["numfloors"] is not None:
            r["numfloors"] = Decimal(r["numfloors"])   # stored as text; numeric in Postgres
        out[r["bbl"]] = r
    for r in conn.execute(
            f"SELECT bbl, any_coop_condo, modal_description FROM coop WHERE bbl IN ({marks(len(bbls))})",
            bbls).fetchall():
        out.setdefault(r["bbl"], {"bbl": r["bbl"]})
        out[r["bbl"]]["coop_condo"] = bool(r["any_coop_condo"])
        out[r["bbl"]]["coop_condo_modal"] = r["modal_description"]
    return out
