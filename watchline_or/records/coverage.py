"""Citywide 'busy office' coverage for a business address or managing agent (HPD registrations).

A business address shared across two sides is the codebook's busy-office trap: it is ownership
evidence ONLY if the owners also match. This module quantifies the busyness — how many DISTINCT
buildings and head officers register out of an address citywide — so a management / registered-agent
hub (e.g. 1330 Eastern Parkway 6A: 84 buildings under 29 head officers) is self-evident and discounted
rather than read as a shared owner. Many distinct head officers at one address is the tell: a single
owner is the head officer of their OWN buildings, a hub carries dozens of unrelated ones.

It is a citywide DB lookup, so it lives here and enriches the overlap in the dossier layer — never
inside `fingerprint.overlap`, which stays pure over the pair's own records.
"""
from __future__ import annotations

from watchline_or.records.fingerprint import _norm_addr

# Many DISTINCT head officers at one business address ⇒ a management / registered-agent hub, not one
# owner. Advisory threshold; the raw counts are always exposed so a reviewer can judge.
BUSY_OFFICE_MIN_HEAD_OFFICERS = 5

# The citywide counts were precomputed at snapshot-build time for every business address and managing
# agent that appears in the snapshot's HPD rows (tables addr_footprint / agent_footprint), so the viewer
# needs no citywide tables. Keys are upper-cased; an address/agent not present reads as zero.
_ADDR_SQL = "SELECT n_buildings, n_head_officers FROM addr_footprint WHERE addr = upper(?)"
_AGENT_SQL = "SELECT n_buildings FROM agent_footprint WHERE name = upper(?)"


def address_footprint(conn, addr: str) -> dict:
    """{n_buildings, n_head_officers, busy} for a business address, citywide."""
    r = conn.execute(_ADDR_SQL, (addr,)).fetchone() or {}
    nb, nh = r.get("n_buildings") or 0, r.get("n_head_officers") or 0
    return {"n_buildings": nb, "n_head_officers": nh, "busy": nh >= BUSY_OFFICE_MIN_HEAD_OFFICERS}


def agent_footprint(conn, name: str) -> dict:
    """{n_buildings} this managing agent registers on, citywide."""
    r = conn.execute(_AGENT_SQL, (name,)).fetchone() or {}
    return {"n_buildings": r.get("n_buildings") or 0}


def enrich_overlap(conn, overlap: dict) -> dict:
    """Annotate the overlap's shared addresses / agents / names with citywide coverage (mutates + returns).

    - shared_addresses[i] gains n_buildings, n_head_officers, busy.
    - shared_agents[i] gains n_buildings (context; agents are management by definition).
    - shared_names[i] with address_match True gains address_match_office_busy — guarding the Phase-A
      signal: a T3 'confirmed' only by a busy management office is NOT real same-person evidence.
    """
    cache: dict[str, dict] = {}

    def fp(addr: str) -> dict:
        k = _norm_addr(addr)
        if k not in cache:
            cache[k] = address_footprint(conn, addr)
        return cache[k]

    for s in overlap.get("shared_addresses", []) or []:
        s.update(fp(s["addr"]))
    for s in overlap.get("shared_agents", []) or []:
        s["n_buildings"] = agent_footprint(conn, s["name"])["n_buildings"]
    for s in overlap.get("shared_names", []) or []:
        if s.get("address_match") is True:
            shared = ({_norm_addr(x) for x in (s.get("a_addrs") or [])}
                      & {_norm_addr(x) for x in (s.get("b_addrs") or [])})
            s["address_match_office_busy"] = any(
                fp(x)["busy"] for x in (s.get("a_addrs") or []) if _norm_addr(x) in shared)
    return overlap
