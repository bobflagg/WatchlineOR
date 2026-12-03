"""The hard gate (pure, unit-tested, signal-agnostic).

A `SAME` resting on a lone deed (evidence tiers == {"T1"}) is accepted only when all three C2
verification checks pass; otherwise it is downgraded to `INDETERMINATE`. The tool does not know
whether the system used the deed (it is blind), so it applies the gate whenever a SAME stands on a
deed alone — which is exactly the state the C2 checks exist to discipline. See eval-protocol.md §3.

An address-unconfirmed T3 (a shared HPD/principal NAME whose business addresses do not coincide) is
NOT gated — it is surfaced by the verifier's `t3_not_address_confirmed` flag for human review. A hard
gate there over-downgrades genuine same-owner pairs whose shared principal is confirmed by signals
outside the HPD business-address field (e.g. P0214: one Mindy Spolan, confirmed by a shared managing
agent + shared DOS process address + Spolan-family ownership, whose per-building addresses merely
differ). Revisit only if frame gold shows the flag is reliable enough to enforce.
"""
from __future__ import annotations

C2_KEYS = ("entity_identity", "successor_reality", "restructuring_not_sale")


def apply_gate(label: str, evidence_tiers, c2_checks: dict | None) -> str:
    """Return the effective label after the hard gate."""
    tiers = set(evidence_tiers or [])
    if label == "SAME" and tiers == {"T1"}:
        if not (c2_checks and all(bool(c2_checks.get(k)) for k in C2_KEYS)):
            return "INDETERMINATE"
    return label
