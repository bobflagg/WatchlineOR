"""Assemble a neutral evidence dossier for an entity (and for a pair).

Presents ALL primary records for the entity's buildings — every deed, every registration, the DOS
filings for every LLC name that appears — with no highlighting of "the match" and no synthesized
conclusion. The annotator reconstructs any link themselves. This module must never import or reuse a
matching heuristic from the producing pipeline; it reads primary records only. (The `fingerprint`
overlay it attaches at the pair level is a neutral dedupe/count index over these same primary records —
no label, no score, no pipeline heuristic — see `fingerprint.py`.)
"""
from __future__ import annotations

from watchline_or.records import buildings as B, deeds as D, hpd as H, dos as DOS
from watchline_or.records import coverage as COV
from watchline_or.records import fingerprint as FP
from watchline_or.records.db import norm_name


def _dos_names(bld: dict, dd: dict, hp: dict) -> set[str]:
    """The CURRENT-owner-relevant name set to resolve in DOS: PLUTO ownername + each building's LATEST
    deed grantee + HPD corporate contacts. (Historical grantors/grantees are excluded — not the owner.)"""
    names: set[str] = set()
    for b in bld.values():
        if b.get("ownername"):
            names.add(b["ownername"])
    for rows in dd.values():
        if rows:                                     # newest-first -> latest deed grantee = current owner
            names.update(x for x in (rows[0].get("grantees") or []) if x)
    for contacts in hp.values():
        for c in contacts:
            if c.get("corporationname"):
                names.add(c["corporationname"])
    return names


def entity_dossier(conn, entity: dict) -> dict:
    # DOS is intentionally NOT computed here — it is the one expensive lookup (a fuzzy-normalized name
    # match the planner can't index well, ~5s), and it is only *supporting* evidence. The pair page renders
    # everything decision-relevant fast and loads DOS lazily via `entity_dos` (see the /dos route).
    bbls = [str(b).strip() for b in entity.get("bbls", [])]
    return {"name": entity.get("name"), "ref": entity.get("ref"), "bbls": bbls,
            "buildings": B.buildings(conn, bbls), "deeds": D.deeds(conn, bbls),
            "hpd": H.contacts(conn, bbls), "dos": None}   # dos None = "not loaded yet" (vs {} = loaded/empty)


def entity_dos(conn, entity: dict) -> dict:
    """Lazy DOS resolution for one entity: name -> [DOS filing rows]. Called off the critical path by the
    /dos endpoint, so the pair page isn't blocked on the ~5s DOS scan."""
    bbls = [str(b).strip() for b in entity.get("bbls", [])]
    names = _dos_names(B.buildings(conn, bbls), D.deeds(conn, bbls), H.contacts(conn, bbls))
    dos_by_key = DOS.entities(conn, list(names))
    return {n: dos_by_key.get(norm_name(n), []) for n in sorted(names) if dos_by_key.get(norm_name(n))}


def pair_dossier(conn, pair: dict, with_dos: bool = False) -> dict:
    """{pair_id, a, b, overlap} — nothing about stratum/signal/system (not present in the queue to begin
    with). `a`/`b` each carry a neutral `fingerprint`; `overlap` is the shared identifiers.

    DOS is the one expensive (~5s) lookup, so it is normally loaded separately (lazy) — the fast pair
    page does that via `entity_dos` / the /dos route. Pass `with_dos=True` to load it up front and
    attach it BEFORE fingerprinting, so DOS-principal names feed the shared-name overlap (a bridge that
    lives only in DOS, e.g. an LLC whose process agent owns the other side). Callers that already pay
    the DOS cost — the automated adjudicator — use this; the interactive app keeps the lazy default."""
    a = entity_dossier(conn, pair["a"])
    b = entity_dossier(conn, pair["b"])
    if with_dos:
        a["dos"] = entity_dos(conn, pair["a"])
        b["dos"] = entity_dos(conn, pair["b"])
    a["fingerprint"] = FP.fingerprint(a)
    b["fingerprint"] = FP.fingerprint(b)
    overlap = FP.overlap(a["fingerprint"], b["fingerprint"])
    COV.enrich_overlap(conn, overlap)   # citywide busy-office coverage on shared addresses/agents/names
    return {"pair_id": pair["pair_id"], "a": a, "b": b, "overlap": overlap}
