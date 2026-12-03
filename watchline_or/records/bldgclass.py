"""NYC Department of Finance building-class codes → plain English.

The class shown in the dossier (e.g. ``C0``) is a DOF code, not a word: the letter is
the broad category and the digit the subtype. This is a static lookup used only to render
a human-readable tooltip for reviewers who don't know the codes — it is descriptive, never
part of any linkage signal.

``describe("C0")`` -> "Walk-up apartment — three families". Falls back to the letter
category when the exact digit isn't listed, and to a bare "unknown" for anything else.
"""
from __future__ import annotations

# Broad category by leading letter.
_LETTER = {
    "A": "One-family dwelling",
    "B": "Two-family dwelling",
    "C": "Walk-up apartment",
    "D": "Elevator apartment",
    "E": "Warehouse",
    "F": "Factory / industrial",
    "G": "Garage / gas station",
    "H": "Hotel",
    "I": "Hospital / health",
    "J": "Theatre",
    "K": "Store building",
    "L": "Loft building",
    "M": "Church / religious",
    "N": "Asylum / home",
    "O": "Office building",
    "P": "Public assembly (indoor)",
    "Q": "Outdoor recreation",
    "R": "Condominium",
    "S": "Primarily residential with stores/offices",
    "T": "Transportation facility",
    "U": "Utility property",
    "V": "Vacant land",
    "W": "Educational structure",
    "Y": "Government-owned",
    "Z": "Miscellaneous",
}

# Exact subtypes — focused on the residential families reviewers actually weigh (A/B/C/D/S/R).
_EXACT = {
    # A — one family
    "A0": "One-family dwelling — Cape Cod",
    "A1": "One-family dwelling — two stories, detached",
    "A2": "One-family dwelling — one story",
    "A3": "One-family dwelling — large suburban residence",
    "A4": "One-family dwelling — city residence",
    "A5": "One-family dwelling — attached / semi-detached",
    "A6": "One-family dwelling — summer cottage",
    "A7": "One-family dwelling — mansion / town house",
    "A8": "One-family dwelling — bungalow colony",
    "A9": "One-family dwelling — miscellaneous",
    # B — two family
    "B1": "Two-family dwelling — brick",
    "B2": "Two-family dwelling — frame",
    "B3": "Two-family dwelling — converted from one family",
    "B9": "Two-family dwelling — miscellaneous",
    # C — walk-up apartments
    "C0": "Walk-up apartment — three families",
    "C1": "Walk-up apartment — over six families, no stores",
    "C2": "Walk-up apartment — five to six families",
    "C3": "Walk-up apartment — four families",
    "C4": "Walk-up apartment — old-law tenement",
    "C5": "Walk-up apartment — converted dwelling / rooming house",
    "C6": "Walk-up apartment — cooperative",
    "C7": "Walk-up apartment — over six families with stores",
    "C8": "Walk-up apartment — co-op converted from loft/warehouse",
    "C9": "Walk-up apartment — garden apartments / miscellaneous",
    # D — elevator apartments
    "D0": "Elevator apartment — co-op converted from loft/warehouse",
    "D1": "Elevator apartment — semi-fireproof, no stores",
    "D2": "Elevator apartment — artist in residence",
    "D3": "Elevator apartment — fireproof, no stores",
    "D4": "Elevator apartment — cooperative",
    "D5": "Elevator apartment — converted",
    "D6": "Elevator apartment — fireproof with stores",
    "D7": "Elevator apartment — semi-fireproof with stores",
    "D8": "Elevator apartment — luxury type",
    "D9": "Elevator apartment — miscellaneous",
    # S — primarily residential mixed use
    "S0": "Primarily one family with two stores/offices",
    "S1": "Primarily one family with one store/office",
    "S2": "Primarily two family with one store/office",
    "S3": "Primarily three family with one store/office",
    "S4": "Primarily four family with one store/office",
    "S5": "Primarily five to six family with one store/office",
    "S9": "Multiple dwelling with stores/offices",
    # R — condominiums
    "R0": "Condominium — billing/special unit",
    "R1": "Condominium — residential unit in 2–10 unit building",
    "R2": "Condominium — residential unit in walk-up building",
    "R3": "Condominium — residential unit in 1–3 story building",
    "R4": "Condominium — residential unit in elevator building",
    "R6": "Condominium — residential unit in mixed-use building",
    "R9": "Condominium — miscellaneous",
}


def describe(code: str | None) -> str:
    """Plain-English label for a DOF building-class code, or "" when unknown/blank."""
    if not code:
        return ""
    c = code.strip().upper()
    if c in _EXACT:
        return _EXACT[c]
    letter = _LETTER.get(c[:1])
    return letter or ""
